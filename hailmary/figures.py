"""Funkce vytvářející grafy Plotly pro dashboard.

Každá funkce přijímá už spočítaná data (DataFrame z fyzikálních modulů) a
vrací ``go.Figure``. Dekorátor ``theme.themed`` přidává každé funkci parametr
``theme_mode`` (``"dark"``/``"light"``), podle kterého se graf vybarví. Výpočty a kreslení jsou oddělené, takže grafy jdou
testovat i používat samostatně (např. v Jupyter notebooku).

Konvence pro rychlé překreslení: grafy, které ukazují aktuální okamžik
mise, mají svislou čáru „teď“ vždy jako **první tvar** (``layout.shapes[0]``)
a hvězdná mapa má polohu lodi vždy jako **první dvě stopy** (traces 0 a 1).
Clientside callback hodin mise (``assets/clientside.js``) pak mění jen tyto
prvky přímo v prohlížeči přes ``Plotly.restyle`` a ``Plotly.relayout`` místo
překreslování celých grafů na serveru – posun posuvníku je proto plynulý.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import theme
from .astrophage import PETROVA_WAVELENGTH_M, SUN_TEMPERATURE_K, planck_radiance
from .constants import G_STANDARD
from .formatting import fmt_mass, fmt_number, fmt_years
from .mission import PHASE_STAY
from .relativity import PHASE_COAST, ship_time_grid
from .stars import SPECTRAL_LABELS

# Hvězdy, které mají na mapě trvalý popisek.
LABELLED_STARS = {0: "Slunce", 8087: "Tau Ceti", 19799: "40 Eridani (Erid)",
                  71456: "Alfa Centauri", 32263: "Sírius", 16496: "Epsilon Eridani"}

MAP_HEIGHT = 640


def _now_line(x: float) -> dict:
    """Svislá čára aktuálního okamžiku mise (vždy ``layout.shapes[0]``)."""
    return dict(type="line", xref="x", yref="paper", x0=x, x1=x, y0=0, y1=1,
                line=dict(color=theme.INK, width=1))


def _star_sizes(luminosity: pd.Series) -> np.ndarray:
    """Velikost bodu hvězdy podle svítivosti (logaritmicky, 4–18 px)."""
    lum = pd.to_numeric(luminosity, errors="coerce").fillna(0.001).clip(lower=1e-6)
    return np.clip(8 + 2.2 * np.log10(lum), 4, 18)


def _star_hover(df: pd.DataFrame) -> list[str]:
    """Texty bublin pro hvězdy (název, vzdálenost, spektrální typ, svítivost)."""
    texts = []
    for _, row in df.iterrows():
        lines = [f"<b>{row['name']}</b>",
                 f"Vzdálenost od Slunce: {fmt_number(row['distance_ly'], 2)} ly",
                 f"Spektrální typ: {row['spectral_type'] or 'neznámý'}"]
        if pd.notna(row.get("luminosity_sun")):
            lines.append(f"Svítivost: {fmt_number(row['luminosity_sun'], 4)} L☉")
        texts.append("<br>".join(lines))
    return texts


@theme.themed
def star_map(catalog: pd.DataFrame, routes: list[dict], ship_xyz: tuple[float, float, float] | None,
             travelled: np.ndarray | None, color_mode: str = "spectral",
             infection: pd.DataFrame | None = None, selected_id: int | None = None,
             edges: list[tuple[int, int]] | None = None, selected_label: str = "Vybraná hvězda",
             height: int = MAP_HEIGHT, uirevision: str = "starmap") -> go.Figure:
    """Interaktivní 3D mapa hvězd s trasami lodí.

    Args:
        catalog: Katalog hvězd (viz ``stars.load_catalog``).
        routes: Trasy k vykreslení; každá je slovník s klíči ``name``,
            ``color``, ``points`` (pole (n, 3) v ly) a volitelně ``dash``.
        ship_xyz: Aktuální poloha lodi Hail Mary [ly].
        travelled: Body již uražené trasy, pole (n, 3).
        color_mode: ``"spectral"`` (barva podle spektrální třídy) nebo
            ``"infection"`` (barva podle mediánu času nákazy astrofágem).
        infection: Výstup ``astrophage.star_infection_stats`` pro režim ``"infection"``.
        selected_id: HYG id hvězdy zvýrazněné kroužkem (kliknutí, počátek nákazy).
        edges: Strom šíření jako dvojice HYG id (zdroj, cíl); kreslí se jako
            čáry se šipkami (kužely ``go.Cone``) ve směru šíření.
        selected_label: Popisek zvýrazněné hvězdy v legendě.
        height: Výška grafu [px].
        uirevision: Klíč, pod kterým si Plotly pamatuje natočení kamery.

    Returns:
        Figure se scénou 3D. Pokud je zadána loď, je stopa 0 = loď a stopa 1 =
        uražená dráha (na tyto indexy spoléhá ``assets/clientside.js``).
    """
    fig = go.Figure()
    ship_color = theme.ENTITY_COLORS["hail_mary"]
    if ship_xyz is not None:
        _add_ship(fig, ship_xyz, travelled, ship_color)
    _add_stars(fig, catalog, color_mode, infection)
    if edges:
        _add_spread_tree(fig, catalog, edges)
    _add_routes_and_labels(fig, catalog, routes, selected_id, selected_label)
    _style_scene(fig, height, uirevision)
    return fig


def _add_ship(fig: go.Figure, ship_xyz, travelled: np.ndarray, color: str) -> None:
    """Přidá loď (stopa 0) a uraženou dráhu (stopa 1)."""
    fig.add_trace(go.Scatter3d(
        x=[ship_xyz[0]], y=[ship_xyz[1]], z=[ship_xyz[2]], mode="markers", name="Hail Mary (teď)",
        marker=dict(size=9, color=color, symbol="diamond", line=dict(color=theme.INK, width=2)),
        hovertemplate="<b>Hail Mary</b><br>x %{x:.2f} ly, y %{y:.2f} ly, z %{z:.2f} ly<extra></extra>",
    ))
    fig.add_trace(go.Scatter3d(
        x=travelled[:, 0], y=travelled[:, 1], z=travelled[:, 2], mode="lines",
        name="Uražená dráha", line=dict(color=color, width=7), hoverinfo="skip",
    ))


def _add_stars(fig: go.Figure, catalog: pd.DataFrame, color_mode: str,
               infection: pd.DataFrame | None) -> None:
    """Přidá hvězdy – podle spektrální třídy, nebo podle času nákazy."""
    sizes = _star_sizes(catalog["luminosity_sun"])
    hover = np.array(_star_hover(catalog), dtype=object)
    if color_mode == "infection" and infection is not None:
        merged = catalog[["hyg_id"]].merge(infection, on="hyg_id", how="left")
        infected = merged["median_arrival"].notna().to_numpy()
        prob = merged["probability"].fillna(0).to_numpy()
        arrival = merged["median_arrival"].to_numpy()
        texts = [f"{h}<br>Pravděpodobnost nákazy: {fmt_number(p * 100, 0)} %"
                 + (f"<br>Nákaza (medián): za {fmt_number(t, 0)} let" if ok else "")
                 for h, p, t, ok in zip(hover, prob, arrival, infected)]
        texts = np.array(texts, dtype=object)
        fig.add_trace(go.Scatter3d(
            x=catalog["x_ly"][~infected], y=catalog["y_ly"][~infected], z=catalog["z_ly"][~infected],
            mode="markers", name="Nenakaženo v horizontu",
            marker=dict(size=sizes[~infected], color=theme.MUTED, opacity=0.6),
            customdata=catalog["hyg_id"][~infected], text=texts[~infected],
            hovertemplate="%{text}<extra></extra>",
        ))
        fig.add_trace(go.Scatter3d(
            x=catalog["x_ly"][infected], y=catalog["y_ly"][infected], z=catalog["z_ly"][infected],
            mode="markers", name="Nakaženo (barva = čas)",
            marker=dict(size=sizes[infected], color=arrival[infected],
                        colorscale=theme.SEQ_ORANGE_PROMINENT, showscale=True,
                        colorbar=dict(title=dict(text="Čas nákazy<br>[rok]", font=dict(color=theme.INK_2)),
                                      tickfont=dict(color=theme.MUTED), thickness=12, len=0.6, x=1.0)),
            customdata=catalog["hyg_id"][infected], text=texts[infected],
            hovertemplate="%{text}<extra></extra>",
        ))
    else:
        for cls in [c for c in SPECTRAL_LABELS if c in set(catalog["spectral_class"])]:
            mask = (catalog["spectral_class"] == cls).to_numpy()
            fig.add_trace(go.Scatter3d(
                x=catalog["x_ly"][mask], y=catalog["y_ly"][mask], z=catalog["z_ly"][mask],
                mode="markers", name=SPECTRAL_LABELS[cls],
                marker=dict(size=sizes[mask], color=theme.SPECTRAL_COLORS[cls], line=dict(width=0)),
                customdata=catalog["hyg_id"][mask], text=hover[mask],
                hovertemplate="%{text}<extra></extra>",
            ))


def _add_spread_tree(fig: go.Figure, catalog: pd.DataFrame, edges: list[tuple[int, int]]) -> None:
    """Strom šíření: čára od zdroje k cíli a kužel (šipka) blízko cíle."""
    pos = catalog.set_index("hyg_id")[["x_ly", "y_ly", "z_ly"]]
    pairs = [(pos.loc[a].to_numpy(float), pos.loc[b].to_numpy(float))
             for a, b in edges if a in pos.index and b in pos.index]
    if not pairs:
        return
    color = theme.ENTITY_COLORS["astrophage"]
    xs, ys, zs = [], [], []
    for a, b in pairs:
        xs += [a[0], b[0], None]
        ys += [a[1], b[1], None]
        zs += [a[2], b[2], None]
    fig.add_trace(go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", name="Strom šíření (kdo koho nakazil)",
                               line=dict(color=color, width=3), hoverinfo="skip"))
    tips = np.array([a + 0.8 * (b - a) for a, b in pairs])
    dirs = np.array([(b - a) / max(np.linalg.norm(b - a), 1e-9) for a, b in pairs])
    fig.add_trace(go.Cone(x=tips[:, 0], y=tips[:, 1], z=tips[:, 2],
                          u=dirs[:, 0], v=dirs[:, 1], w=dirs[:, 2], anchor="tip",
                          # „raw“: délka šipky přímo v ly (jednotkové vektory × 0,9 ly).
                          sizemode="raw", sizeref=0.9, showscale=False,
                          colorscale=[[0, color], [1, color]], name="Směr šíření",
                          hoverinfo="skip", showlegend=False))


def _add_routes_and_labels(fig: go.Figure, catalog: pd.DataFrame, routes: list[dict],
                           selected_id: int | None, selected_label: str) -> None:
    """Přidá trasy lodí, trvalé popisky hvězd a zvýraznění vybrané hvězdy."""
    for route in routes:
        pts = np.asarray(route["points"])
        fig.add_trace(go.Scatter3d(
            x=pts[:, 0], y=pts[:, 1], z=pts[:, 2], mode="lines", name=route["name"],
            line=dict(color=route["color"], width=4, dash=route.get("dash", "solid")),
            hovertemplate=f"<b>{route['name']}</b><extra></extra>",
        ))

    labelled = catalog[catalog["hyg_id"].isin(list(LABELLED_STARS))]  # trvalé popisky
    fig.add_trace(go.Scatter3d(
        x=labelled["x_ly"], y=labelled["y_ly"], z=labelled["z_ly"], mode="text",
        text=[LABELLED_STARS[i] for i in labelled["hyg_id"]], textposition="top center",
        textfont=dict(color=theme.INK, size=12), showlegend=False, hoverinfo="skip",
    ))

    if selected_id is not None and (catalog["hyg_id"] == selected_id).any():
        star = catalog[catalog["hyg_id"] == selected_id].iloc[0]
        fig.add_trace(go.Scatter3d(
            x=[star["x_ly"]], y=[star["y_ly"]], z=[star["z_ly"]], mode="markers",
            name=selected_label, marker=dict(size=18, symbol="circle-open", color=theme.INK),
            hoverinfo="skip",
        ))


def _style_scene(fig: go.Figure, height: int, uirevision: str) -> None:
    """Vzhled 3D scény: tmavé pozadí, osy ve světelných letech, zachování kamery."""
    axis = dict(backgroundcolor=theme.SURFACE, showbackground=False, gridcolor=theme.GRID,
                zerolinecolor=theme.AXIS, color=theme.MUTED, showspikes=False)
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=0, t=10, b=0),
        # uirevision: Plotly zachová natočení kamery i při překreslení dat.
        uirevision=uirevision,
        scene=dict(
            xaxis=dict(title="x [ly]", **axis), yaxis=dict(title="y [ly]", **axis),
            zaxis=dict(title="z [ly]", **axis), aspectmode="data",
            camera=dict(eye=dict(x=0.85, y=0.85, z=0.5)),
        ),
        legend=dict(orientation="v", y=0.98, yanchor="top", x=0.0, bgcolor=theme.LEGEND_BG,
                    font=dict(size=12)),
    )


SKY_HEIGHT = 680


@theme.themed
def sky_figure() -> go.Figure:
    """Pohled z lodi: obloha, jak ji vidí posádka (relativistická aberace a Dopplerův jev).

    Polární graf: střed = přímo ve směru letu, okraj = přímo za lodí,
    vzdálenost od středu = úhel od směru letu (0–180°), úhel kolem středu =
    azimut kolem směru letu. Python vytvoří jen prázdné stopy a vzhled; polohy,
    barvy a jasnosti hvězd podle aktuální rychlosti doplňuje JavaScript
    (``assets/clientside.js``) při každém posunu hodin mise.

    Pořadí stop (spoléhá na něj JavaScript):
        0 hvězdy tak, jak je vidí posádka · 1 polohy bez relativity (skryté v legendě) ·
        2 popisky vybraných hvězd

    Returns:
        Figure s polárním grafem na tmavém pozadí.
    """
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(r=[], theta=[], mode="markers", name="Hvězdy (pohled posádky)",
                                  marker=dict(line=dict(width=0)), hovertemplate="%{text}<extra></extra>"))
    fig.add_trace(go.Scatterpolar(r=[], theta=[], mode="markers", name="Polohy bez relativity",
                                  visible="legendonly", hoverinfo="skip",
                                  marker=dict(size=5, color="rgba(0,0,0,0)",
                                              line=dict(color=theme.MUTED, width=1))))
    fig.add_trace(go.Scatterpolar(r=[], theta=[], mode="text", showlegend=False, hoverinfo="skip",
                                  textposition="top center", textfont=dict(color=theme.SKY_INK, size=12)))
    fig.update_layout(
        # Okolí kruhu zakrývá rám okna kokpitu (assets/clientside.js), proto bez legendy –
        # polohy bez relativity zapíná přepínač na palubní desce.
        # Okraje nahoře a dole: místo pro strop a palubní desku kokpitu.
        height=SKY_HEIGHT, margin=dict(l=28, r=28, t=64, b=84), uirevision="sky",
        paper_bgcolor=theme.SKY_BG, showlegend=False,
        polar=dict(
            bgcolor=theme.SKY_BG,
            radialaxis=dict(range=[0, 180], tickvals=[30, 60, 90, 120, 150, 180],
                            ticktext=["30°", "60°", "90° (bok)", "120°", "150°", "180° (za lodí)"],
                            gridcolor=theme.SKY_HUD_DIM, linecolor=theme.SKY_HUD,
                            tickfont=dict(color=theme.SKY_HUD_TEXT, size=11, family="JetBrains Mono, Consolas, monospace"),
                            angle=90, tickangle=90),
            angularaxis=dict(showticklabels=False, gridcolor=theme.SKY_HUD_DIM, linecolor=theme.SKY_HUD, ticks=""),
        ),
    )
    return fig


@theme.themed
def aberration_figure() -> go.Figure:
    """Křivka aberace: skutečný úhel hvězdy od směru letu → úhel, pod kterým ji vidí posádka.

    Úhlopříčka odpovídá lodi v klidu. Křivku pro aktuální rychlost doplňuje
    JavaScript (stopa 0); stopa 1 je referenční úhlopříčka.
    """
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[], y=[], mode="lines", name="Při aktuální rychlosti",
                             line=dict(color=theme.ENTITY_COLORS["hail_mary"], width=2),
                             hovertemplate="skutečně %{x:.0f}° → vidí %{y:.1f}°<extra></extra>"))
    fig.add_trace(go.Scatter(x=[0, 180], y=[0, 180], mode="lines", name="Loď v klidu",
                             line=dict(color=theme.MUTED, width=1, dash="dash"), hoverinfo="skip"))
    fig.update_layout(title="Kam se posunou hvězdy na obloze",
                      xaxis=dict(title="Skutečný úhel od směru letu [°]", range=[0, 180], dtick=30),
                      yaxis=dict(title="Úhel, pod kterým ji vidí posádka [°]", range=[0, 180], dtick=30),
                      height=360, uirevision="aberration")
    return fig


GRAVITY_HEIGHT = 330


@theme.themed
def gravity_sphere_figure() -> go.Figure:
    """Gravitační kompas: koule se šipkami gravitačního tahu hvězd na loď.

    Python vytvoří jen statickou část (drátěnou kouli, osy x/y/z shodné
    s hvězdnou mapou a prázdné stopy pro šipky). Šipky podle aktuální polohy
    lodi doplňuje a natočení kamery s mapou synchronizuje JavaScript
    (``assets/clientside.js``) – při přehrávání tak nejde nic přes server.

    Pořadí stop (spoléhá na něj JavaScript):
        0 čáry šipek hvězd · 1 hroty šipek hvězd · 2 popisky ·
        3 čára výsledné síly · 4 hrot výsledné síly · 5+ statická koule a osy

    Returns:
        Figure se scénou 3D bez interakce myší (kouli otáčí jen hvězdná mapa).
    """
    fig = go.Figure()
    ink = theme.INK
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="lines", line=dict(width=6), hoverinfo="skip",
                               name="Tah hvězd"))
    fig.add_trace(go.Cone(x=[], y=[], z=[], u=[], v=[], w=[], anchor="tip", sizemode="raw", sizeref=0.22,
                          colorscale=[[0, theme.INK_2], [1, theme.INK_2]], showscale=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="text", textfont=dict(color=theme.INK, size=12),
                               hoverinfo="skip"))
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="lines", line=dict(width=9, color=ink),
                               hoverinfo="skip", name="Výsledná síla"))
    fig.add_trace(go.Cone(x=[], y=[], z=[], u=[], v=[], w=[], anchor="tip", sizemode="raw", sizeref=0.3,
                          colorscale=[[0, ink], [1, ink]], showscale=False, hoverinfo="skip"))

    # Drátěná koule: rovnoběžky a poledníky po 30°.
    xs, ys, zs = [], [], []
    t = np.linspace(0, 2 * np.pi, 73)
    for lat in np.radians([-60, -30, 0, 30, 60]):
        xs += list(np.cos(lat) * np.cos(t)) + [None]
        ys += list(np.cos(lat) * np.sin(t)) + [None]
        zs += list(np.full_like(t, np.sin(lat))) + [None]
    for lon in np.radians(range(0, 180, 30)):
        xs += list(np.cos(t) * np.cos(lon)) + [None]
        ys += list(np.cos(t) * np.sin(lon)) + [None]
        zs += list(np.sin(t)) + [None]
    fig.add_trace(go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", line=dict(color=theme.GRID, width=2),
                               hoverinfo="skip"))
    # Osy shodné s hvězdnou mapou (rovníkové souřadnice).
    for axis, end in (("x", (1.25, 0, 0)), ("y", (0, 1.25, 0)), ("z", (0, 0, 1.25))):
        fig.add_trace(go.Scatter3d(x=[-end[0], end[0]], y=[-end[1], end[1]], z=[-end[2], end[2]],
                                   mode="lines", line=dict(color=theme.AXIS, width=3), hoverinfo="skip"))
        fig.add_trace(go.Scatter3d(x=[end[0] * 1.1], y=[end[1] * 1.1], z=[end[2] * 1.1], mode="text",
                                   text=[axis], textfont=dict(color=theme.MUTED, size=12), hoverinfo="skip"))
    fig.add_trace(go.Scatter3d(x=[0], y=[0], z=[0], mode="markers", hoverinfo="skip",
                               marker=dict(size=6, color=theme.ENTITY_COLORS["hail_mary"], symbol="diamond")))

    hidden = dict(visible=False, range=[-1.35, 1.35])
    fig.update_layout(
        height=GRAVITY_HEIGHT, margin=dict(l=0, r=0, t=0, b=0), showlegend=False,
        uirevision="gravity",
        # Barvy šipek podle spektrální třídy hvězdy předáme JavaScriptu (jediný zdroj barev).
        meta={"spectral_colors": theme.SPECTRAL_COLORS},
        scene=dict(xaxis=hidden, yaxis=hidden, zaxis=hidden, aspectmode="cube", dragmode=False,
                   camera=dict(eye=dict(x=1.2, y=1.2, z=0.7))),
    )
    return fig


def _spans(trajectory: pd.DataFrame, phase: str) -> list[tuple[float, float]]:
    """Souvislé úseky pozemského času, kdy je loď v dané fázi letu."""
    mask = (trajectory["phase"] == phase).to_numpy()
    spans, start = [], None
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = i
        if start is not None and (not flag or i == len(mask) - 1):
            end = i if flag else i - 1
            if end > start:
                spans.append((float(trajectory["t"].iloc[start]), float(trajectory["t"].iloc[end])))
            start = None
    return spans


@theme.themed
def clocks_figure(trajectory: pd.DataFrame, current_t: float,
                  canon_markers: list[tuple[str, float, float]] | None = None,
                  events: list[tuple[float, str]] | None = None) -> go.Figure:
    """Porovnání hodin na Zemi a na lodi (dilatace času).

    Osa x je čas na Zemi; čára „Čas na Zemi“ je proto úhlopříčka a čára
    „Čas posádky“ pod ní ukazuje, kolik času uběhlo na lodi. Vyplněná
    plocha mezi nimi je čas, o který posádka „zestárla méně“.

    Args:
        trajectory: Trajektorie mise (``mission.simulate_mission``).
        current_t: Aktuální čas mise na Zemi [rok] (svislá čára).
        canon_markers: Kánonové hodnoty jako (popisek, čas na Zemi, čas posádky).
        events: Milníky mise jako (čas na Zemi, popisek), např. přílet k Tau Ceti.

    Returns:
        Spojnicový graf; ``layout.shapes[0]`` je čára aktuálního času.
    """
    t, tau = trajectory["t"], trajectory["tau"]
    earth_c, ship_c = theme.ENTITY_COLORS["earth"], theme.ENTITY_COLORS["hail_mary"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t, y=t, name="Čas na Zemi", line=dict(color=earth_c, width=2),
                             hovertemplate="Země: %{y:.2f} roku<extra></extra>"))
    fig.add_trace(go.Scatter(x=t, y=tau, name="Čas posádky", line=dict(color=ship_c, width=2),
                             fill="tonexty", fillcolor="rgba(57,135,229,0.12)",
                             hovertemplate="Posádka: %{y:.2f} roku<extra></extra>"))
    end_t, end_tau = float(t.iloc[-1]), float(tau.iloc[-1])
    fig.add_annotation(x=end_t, y=end_t, text=f"Země: {fmt_years(end_t)}", showarrow=False,
                       xanchor="right", yanchor="bottom", font=dict(color=theme.INK_2))
    fig.add_annotation(x=end_t, y=end_tau, text=f"Posádka: {fmt_years(end_tau)}", showarrow=False,
                       xanchor="right", yanchor="bottom", yshift=6, font=dict(color=theme.INK_2))
    fig.add_annotation(x=end_t * 0.5, y=(end_t * 0.5 + np.interp(end_t * 0.5, t, tau)) / 2,
                       text=f"rozdíl {fmt_years(end_t - end_tau)}", showarrow=False,
                       font=dict(color=theme.INK, size=13))
    shapes = [_now_line(current_t)]
    for x, label in events or []:
        shapes.append(dict(type="line", xref="x", yref="paper", x0=x, x1=x, y0=0, y1=1,
                           line=dict(color=theme.AXIS, width=1), layer="below"))
        fig.add_annotation(x=x, y=1, yref="paper", text=label, showarrow=False, xanchor="left",
                           yanchor="top", xshift=3, font=dict(color=theme.MUTED, size=11))
    for label, x, y in canon_markers or []:
        fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers+text", name=label,
                                 marker=dict(symbol="x", size=11, color=theme.INK),
                                 text=[label], textposition="bottom left",
                                 textfont=dict(color=theme.INK_2),
                                 hovertemplate=f"{label}: %{{y:.2f}} roku<extra></extra>"))
    fig.update_layout(
        title="Hodiny na Zemi a na lodi",
        xaxis_title="Čas od startu na Zemi [rok]", yaxis_title="Uplynulý čas [rok]",
        hovermode="x unified", shapes=shapes, height=400,
    )
    return fig


@theme.themed
def velocity_figure(trajectory: pd.DataFrame, current_t: float) -> go.Figure:
    """Rychlost a Lorentzův faktor v průběhu mise (dva grafy nad sebou).

    Rychlost [c] a γ mají jiné měřítko, proto jsou ve dvou grafech se
    společnou osou x místo jednoho grafu se dvěma osami y. Setrvačný let
    a pobyty u hvězd jsou podbarvené.

    Args:
        trajectory: Trajektorie mise (``mission.simulate_mission``).
        current_t: Aktuální čas mise na Zemi [rok].

    Returns:
        Figure se dvěma řádky; ``layout.shapes[0]`` je čára aktuálního času.
    """
    ship_c = theme.ENTITY_COLORS["hail_mary"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12,
                        subplot_titles=("Rychlost lodi [v/c]", "Lorentzův faktor γ (zpomalení hodin)"))
    fig.add_trace(go.Scatter(x=trajectory["t"], y=trajectory["beta"], name="v/c", showlegend=False,
                             line=dict(color=ship_c, width=2),
                             hovertemplate="v = %{y:.4f} c<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(x=trajectory["t"], y=trajectory["gamma"], name="γ", showlegend=False,
                             line=dict(color=ship_c, width=2),
                             hovertemplate="γ = %{y:.2f}<extra></extra>"), row=2, col=1)
    shapes = [_now_line(current_t)]
    for phase, text, fill in ((PHASE_COAST, "setrvačný let", theme.SHADE),
                              (PHASE_STAY, "pobyt", theme.SHADE_STRONG)):
        for t0, t1 in _spans(trajectory, phase):
            shapes.append(dict(type="rect", xref="x", yref="paper", x0=t0, x1=t1, y0=0, y1=1,
                               line=dict(width=0), fillcolor=fill, layer="below"))
            fig.add_annotation(x=(t0 + t1) / 2, y=0.5, yref="y", text=text, showarrow=False,
                               textangle=-90 if phase == PHASE_STAY else 0,
                               font=dict(color=theme.MUTED, size=12))
    fig.update_layout(height=400, hovermode="x unified", shapes=shapes, margin=dict(t=40))
    fig.update_yaxes(range=[0, 1.05], row=1, col=1)
    fig.update_xaxes(title_text="Čas od startu na Zemi [rok]", row=2, col=1)
    fig.update_yaxes(rangemode="tozero")
    for ann in fig.layout.annotations[:2]:
        ann.font = dict(color=theme.INK, size=14)
    return fig


@theme.themed
def ship_time_heatmap(markers: list[tuple[float, float, str]]) -> go.Figure:
    """Mapa vrstevnic: vlastní čas cesty podle vzdálenosti a zrychlení.

    Kliknutím do grafu uživatel nastaví zrychlení (callback ``heatmap_click``).

    Args:
        markers: Letové etapy aktuální mise jako (vzdálenost [ly], zrychlení [m/s²], popisek).

    Returns:
        Figure s ``go.Contour`` a značkami etap mise.
    """
    distances = np.linspace(0.5, 20.0, 80)
    accels_g = np.linspace(0.1, 3.0, 59)
    z = ship_time_grid(distances, accels_g * G_STANDARD)
    fig = go.Figure(go.Contour(
        x=distances, y=accels_g, z=z, colorscale=theme.SEQ_BLUE,
        contours=dict(start=1, end=20, size=1, showlabels=True,
                      labelfont=dict(color=theme.INK, size=11)),
        line=dict(width=0.5, color=theme.CONTOUR_LINE),
        colorbar=dict(title=dict(text="Čas posádky<br>[rok]", font=dict(color=theme.INK_2)),
                      tickfont=dict(color=theme.MUTED), thickness=12),
        hovertemplate="Vzdálenost %{x:.1f} ly<br>Zrychlení %{y:.2f} g<br>"
                      "Čas posádky %{z:.2f} roku<extra></extra>",
    ))
    if markers:
        fig.add_trace(go.Scatter(
            x=[m[0] for m in markers], y=[m[1] / G_STANDARD for m in markers], mode="markers+text",
            name="Etapy mise", text=[m[2] for m in markers], textposition="top center",
            textfont=dict(color=theme.INK), showlegend=False,
            marker=dict(symbol="star", size=16, color=theme.INK, line=dict(color=theme.PAGE, width=2)),
            hovertemplate="%{text}<br>%{x:.2f} ly, %{y:.2f} g<extra></extra>",
        ))
    fig.update_layout(title="Čas posádky podle cíle a zrychlení (kliknutím nastavíte zrychlení)",
                      xaxis_title="Vzdálenost cíle [ly]", yaxis_title="Vlastní zrychlení [g]",
                      height=400)
    return fig


@theme.themed
def mass_figure(trajectory: pd.DataFrame, current_tau: float, dry_mass_kg: float,
                fuel_kg: float | None) -> go.Figure:
    """Hmotnost lodi během cesty podle raketové rovnice fotonové rakety.

    Osa y je logaritmická: potřebná hmotnost na startu může být stovkykrát
    větší než suchá hmotnost lodi.

    Args:
        trajectory: Trajektorie mise (``mission.simulate_mission``); skok
            nahoru mezi etapami znamená doplnění paliva.
        current_tau: Aktuální vlastní čas posádky [rok].
        dry_mass_kg: Suchá hmotnost lodi [kg] (referenční čára).
        fuel_kg: Palivo podle knihy/filmu [kg] nebo ``None``.

    Returns:
        Figure; ``layout.shapes[0]`` je čára aktuálního času.
    """
    ship_c = theme.ENTITY_COLORS["hail_mary"]
    fig = go.Figure(go.Scatter(
        x=trajectory["tau"], y=trajectory["mass_kg"] / 1000, name="Hmotnost lodi",
        line=dict(color=ship_c, width=2), showlegend=False,
        hovertemplate="Čas posádky %{x:.2f} roku<br>Hmotnost %{y:,.0f} t<extra></extra>",
    ))
    shapes = [_now_line(current_tau)]
    refs = [(dry_mass_kg, "Suchá hmotnost lodi", theme.INK_2)]
    if fuel_kg:
        refs.append((dry_mass_kg + fuel_kg, "Start podle knihy (1. etapa)", theme.ENTITY_COLORS["earth"]))
    for value, label, color in refs:
        shapes.append(dict(type="line", xref="paper", yref="y", x0=0, x1=1, y0=value / 1000,
                           y1=value / 1000, line=dict(color=color, width=1, dash="dash")))
        fig.add_annotation(x=1, xref="paper", y=np.log10(value / 1000), text=f"{label}: {fmt_mass(value)}",
                           showarrow=False, xanchor="right", yanchor="bottom",
                           font=dict(color=color, size=12))
    start = float(trajectory["mass_kg"].iloc[0])
    fig.add_annotation(x=0, y=np.log10(start / 1000), text=f"Potřeba na startu: {fmt_mass(start)}",
                       showarrow=False, xanchor="left", yanchor="bottom", font=dict(color=theme.INK))
    fig.update_layout(title="Hmotnost lodi během cesty (ideální fotonová raketa)",
                      xaxis_title="Čas posádky [rok]", yaxis_title="Hmotnost [t]",
                      yaxis=dict(type="log", dtick=1, tickformat=",.0f"), shapes=shapes, height=400)
    return fig


@theme.themed
def fuel_gap_figure(table: pd.DataFrame) -> go.Figure:
    """Sloupcový graf: palivo potřebné podle fyziky vs. palivo podle knihy.

    Args:
        table: Výstup ``propulsion.fuel_gap_table``.

    Returns:
        Vodorovný seskupený sloupcový graf s logaritmickou osou.
    """
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=table["label"], x=table["available_kg"] / 1000, orientation="h",
        name="Palivo podle knihy", marker_color=theme.ENTITY_COLORS["earth"],
        text=[fmt_mass(v) for v in table["available_kg"]], textposition="outside",
        textfont=dict(color=theme.INK_2),
        hovertemplate="%{y}<br>Podle knihy: %{x:,.0f} t<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        y=table["label"], x=table["required_kg"] / 1000, orientation="h",
        name="Potřeba podle fyziky", marker_color=theme.ENTITY_COLORS["hail_mary"],
        text=[f"{fmt_mass(v)}  ({fmt_number(f, 1)}× víc)"
              for v, f in zip(table["required_kg"], table["shortfall_factor"])],
        textposition="outside", textfont=dict(color=theme.INK_2),
        hovertemplate="%{y}<br>Potřeba: %{x:,.0f} t<extra></extra>",
    ))
    fig.update_layout(title="Kolik paliva by loď skutečně potřebovala",
                      xaxis=dict(type="log", title="Hmotnost paliva [t] (logaritmická osa)",
                                 range=[2.5, 5.3]),
                      barmode="group", bargap=0.35, bargroupgap=0.08, height=330,
                      yaxis=dict(autorange="reversed", automargin=True))
    return fig


@theme.themed
def spread_curve_figure(curve: pd.DataFrame, total_stars: int) -> go.Figure:
    """Počet nakažených hvězd v čase: průměr a pásmo 10.–90. percentilu.

    Args:
        curve: Výstup ``astrophage.spread_curve``.
        total_stars: Počet hvězd v simulaci (horní mez osy).
    """
    color = theme.ENTITY_COLORS["astrophage"]
    fig = go.Figure()
    single_run = bool((curve["p10"] == curve["p90"]).all())
    if not single_run:
        fig.add_trace(go.Scatter(x=curve["t"], y=curve["p90"], line=dict(width=0), showlegend=False,
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=curve["t"], y=curve["p10"], line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(213,81,129,0.2)", name="10.–90. percentil běhů",
                                 hovertemplate="10. percentil: %{y:.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=curve["t"], y=curve["mean"], name="Nakažené hvězdy" if single_run else "Průměr",
                             line=dict(color=color, width=2, shape="hv" if single_run else "linear"),
                             showlegend=not single_run,
                             hovertemplate="%{y:.0f} hvězd<extra></extra>"))
    fig.update_layout(title="Počet nakažených hvězd v čase",
                      xaxis_title="Čas od začátku nákazy [rok]", yaxis_title="Nakažené hvězdy",
                      yaxis_range=[0, total_stars * 1.05], hovermode="x unified", height=380)
    return fig


@theme.themed
def infection_order_figure(stats: pd.DataFrame, catalog: pd.DataFrame, top: int = 15,
                           highlight: tuple[int, ...] = (0, 19799)) -> go.Figure:
    """Pořadí nákazy: medián času, kdy astrofág dorazí k jednotlivým hvězdám.

    Zobrazí ``top`` nejdříve nakažených hvězd a vždy i hvězdy z ``highlight``
    (výchozí Slunce a 40 Eridani), které jsou zvýrazněny plnou barvou;
    ostatní jsou utlumené (zvýraznění jedné řady místo mnoha barev).

    Args:
        stats: Výstup ``astrophage.star_infection_stats``.
        catalog: Katalog hvězd (kvůli názvům).
        top: Kolik nejdříve nakažených hvězd zobrazit.
        highlight: HYG id hvězd, které se zobrazí vždy a zvýrazní.
    """
    df = stats.merge(catalog[["hyg_id", "name"]], on="hyg_id").dropna(subset=["median_arrival"])
    df = df[df["median_arrival"] > 0]
    df = pd.concat([df.nsmallest(top, "median_arrival"), df[df["hyg_id"].isin(highlight)]])
    df = df.drop_duplicates("hyg_id").sort_values("median_arrival")
    key = df["hyg_id"].isin(highlight).to_numpy()
    fig = go.Figure(go.Bar(
        y=df["name"], x=df["median_arrival"], orientation="h",
        marker=dict(color=theme.ENTITY_COLORS["astrophage"], opacity=np.where(key, 1.0, 0.45)),
        text=np.where(key, [f"{fmt_number(v, 0)} let" for v in df["median_arrival"]], ""),
        textposition="outside", textfont=dict(color=theme.INK),
        customdata=np.stack([df["probability"] * 100], axis=-1),
        hovertemplate="<b>%{y}</b><br>Medián nákazy: %{x:.0f} let<br>"
                      "Pravděpodobnost: %{customdata[0]:.0f} %<extra></extra>",
    ))
    fig.update_layout(title="Kdy astrofág dorazí k hvězdám (zvýrazněno Slunce a Erid)",
                      xaxis_title="Medián času nákazy [rok]", height=420,
                      yaxis=dict(autorange="reversed", automargin=True))
    return fig

@theme.themed
def solar_figure(with_taumoeba: pd.DataFrame, without: pd.DataFrame,
                 release_year: float | None) -> go.Figure:
    """Svítivost Slunce a změna teploty Země se zásahem taumébou i bez něj.

    Dva grafy nad sebou se společnou časovou osou (jiné jednotky).

    Args:
        with_taumoeba: Časová řada modelu ``astrophage.solar_dimming`` se zásahem.
        without: Časová řada modelu ``astrophage.solar_dimming`` bez zásahu.
        release_year: Rok vypuštění tauméby (svislá čára) nebo ``None``.

    Returns:
        Figure se dvěma řádky a sdílenou časovou osou.
    """
    c_astro, c_tau = theme.ENTITY_COLORS["astrophage"], theme.ENTITY_COLORS["taumoeba"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12,
                        subplot_titles=("Svítivost Slunce [% dnešní hodnoty]", "Změna průměrné teploty Země [°C]"))
    for df, name, color, show in ((without, "Bez zásahu", c_astro, True),
                                  (with_taumoeba, "S taumébou", c_tau, True)):
        fig.add_trace(go.Scatter(x=df["t"], y=df["luminosity"] * 100, name=name, legendgroup=name,
                                 line=dict(color=color, width=2), showlegend=show,
                                 hovertemplate=f"{name}: %{{y:.2f}} %<extra></extra>"), row=1, col=1)
        fig.add_trace(go.Scatter(x=df["t"], y=df["temperature_change"], name=name, legendgroup=name,
                                 customdata=df["temperature_c"],
                                 line=dict(color=color, width=2), showlegend=False,
                                 hovertemplate=f"{name}: %{{y:.2f}} °C (průměr %{{customdata:.1f}} °C)"
                                               "<extra></extra>"), row=2, col=1)
    shapes = []
    if release_year is not None:
        shapes.append(dict(type="line", xref="x", yref="paper", x0=release_year, x1=release_year,
                           y0=0, y1=1, line=dict(color=c_tau, width=1, dash="dot")))
        fig.add_annotation(x=release_year, y=0, yref="paper", text=" vypuštění tauméby",
                           showarrow=False, xanchor="left", yanchor="bottom",
                           font=dict(color=theme.INK_2, size=12))
    fig.update_layout(height=450, hovermode="x unified", shapes=shapes, margin=dict(t=90),
                      legend=dict(y=1.13))
    fig.update_xaxes(title_text="Rok od objevu Petrovovy linie", row=2, col=1)
    for ann in fig.layout.annotations[:2]:
        ann.font = dict(color=theme.INK, size=14)
    return fig


@theme.themed
def phase_figure(df: pd.DataFrame, release_year: float | None) -> go.Figure:
    """Fázový diagram dravec–kořist: astrofág vs. tauméba po vypuštění.

    Obě osy jsou logaritmické: populace astrofága se během pár let zhroutí
    o mnoho řádů, což by na lineární ose splynulo s nulou.

    Args:
        df: Výstup ``astrophage.solar_dimming`` (se zásahem).
        release_year: Rok vypuštění tauméby.
    """
    after = df[df["t"] >= release_year] if release_year is not None else df.iloc[0:0]
    fig = go.Figure()
    if len(after) > 1:
        x = after["astrophage"].clip(lower=1e-12)
        y = after["taumoeba"].clip(lower=1e-12)
        fig.add_trace(go.Scatter(
            x=x, y=y, mode="lines", name="Vývoj populací",
            line=dict(color=theme.ENTITY_COLORS["taumoeba"], width=2), customdata=after["t"],
            hovertemplate="Rok %{customdata:.1f}<br>Astrofág %{x:.2e}<br>Tauméba %{y:.2e}<extra></extra>",
        ))
        ends = [0, len(after) - 1]
        fig.add_trace(go.Scatter(
            x=x.iloc[ends], y=y.iloc[ends], mode="markers+text",
            text=[f"vypuštění (rok {fmt_number(release_year, 0)})", "konec simulace"],
            textposition=["top left", "bottom right"], textfont=dict(color=theme.INK_2),
            marker=dict(size=9, color=theme.INK), showlegend=False, hoverinfo="skip",
        ))
    else:
        fig.add_annotation(text="Tauméba nebyla v simulovaném období vypuštěna.", showarrow=False,
                           x=0.5, y=0.5, xref="paper", yref="paper", font=dict(color=theme.INK_2))
    fig.update_layout(title="Dravec a kořist: tauméba požírá astrofága",
                      xaxis=dict(type="log", title="Astrofág [podíl kapacity Slunce] (log)",
                                 exponentformat="power"),
                      yaxis=dict(type="log", title="Tauméba [relativní populace] (log)",
                                 exponentformat="power"),
                      height=450, showlegend=False)
    return fig

@theme.themed
def spectrum_figure() -> go.Figure:
    """Spektrum Slunce (Planckův zákon) a emisní čára astrofága (Petrovova linie).

    Obě křivky jsou normovány na své maximum – graf ukazuje polohu ve
    spektru, ne absolutní intenzitu.
    """
    lam = np.logspace(np.log10(0.1e-6), np.log10(100e-6), 600)
    sun = planck_radiance(lam, SUN_TEMPERATURE_K)
    sun = sun / sun.max()
    width = 0.15e-6
    line = np.exp(-0.5 * ((lam - PETROVA_WAVELENGTH_M) / width) ** 2)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=lam * 1e6, y=sun, name=f"Slunce – černé těleso {fmt_number(SUN_TEMPERATURE_K, 0)} K",
                             line=dict(color=theme.INK_2, width=2), fill="tozeroy",
                             fillcolor="rgba(195,194,183,0.12)",
                             hovertemplate="%{x:.2f} μm: %{y:.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=lam * 1e6, y=line, name="Astrofág – Petrovova linie 25,984 μm",
                             line=dict(color=theme.ENTITY_COLORS["astrophage"], width=2),
                             hovertemplate="%{x:.2f} μm: %{y:.3f}<extra></extra>"))
    fig.add_vrect(x0=0.38, x1=0.75, fillcolor=theme.SHADE_STRONG, line_width=0)
    # Na logaritmické ose se poloha popisku zadává jako log10(x); add_vrect ji
    # počítá lineárně, proto popisek přidáváme ručně.
    fig.add_annotation(x=np.log10(0.38), y=1, yref="paper", text="viditelné světlo",
                       showarrow=False, xanchor="left", yanchor="top",
                       font=dict(color=theme.MUTED, size=12))
    fig.update_layout(title="Proč je Petrovova linie vidět: astrofág září daleko od maxima Slunce",
                      xaxis=dict(type="log", title="Vlnová délka [μm] (logaritmická osa)",
                                 tickvals=[0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100]),
                      yaxis_title="Relativní intenzita", height=380, hovermode="x unified")
    return fig
