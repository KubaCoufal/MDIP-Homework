"""Interaktivita dashboardu (callbacky Dash).

Tok dat::

    ovladače mise ──► compute_trajectory ──► trajectory-store ─┬─► update_trip_figures (grafy)
                                                               ├─► update_map (3D mapa)
                                                               └─► syncClock (prohlížeč)
    hodiny mise (posuvník / přehrávání) ──► syncClock (prohlížeč) ──► poloha lodi, čáry „teď“, ukazatele

Proč ``dcc.Store``: trajektorie se spočítá jednou a sdílí ji několik
callbacků i JavaScript v prohlížeči, takže se fyzika nepočítá opakovaně.

Proč clientside callbacky pro hodiny mise: při přehrávání se čas mění
20× za sekundu. Kdyby každý krok šel přes server (dotaz, výpočet,
odpověď, překreslení), animace by trhala a stránka blikala. Trajektorie
už je v prohlížeči (``trajectory-store``), proto JavaScript v
``assets/clientside.js`` jen interpoluje uložená data a posune loď přímo
funkcí ``Plotly.restyle`` – bez serveru a bez překreslení celých grafů.
"""

from __future__ import annotations

from dataclasses import replace
from urllib.parse import parse_qs

import numpy as np
import pandas as pd
from dash import ClientsideFunction, Dash, Input, Output, State, html, no_update
from dash.exceptions import PreventUpdate

from . import figures, theme
from .astrophage import (simulate_nearest_spread, simulate_spread, solar_dimming, spread_curve,
                         spread_edges, star_infection_stats)
from .constants import G_STANDARD
from .formatting import fmt_mass, fmt_number, fmt_years
from .layout import CUSTOM_SCENARIO, star_options
from .mission import Leg, MissionError, leg_results_to_store, simulate_mission
from .presets import ERID_ID, SCENARIOS, SOL_ID, TAU_CETI_ID, Scenario, fuel_gap_cases
from .propulsion import fuel_flow_kg_s, fuel_gap_table
from .relativity import state_at_earth_time
from .stars import CatalogError, SPECTRAL_LABELS, from_store, parse_upload, star_by_id, to_store

TAB_VALUES = {"map", "sky", "relativity", "propulsion", "astrophage", "data"}

# Pomocné trasy na mapě: (klíč vrstvy, popisek, odkud, kam, styl čáry).
EXTRA_ROUTES = [
    ("blip_a", "Blip-A (Rocky)", ERID_ID, TAU_CETI_ID, "solid"),
    ("beetles", "Beetles (zpráva domů)", TAU_CETI_ID, SOL_ID, "dash"),
]

STATUS_LEVEL = {"kánon": "ok", "odhad": "warning", "vlastní": "info"}


def _alert(text: str, level: str = "info") -> html.Div:
    """Upozornění s ikonou; barva nikdy nenese význam sama (ikona + text)."""
    icon = {"info": "ℹ", "warning": "⚠", "error": "✖", "ok": "✔"}[level]
    return html.Div(f"{icon} {text}", className=f"alert alert-{level}")


def _xyz(catalog: pd.DataFrame, hyg_id: int) -> np.ndarray:
    """Souřadnice hvězdy jako pole [x, y, z] (ly)."""
    star = star_by_id(catalog, hyg_id)
    return star[["x_ly", "y_ly", "z_ly"]].to_numpy(dtype=float)


def _short_name(catalog: pd.DataFrame, hyg_id: int) -> str:
    """Krátký název hvězdy pro popisky (bez závorky)."""
    return figures.LABELLED_STARS.get(hyg_id, str(star_by_id(catalog, hyg_id)["name"])).split(" (")[0]


def build_legs(scenario: Scenario | None, origin: int, dest: int, accel: float,
               fuel_kg: float, catalog: pd.DataFrame) -> tuple[list[Leg], bool]:
    """Sestaví etapy mise z ovladačů.

    Pokud start a cíl odpovídají scénáři, použijí se jeho etapy a ovladače
    upraví první letovou etapu. Jinak vznikne jednoduchá mise o jedné etapě.

    Args:
        scenario: Zvolený přednastavený scénář nebo ``None`` (vlastní nastavení).
        origin: HYG id výchozí hvězdy.
        dest: HYG id cílové hvězdy.
        accel: Vlastní zrychlení lodi [m/s²].
        fuel_kg: Dostupné palivo na startu [kg].
        catalog: Aktuální katalog hvězd.

    Returns:
        Dvojice (etapy, zda se parametry liší od scénáře).
    """
    if scenario and origin == scenario.origin_id and dest == scenario.destination_id:
        first = scenario.first_travel
        modified = abs(first.accel_ms2 - accel) > 0.01 or (first.fuel_kg or 0) != fuel_kg
        changed = replace(first, accel_ms2=accel, fuel_kg=fuel_kg if fuel_kg > 0 else first.fuel_kg,
                          status="vlastní", canon_ship_time=None) if modified else first
        return [changed if leg is first else leg for leg in scenario.legs], modified
    label = f"{_short_name(catalog, origin)} → {_short_name(catalog, dest)}"
    return [Leg("travel", origin, dest, label, accel_ms2=accel, fuel_kg=fuel_kg or None,
                status="vlastní", source="nastaveno uživatelem")], scenario is not None


def _legs_table(results: list[dict]) -> html.Table:
    """Tabulka etap mise se statusem zdroje (kánon / odhad / vlastní)."""
    header = ["#", "Etapa", "Vzdálenost", "Zrychlení", "Čas posádky", "Čas na Zemi", "Zdroj"]
    rows = []
    for r in results:
        travel = r["kind"] == "travel"
        status = html.Span(r["status"], className=f"badge badge-{STATUS_LEVEL.get(r['status'], 'info')}")
        rows.append(html.Tr([
            html.Td(str(r["index"] + 1)), html.Td(r["label"]),
            html.Td(f"{fmt_number(r['distance_ly'], 2)} ly" if travel else "–"),
            html.Td(f"{fmt_number(r['accel_ms2'] / G_STANDARD, 2)} g" if travel else "–"),
            html.Td(fmt_years(r["ship_time_yr"])), html.Td(fmt_years(r["earth_time_yr"])),
            html.Td([status, html.Span(f" {r['source']}", className="muted")]),
        ]))
    return html.Table([html.Thead(html.Tr([html.Th(h) for h in header])), html.Tbody(rows)],
                      className="legs-table")


def register_callbacks(app: Dash) -> None:
    """Zaregistruje všechny callbacky aplikace.

    Args:
        app: Instance ``dash.Dash``, na kterou se callbacky připojí.
    """

    @app.callback(
        Output("accel", "value"), Output("dry-mass", "value"), Output("fuel", "value"),
        Output("fuel-limit", "value"), Output("origin", "value"),
        Output("destination", "value", allow_duplicate=True),
        Input("scenario", "value"), Input("reset", "n_clicks"),
        prevent_initial_call=True,
    )
    def apply_scenario(scenario_key: str, _reset: int | None):
        """Nastaví ovladače mise podle zvoleného scénáře (i po kliknutí na „Obnovit“)."""
        if scenario_key == CUSTOM_SCENARIO:
            raise PreventUpdate
        s = SCENARIOS[scenario_key]
        return (round(s.accel_ms2, 2), s.dry_mass_kg / 1000, (s.fuel_kg or 0) / 1000,
                ["on"] if s.fuel_limited else [], s.origin_id, s.destination_id)

    @app.callback(
        Output("trajectory-store", "data"), Output("trip-alerts", "children"),
        Output("clock", "max"), Output("clock", "marks"), Output("clock", "value"),
        Output("scenario-description", "children"), Output("legs-table", "children"),
        Input("accel", "value"), Input("dry-mass", "value"), Input("fuel", "value"),
        Input("fuel-limit", "value"), Input("origin", "value"), Input("destination", "value"),
        Input("catalog-store", "data"),
        State("scenario", "value"), State("clock", "value"),
    )
    def compute_trajectory(accel, dry_t, fuel_t, fuel_limit, origin, dest, catalog_data,
                           scenario_key, clock_value):
        """Spočítá trajektorii mise ze všech ovladačů a uloží ji do Store.

        Neplatné vstupy (prázdné pole, start = cíl, chybějící hvězda) nevedou
        k pádu: zobrazí se chybová hláška a grafy zůstanou v posledním platném stavu.
        """
        scenario = SCENARIOS.get(scenario_key)
        description = scenario.description if scenario else "Vlastní parametry mise."

        def fail(message: str):
            return no_update, _alert(message, "error"), no_update, no_update, no_update, description, no_update

        if accel is None or dry_t is None or fuel_t is None:
            return fail("Zadejte platné hodnoty zrychlení, hmotnosti a paliva "
                        "(hmotnost 1–10 000 t, palivo 0–1 000 000 t).")
        if origin == dest:
            return fail("Start a cíl musí být různé hvězdy.")
        catalog = from_store(catalog_data)
        dry_kg, fuel_kg = float(dry_t) * 1000, float(fuel_t) * 1000
        limited = "on" in (fuel_limit or [])
        try:
            legs, modified = build_legs(scenario, origin, dest, float(accel), fuel_kg, catalog)
            positions = {i: _xyz(catalog, i) for leg in legs for i in (leg.origin_id, leg.destination_id)}
            trajectory, results = simulate_mission(legs, positions, dry_kg, limited)
        except KeyError as exc:
            return fail(f"{exc.args[0]} Vyberte jinou hvězdu.")
        except (MissionError, ValueError) as exc:
            return fail(str(exc))
        if modified:
            description += " (Parametry jsou upravené oproti scénáři.)"

        alerts, gaps = [], []
        for r in results:
            if r.kind != "travel" or not r.fuel_kg:
                continue
            if not limited and r.required_fuel_kg > r.fuel_kg:
                gaps.append(f"etapa {r.index + 1} ({r.label}) potřebuje {fmt_mass(r.required_fuel_kg)}, "
                            f"tj. {fmt_number(r.required_fuel_kg / r.fuel_kg, 1)}× víc než {fmt_mass(r.fuel_kg)}")
            if limited and r.coasting:
                alerts.append(_alert(f"Etapa {r.index + 1} ({r.label}): palivo stačí jen na "
                                     f"{fmt_number(r.peak_beta, 3)} c, zbytek cesty loď plachtí.", "info"))
        if gaps:
            alerts.insert(0, _alert("Fyzika nesouhlasí s příběhem: " + "; ".join(gaps)
                                    + ". Zapněte „Omezit let dostupným palivem“ a uvidíte reálný průběh.",
                                    "warning"))
        if any(r.status == "odhad" for r in results):
            alerts.append(_alert("Mise obsahuje etapy, ke kterým kniha neuvádí čísla – "
                                 "jsou označené „odhad“ v tabulce etap.", "info"))
        if trajectory["gamma"].max() > 1000:
            alerts.append(_alert("Extrémní parametry: γ přesahuje 1 000. Výpočet je stabilní "
                                 "(rapidita), ale takovou loď nelze postavit.", "warning"))

        total_t = float(trajectory["t"].iloc[-1])
        marks = {0: "start"}
        for r in results:
            if r.kind == "travel" and r.end_t - min(marks, key=lambda m: abs(m - r.end_t)) > 0.04 * total_t:
                marks[round(r.end_t, 2)] = _short_name(catalog, r.destination_id)
        waypoints = [positions[legs[0].origin_id].tolist()] + \
                    [positions[leg.destination_id].tolist() for leg in legs if leg.kind == "travel"]
        waypoint_x = [0.0] + list(np.cumsum([r.distance_ly for r in results if r.kind == "travel"]))
        stored_legs = leg_results_to_store(results)
        # Směr letu každé etapy (pro pohled z lodi); pobyt přebírá směr následující etapy.
        travel_dirs = [(positions[leg.destination_id] - positions[leg.origin_id]) for leg in legs]
        leg_dirs = []
        for i, leg in enumerate(legs):
            candidates = [j for j in list(range(i, len(legs))) + list(range(i - 1, -1, -1))
                          if legs[j].kind == "travel"]
            d = travel_dirs[candidates[0]]
            leg_dirs.append((d / np.linalg.norm(d)).tolist())
        store = {
            "columns": trajectory.to_dict("list"),
            "legs": stored_legs,
            "waypoints": waypoints,
            "waypoint_x": waypoint_x,
            "leg_dirs": leg_dirs,
            "total_distance_ly": waypoint_x[-1],
            "dry_mass_kg": dry_kg,
            "first_fuel_kg": next((leg.fuel_kg for leg in legs if leg.kind == "travel"), None),
        }
        return (store, alerts, round(total_t, 2), marks, min(clock_value or 0, round(total_t, 2)),
                description, _legs_table(stored_legs))

    @app.callback(
        Output("clocks", "figure"), Output("velocity", "figure"), Output("heatmap", "figure"),
        Output("mass", "figure"), Output("propulsion-facts", "children"),
        Input("trajectory-store", "data"), Input("theme-store", "data"), State("clock", "value"),
    )
    def update_trip_figures(data: dict | None, theme_mode: str | None, clock_value: float | None):
        """Překreslí grafy záložek Dilatace času a Pohon po změně trajektorie."""
        if not data:
            raise PreventUpdate
        traj = pd.DataFrame(data["columns"])
        legs = data["legs"]
        state = state_at_earth_time(traj, clock_value or 0)
        travel = [r for r in legs if r["kind"] == "travel"]
        canon = [(r["canon_label"], r["end_t"], r["start_tau"] + r["canon_ship_time"])
                 for r in travel if r["canon_label"]]
        # Jen přílety: odlet po krátkém pobytu by se s popiskem příletu překrýval.
        events = [(r["end_t"], "přílet: " + r["label"].split("→")[-1].strip()) for r in travel[:-1]]
        markers = [(r["distance_ly"], r["accel_ms2"], f"Etapa {r['index'] + 1}") for r in travel]
        required = sum(r["required_fuel_kg"] for r in travel)
        start_mass = float(traj["mass_kg"].iloc[0])
        facts = [
            _fact("Palivo potřebné pro celou misi", fmt_mass(required)),
            _fact("Počet letových etap", str(len(travel))),
            _fact("Spotřeba při startu", f"{fmt_number(fuel_flow_kg_s(start_mass, travel[0]['accel_ms2']) * 1000, 1)} g/s"),
            _fact("Maximální rychlost", f"{fmt_number(max(r['peak_beta'] for r in travel), 4)} c"),
        ]
        return (
            figures.clocks_figure(traj, state["t"], canon, events, theme_mode=theme_mode),
            figures.velocity_figure(traj, state["t"], theme_mode=theme_mode),
            figures.ship_time_heatmap(markers, theme_mode=theme_mode),
            figures.mass_figure(traj, state["tau"], data["dry_mass_kg"], data["first_fuel_kg"],
                                theme_mode=theme_mode),
            facts,
        )

    @app.callback(
        Output("star-map", "figure"),
        Input("trajectory-store", "data"), Input("layers", "value"), Input("color-mode", "value"),
        Input("spread-store", "data"), Input("catalog-store", "data"), Input("selected-star", "data"),
        Input("theme-store", "data"), State("clock", "value"),
    )
    def update_map(data, layers, color_mode, spread, catalog_data, selected, theme_mode, clock_value):
        """Překreslí 3D mapu po změně trasy, vrstev, barevného režimu nebo katalogu."""
        if not data:
            raise PreventUpdate
        catalog = from_store(catalog_data)
        layers = layers or []
        waypoints = np.array(data["waypoints"])
        routes = []
        if "hail_mary" in layers:
            routes.append({"name": "Hail Mary – trasa mise", "color": theme.ENTITY_COLORS["hail_mary"],
                           "points": waypoints, "dash": "dot"})
        for key, label, a, b, dash in EXTRA_ROUTES:
            if key in layers:
                try:
                    routes.append({"name": label, "color": theme.ENTITY_COLORS[key],
                                   "points": np.array([_xyz(catalog, a), _xyz(catalog, b)]), "dash": dash})
                except KeyError:
                    continue  # hvězda v nahraném katalogu chybí – trasu vynecháme
        state = state_at_earth_time(pd.DataFrame(data["columns"]), clock_value or 0)
        ship = np.array([state["px"], state["py"], state["pz"]])
        passed = waypoints[np.array(data["waypoint_x"]) < state["x"]]
        travelled = np.vstack([passed, ship]) if len(passed) else np.array([ship, ship])
        show_infection = bool(spread) and color_mode == "infection"
        infection = pd.DataFrame(spread["stats"]) if show_infection else None
        edges = [tuple(e) for e in spread.get("edges", [])] if show_infection else None
        return figures.star_map(catalog, routes, tuple(ship), travelled, color_mode, infection, selected,
                                edges=edges, theme_mode=theme_mode)

    # Hodiny mise běží v prohlížeči (assets/clientside.js), viz docstring modulu.
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="syncClock"),
        Output("kpi-earth", "children"), Output("kpi-earth-sub", "children"),
        Output("kpi-ship", "children"), Output("kpi-ship-sub", "children"),
        Output("kpi-speed", "children"), Output("kpi-speed-sub", "children"),
        Output("kpi-gamma", "children"), Output("kpi-gamma-sub", "children"),
        Output("kpi-distance", "children"), Output("kpi-distance-sub", "children"),
        Output("kpi-mass", "children"), Output("kpi-mass-sub", "children"),
        Output("clock-readout", "children"), Output("gravity-list", "children"),
        Output("sky-facts", "children"), Output("amaze", "className"),
        Input("clock", "value"), Input("trajectory-store", "data"), Input("tabs", "value"),
        Input("catalog-store", "data"), Input("sky-range", "value"), Input("theme-store", "data"),
        Input("sky-rest", "n_clicks"),
    )
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="togglePlay"),
        Output("clock", "value", allow_duplicate=True), Output("tick", "disabled"),
        Output("play", "children"),
        Input("play", "n_clicks"), Input("tick", "n_intervals"),
        State("clock", "value"), State("clock", "max"), State("tick", "disabled"),
        prevent_initial_call=True,
    )

    @app.callback(Output("tabs", "value"), Input("url", "search"))
    def open_tab_from_url(search: str | None):
        """Otevře záložku podle parametru adresy ``?tab=...`` (sdílitelné odkazy)."""
        tab = parse_qs((search or "").lstrip("?")).get("tab", [None])[0]
        if tab not in TAB_VALUES:
            raise PreventUpdate
        return tab

    @app.callback(
        Output("accel", "value", allow_duplicate=True),
        Input("heatmap", "clickData"), prevent_initial_call=True,
    )
    def heatmap_click(click):
        """Kliknutí do mapy vrstevnic nastaví zrychlení (osa y je v g)."""
        if not click or not click.get("points"):
            raise PreventUpdate
        # Převod z násobků g zpět na m/s² a oříznutí do rozsahu posuvníku (1–30 m/s²).
        accel_g = click["points"][0]["y"]
        return round(float(np.clip(accel_g * G_STANDARD, 1, 30)), 1)

    @app.callback(
        Output("selected-star", "data"), Output("star-info", "children"),
        Output("set-destination", "disabled"),
        Input("star-map", "clickData"), State("catalog-store", "data"),
        prevent_initial_call=True,
    )
    def select_star(click, catalog_data):
        """Po kliknutí na hvězdu zobrazí její údaje v postranním panelu."""
        point = (click or {}).get("points", [{}])[0]
        hyg_id = point.get("customdata")
        if hyg_id is None:
            raise PreventUpdate  # klik na trasu nebo loď, ne na hvězdu
        catalog = from_store(catalog_data)
        try:
            star = star_by_id(catalog, hyg_id)
        except KeyError:
            raise PreventUpdate
        rows = [("Vzdálenost od Slunce", f"{fmt_number(star['distance_ly'], 2)} ly"),
                ("Spektrální typ", star["spectral_type"] or "neznámý"),
                ("Třída", SPECTRAL_LABELS.get(star["spectral_class"], "neznámá")),
                ("Svítivost", f"{fmt_number(star['luminosity_sun'], 4)} L☉"
                 if pd.notna(star["luminosity_sun"]) else "–"),
                ("Souhvězdí", star["constellation"] or "–")]
        info = [html.Div(star["name"], className="star-name"),
                html.Table([html.Tr([html.Td(k), html.Td(v)]) for k, v in rows])]
        return int(hyg_id), info, False

    @app.callback(
        Output("destination", "value", allow_duplicate=True),
        Output("scenario", "value"),
        Input("set-destination", "n_clicks"), State("selected-star", "data"), State("origin", "value"),
        prevent_initial_call=True,
    )
    def set_destination(_n, selected, origin):
        """Tlačítko „Nastavit jako cíl“ přepne cíl mise na vybranou hvězdu."""
        if selected is None or selected == origin:
            raise PreventUpdate
        return selected, CUSTOM_SCENARIO

    @app.callback(
        Output("catalog-store", "data"), Output("upload-status", "children"),
        Output("origin", "options"), Output("destination", "options"),
        Output("spread-origin", "options"), Output("star-table", "data"),
        Input("upload", "contents"), State("upload", "filename"),
        prevent_initial_call=True,
    )
    def upload_catalog(contents, filename):
        """Nahrání vlastního katalogu. Při chybě zůstává původní katalog."""
        try:
            catalog, warnings = parse_upload(contents, filename)
        except CatalogError as exc:
            return (no_update, _alert(f"Katalog nebyl načten: {exc}", "error"),
                    no_update, no_update, no_update, no_update)
        missing = [name for hid, name in ((SOL_ID, "Slunce"), (TAU_CETI_ID, "Tau Ceti"), (ERID_ID, "40 Eridani A"))
                   if not (catalog["hyg_id"] == hid).any()]
        status = [_alert(f"Načteno {len(catalog)} hvězd ze souboru {filename}.", "ok")]
        status += [_alert(w, "info") for w in warnings]
        if missing:
            status.append(_alert("V katalogu chybí " + ", ".join(missing)
                                 + " – zvolte start a cíl ručně.", "warning"))
        options = star_options(catalog)
        return to_store(catalog), status, options, options, options, to_store(catalog)

    @app.callback(Output("spread-reach", "disabled"), Output("spread-seed", "disabled"),
                  Input("spread-model", "value"))
    def toggle_random_controls(model: str):
        """Dosah skoku a seed mají smysl jen u náhodného modelu."""
        return model != "random", model != "random"

    @app.callback(
        Output("spread-store", "data"), Output("spread-curve", "figure"),
        Output("infection-order", "figure"), Output("spread-status", "children"),
        Output("spread-map", "figure"),
        Input("spread-model", "value"), Input("spread-origin", "value"), Input("spread-speed", "value"),
        Input("spread-reach", "value"), Input("spread-horizon", "value"), Input("spread-seed", "value"),
        Input("catalog-store", "data"), Input("theme-store", "data"),
    )
    def run_spread(model, origin, speed, reach, horizon, seed, catalog_data, theme_mode):
        """Spustí zvolený model šíření astrofága a vykreslí mapu, křivku a pořadí nákazy."""
        catalog = from_store(catalog_data)
        positions = catalog[["x_ly", "y_ly", "z_ly"]].to_numpy(float)
        ids = catalog["hyg_id"].to_numpy()
        try:
            if model == "nearest":
                result = simulate_nearest_spread(positions, ids, int(origin), float(speed))
            else:
                result = simulate_spread(positions, ids, int(origin), float(speed), float(reach),
                                         seed=int(seed if seed is not None else 42))
        except (ValueError, TypeError) as exc:
            return (no_update, no_update, no_update, _alert(f"Simulace neproběhla: {exc}", "error"),
                    no_update)
        stats = star_infection_stats(result, float(horizon))
        curve = spread_curve(result, float(horizon))
        edges = spread_edges(result, float(horizon))
        status = [_alert(w, "info") for w in result.warnings]
        never = int((stats["probability"] == 0).sum())
        if never:
            status.append(_alert(f"{never} hvězd se v horizontu {fmt_number(horizon, 0)} let "
                                 + ("nenakazilo." if model == "nearest" else "nenakazilo v žádném běhu."),
                                 "info"))
        spread_map = figures.star_map(catalog, [], None, None, "infection", stats, int(origin),
                                      edges=edges, selected_label="Počátek nákazy", height=560,
                                      uirevision="spreadmap", theme_mode=theme_mode)
        return ({"stats": stats.replace({np.nan: None}).to_dict("records"), "edges": edges, "model": model},
                figures.spread_curve_figure(curve, len(result.star_ids), theme_mode=theme_mode),
                figures.infection_order_figure(stats, catalog, theme_mode=theme_mode), status, spread_map)

    @app.callback(
        Output("solar", "figure"), Output("phase", "figure"),
        Input("release-year", "value"), Input("growth-rate", "value"), Input("feedback", "value"),
        Input("theme-store", "data"),
    )
    def update_solar(release_year, growth, feedback, theme_mode):
        """Přepočítá model stmívání Slunce a dravce–kořisti."""
        params = dict(growth_rate=float(growth), climate_feedback=float(feedback))
        with_t = solar_dimming(release_year=float(release_year), **params)
        without = solar_dimming(release_year=None, **params)
        return (figures.solar_figure(with_t, without, float(release_year), theme_mode=theme_mode),
                figures.phase_figure(with_t, float(release_year), theme_mode=theme_mode))

    @app.callback(
        Output("gravity-sphere", "figure"), Output("sky", "figure"), Output("aberration", "figure"),
        Output("fuel-gap", "figure"), Output("spectrum", "figure"),
        Input("theme-store", "data"),
    )
    def update_static_figures(theme_mode):
        """Grafy nezávislé na ovladačích – překreslí se jen při změně světlého/tmavého režimu."""
        return (figures.gravity_sphere_figure(theme_mode=theme_mode),
                figures.sky_figure(theme_mode=theme_mode),
                figures.aberration_figure(theme_mode=theme_mode),
                figures.fuel_gap_figure(fuel_gap_table(fuel_gap_cases()), theme_mode=theme_mode),
                figures.spectrum_figure(theme_mode=theme_mode))

    # Světlý / tmavý režim: přepnutí tlačítkem a nastavení atributu data-theme na <html>.
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="toggleTheme"),
        Output("theme-store", "data"), Input("theme-toggle", "n_clicks"), State("theme-store", "data"),
        prevent_initial_call=True,
    )
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="applyTheme"),
        Output("theme-toggle", "children"), Input("theme-store", "data"),
    )

    # Průvodce pro nového uživatele (assets/clientside.js).
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="tourAutoStart"),
        Output("tour-step", "data"), Input("tour-seen", "data"),
    )
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="tourNavigate"),
        Output("tour-step", "data", allow_duplicate=True), Output("tour-seen", "data"),
        Input("tour-start", "n_clicks"), Input("tour-next", "n_clicks"), Input("tour-back", "n_clicks"),
        Input("tour-skip", "n_clicks"), State("tour-step", "data"), State("tour-steps", "data"),
        prevent_initial_call=True,
    )
    app.clientside_callback(
        ClientsideFunction(namespace="hailmary", function_name="tourShow"),
        Output("tour", "className"), Output("tour-title", "children"), Output("tour-text", "children"),
        Output("tour-progress", "children"), Output("tour-next", "children"),
        Output("tour-back", "disabled"), Output("tabs", "value", allow_duplicate=True),
        Input("tour-step", "data"), State("tour-steps", "data"),
        prevent_initial_call=True,
    )


def _fact(label: str, value: str) -> html.Div:
    """Dlaždice s jedním údajem v záložce Pohon."""
    return html.Div([html.Div(label, className="kpi-label"), html.Div(value, className="kpi-value")],
                    className="kpi")
