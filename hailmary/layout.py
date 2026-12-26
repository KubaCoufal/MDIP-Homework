"""Rozvržení stránky Dash (komponenty a jejich ID).

Struktura stránky shora dolů:

1. Záhlaví s názvem a krátkým vysvětlením.
2. Panel mise – všechny ovladače, které platí pro celou stránku (scénář,
   trasa, zrychlení, hmotnost, palivo). Jsou nad všemi grafy, aby bylo
   jasné, že ovlivňují všechny záložky.
3. Hodiny mise – posuvník času s tlačítkem přehrávání.
4. Řada ukazatelů (čas na Zemi, čas posádky, rychlost, γ, vzdálenost, hmotnost).
5. Záložky: Hvězdná mapa · Pohled z lodi · Dilatace času · Pohon a palivo · Astrofág · Data a zdroje.

ID komponent jsou soustředěna v této části, callbacky na ně odkazují
v ``callbacks.py``.
"""

from __future__ import annotations

import pandas as pd
from dash import dash_table, dcc, html

from . import figures
from .constants import G_STANDARD
from .presets import DEFAULT_SCENARIO, SCENARIOS, TAU_CETI_ID, fuel_gap_cases
from .propulsion import fuel_gap_table
from .stars import to_store

CUSTOM_SCENARIO = "custom"

LAYER_OPTIONS = [
    {"label": "Hail Mary – trasa mise", "value": "hail_mary"},
    {"label": "Blip-A: 40 Eridani → Tau Ceti", "value": "blip_a"},
    {"label": "Beetles: Tau Ceti → Země", "value": "beetles"},
]

ACCEL_MARKS = {round(g * G_STANDARD, 2): f"{str(g).replace('.', ',')} g" for g in (0.5, 1, 1.5, 2, 3)}


def star_options(catalog: pd.DataFrame) -> list[dict]:
    """Možnosti rozbalovacího seznamu hvězd (název a vzdálenost od Slunce)."""
    return [{"label": f"{row.name_} ({row.distance_ly:.1f} ly)".replace(".", ","), "value": int(row.hyg_id)}
            for row in catalog.rename(columns={"name": "name_"}).itertuples()]


def _field(label: str, control, hint: str | None = None, width: str = "auto") -> html.Div:
    """Popisek + ovladač + nepovinná nápověda v jednotném stylu."""
    children = [html.Label(label, className="field-label"), control]
    if hint:
        children.append(html.Div(hint, className="field-hint"))
    return html.Div(children, className="field", style={"flex": width})


def _kpi(kpi_id: str, label: str) -> html.Div:
    """Dlaždice ukazatele; hodnotu doplňuje callback hodin mise."""
    return html.Div([html.Div(label, className="kpi-label"),
                     html.Div("–", id=kpi_id, className="kpi-value"),
                     html.Div("", id=f"{kpi_id}-sub", className="kpi-sub")], className="kpi")


def _mission_panel(catalog: pd.DataFrame) -> html.Div:
    """Panel s ovladači mise (platí pro všechny záložky)."""
    scenario = SCENARIOS[DEFAULT_SCENARIO]
    options = star_options(catalog)
    return html.Div([
        html.Div([
            _field("Scénář", dcc.Dropdown(
                id="scenario", clearable=False, value=DEFAULT_SCENARIO,
                options=[{"label": s.label, "value": k} for k, s in SCENARIOS.items()]
                + [{"label": "Vlastní nastavení", "value": CUSTOM_SCENARIO}],
            ), width="2 1 300px"),
            _field("Start", dcc.Dropdown(id="origin", options=options, value=scenario.origin_id, clearable=False),
                   width="1 1 200px"),
            _field("Cíl", dcc.Dropdown(id="destination", options=options, value=scenario.destination_id,
                                       clearable=False), width="1 1 200px"),
            html.Button("↺ Obnovit scénář", id="reset", className="btn btn-ghost",
                        title="Vrátí všechny ovladače na hodnoty zvoleného scénáře"),
        ], className="row"),
        html.Div(id="scenario-description", className="scenario-description"),
        html.Div([
            _field("Vlastní zrychlení lodi [m/s²]", dcc.Slider(
                id="accel", min=1, max=30, step=0.1, value=scenario.accel_ms2, marks=ACCEL_MARKS,
                tooltip={"placement": "bottom", "always_visible": False}, updatemode="mouseup",
            ), hint="1 g = 9,81 m/s² – posádka cítí stálou tíhu", width="3 1 320px"),
            _field("Suchá hmotnost [t]", dcc.Input(
                id="dry-mass", type="number", min=1, max=10_000, step=1,
                value=scenario.dry_mass_kg / 1000, debounce=True, className="input",
            ), width="1 1 130px"),
            _field("Palivo na startu [t]", dcc.Input(
                id="fuel", type="number", min=0, max=1_000_000, step=1,
                value=(scenario.fuel_kg or 0) / 1000, debounce=True, className="input",
            ), width="1 1 130px"),
            _field("Fyzika paliva", dcc.Checklist(
                id="fuel-limit", options=[{"label": " Omezit let dostupným palivem", "value": "on"}],
                value=[], className="checklist",
            ), hint="Vypnuto = trasa podle knihy, palivo se dopočítá", width="1 1 220px"),
        ], className="row"),
        html.Details([html.Summary("Etapy mise"), html.Div(id="legs-table")], open=True,
                     className="legs"),
    ], className="card panel", id="mission-panel")


def _clock_bar() -> html.Div:
    """Hodiny mise: přehrávání a posuvník pozemského času."""
    return html.Div([
        html.Button("▶ Přehrát", id="play", className="btn btn-primary", n_clicks=0,
                    title="Spustí nebo zastaví animaci letu"),
        html.Div(dcc.Slider(id="clock", min=0, max=13.2, step=0.01, value=0, marks=None,
                            updatemode="drag", allow_direct_input=False,
                            tooltip={"placement": "top", "always_visible": False}),
                 className="clock-slider"),
        html.Div(id="clock-readout", className="clock-readout"),
        # 50 ms = 20 snímků/s; posun řeší JavaScript v prohlížeči (assets/clientside.js).
        dcc.Interval(id="tick", interval=50, disabled=True),
    ], className="card clock-bar", id="clock-bar")


def _map_tab() -> dcc.Tab:
    """Záložka s 3D mapou hvězd a postranním panelem."""
    gravity = html.Div([
        html.H3("Gravitační kompas"),
        html.P("Směr a síla gravitace hvězd působící na loď v aktuální poloze. Koule se otáčí "
               "spolu s hvězdnou mapou; bílá šipka je výsledná síla.", className="field-hint"),
        dcc.Graph(id="gravity-sphere", figure=figures.gravity_sphere_figure(),
                  config={"displayModeBar": False}),
        dcc.Markdown(id="gravity-list", className="gravity-list"),
        html.Div("Šipky: hvězdy s tahem ≥ 1 % nejsilnější (nejvýš 8), délka logaritmicky. "
                 "Newtonova gravitace, hmotnosti odhadnuté z jasnosti; nejmenší vzdálenost 1 au.",
                 className="field-hint"),
    ], className="side-panel gravity-panel")
    side = html.Div([
        html.H3("Vrstvy mapy"),
        dcc.Checklist(id="layers", options=LAYER_OPTIONS, value=["hail_mary", "blip_a"],
                      className="checklist stacked"),
        html.H3("Barva hvězd"),
        dcc.RadioItems(id="color-mode", value="spectral", className="radio stacked", options=[
            {"label": " Spektrální třída (teplota)", "value": "spectral"},
            {"label": " Čas nákazy astrofágem", "value": "infection"},
        ]),
        html.H3("Vybraná hvězda"),
        html.Div("Klikněte na hvězdu v mapě.", id="star-info", className="star-info"),
        html.Button("Nastavit jako cíl mise", id="set-destination", className="btn btn-ghost",
                    disabled=True),
        html.H3("Vlastní katalog hvězd"),
        dcc.Upload(id="upload", className="upload", accept=".csv", children=html.Div(
            ["Přetáhněte CSV sem nebo ", html.Span("vyberte soubor", className="link")])),
        html.Div("Povinné sloupce: name, x_ly, y_ly, z_ly", className="field-hint"),
        html.Div(id="upload-status"),
    ], className="side-panel")
    return dcc.Tab(label="Hvězdná mapa", value="map", className="tab", selected_className="tab--selected",
                   children=html.Div([
                       # delay_show: indikátor načítání se ukáže jen u delších výpočtů,
                       # rychlé překreslení tak nebliká.
                       html.Div(dcc.Loading(dcc.Graph(id="star-map", config={"displaylogo": False}),
                                            type="circle", color="#3987e5", delay_show=500),
                                className="card map-card"),
                       gravity,
                       side,
                   ], className="map-layout"))


def _cockpit() -> html.Div:
    """Kokpit: okno s oblohou (graf ``sky`` + rám kreslený JavaScriptem) a palubní deska.

    Rám okna (``cockpit-frame``) a přístroje (``cockpit-gauges``) vykresluje
    ``assets/clientside.js`` – rám musí sedět přesně na kruh polárního grafu,
    jehož poloha a poloměr závisí na šířce okna prohlížeče.
    """
    return html.Div([
        html.Div([
            dcc.Graph(id="sky", figure=figures.sky_figure(), config={"displayModeBar": False}),
            html.Div(id="cockpit-frame", className="cockpit-frame", **{"aria-hidden": "true"}),
        ], className="cockpit-window"),
        html.Div([
            html.Div(id="cockpit-gauges", className="cockpit-gauges"),
            html.Div([
                html.Button([html.Span(className="ck-toggle"), " Polohy bez relativity"],
                            id="sky-rest", n_clicks=0, className="ck-switch",
                            title="Ukáže, kde by hvězdy byly vidět z lodi v klidu"),
                html.Div(id="cockpit-throttle", className="ck-throttle", title="Tah motorů"),
                html.Div([html.Span(className="ck-led ck-led--on"), html.Span(className="ck-led"),
                          html.Span(className="ck-led ck-led--blink"), html.Span(className="ck-led ck-led--on")],
                         className="ck-leds", **{"aria-hidden": "true"}),
            ], className="cockpit-switches"),
        ], className="cockpit-console"),
    ], className="cockpit")


def _sky_tab() -> dcc.Tab:
    """Záložka „Pohled z lodi“: obloha zkreslená relativistickou aberací a Dopplerovým jevem."""
    side = html.Div([
        html.H3("Rozsah pohledu"),
        dcc.RadioItems(id="sky-range", value=180, className="radio stacked", options=[
            {"label": " Celá obloha (180°)", "value": 180},
            {"label": " Předních 45°", "value": 45},
            {"label": " Předních 10°", "value": 10},
        ]),
        html.H3("Co posádka vidí"),
        dcc.Markdown(id="sky-facts", className="gravity-list"),
        html.H3("Jak to funguje"),
        dcc.Markdown("""
Světlo hvězd přilétá k lodi, která se pohybuje téměř rychlostí světla. Z pohledu posádky
proto přichází **více zepředu** (relativistická aberace):
cos θ′ = (cos θ + β) / (1 + β cos θ).

Hvězdy vpředu mají vyšší frekvenci – jsou **modřejší a jasnější**, hvězdy vzadu
**červenější a slabší** (Dopplerův jev, faktor D = 1 / (γ (1 − β cos θ))).
Barva bodu odpovídá posunuté teplotě T′ = D · T, velikost posunuté jasnosti.

Zkuste spustit přehrávání: při zrychlování se obloha stahuje dopředu, po obratu se
zase rozevírá. Polohy bez relativity zapnete přepínačem na palubní desce.
""", className="field-hint"),
    ], className="side-panel")
    return dcc.Tab(label="Pohled z lodi", value="sky", className="tab", selected_className="tab--selected",
                   children=html.Div([
                       html.Div([
                           html.Div([_cockpit(),
                                     html.P("Střed okna (zaměřovač) = přímo vpřed, okraj = přímo za lodí. "
                                            "Hvězdy jsou kreslené z polohy lodi v aktuálním čase mise.",
                                            className="note")], className="card"),
                           side,
                       ], className="sky-layout"),
                       _graph_card("aberration", "Úhlopříčka = loď v klidu. Čím rychleji loď letí, tím víc "
                                   "se křivka ohýbá: hvězda skutečně 90° stranou je vidět skoro vpředu.",
                                   figure=figures.aberration_figure()),
                   ]))


def _graph_card(graph_id: str, note: str | None = None, figure=None) -> html.Div:
    """Karta s grafem a nepovinnou poznámkou pod ním.

    Statické grafy (které nezávisí na ovladačích) dostanou ``figure`` přímo,
    takže pro ně není potřeba callback.
    """
    graph = dcc.Graph(id=graph_id, config={"displaylogo": False})
    if figure is not None:
        graph.figure = figure
    children = [graph]
    if note:
        children.append(html.P(note, className="note"))
    return html.Div(children, className="card")


def _relativity_tab() -> dcc.Tab:
    """Záložka s grafy dilatace času."""
    return dcc.Tab(label="Dilatace času", value="relativity", className="tab",
                   selected_className="tab--selected", children=html.Div([
                       html.Div([
                           _graph_card("clocks", "Čím blíže je loď rychlosti světla, tím pomaleji jí "
                                       "běží čas vůči Zemi. Plocha mezi čarami je čas, o který "
                                       "posádka zestárne méně."),
                           _graph_card("velocity", "Loď nikdy nedosáhne rychlosti světla, ale γ roste "
                                       "rychle: při γ = 10 uběhne na lodi 1 den za 10 dní na Zemi."),
                       ], className="grid-2"),
                       _graph_card("heatmap", "Každá vrstevnice spojuje mise se stejným časem posádky. "
                                   "Kliknutím do grafu nastavíte zrychlení."),
                   ]))


def _propulsion_tab() -> dcc.Tab:
    """Záložka s palivovou bilancí."""
    return dcc.Tab(label="Pohon a palivo", value="propulsion", className="tab",
                   selected_className="tab--selected", children=html.Div([
                       html.Div(id="propulsion-facts", className="facts"),
                       html.Div([
                           _graph_card("mass", "Fotonová raketa: hmotnost klesá exponenciálně se "
                                       "změnou rapidity, m₀/m = e^Δη. Ideální případ – skutečný "
                                       "motor by potřeboval ještě víc."),
                           _graph_card("fuel-gap", "Doba letu v knize odpovídá relativitě, ale "
                                       "množství paliva ne: chybí řádově desítky tisíc tun.",
                                       figure=figures.fuel_gap_figure(fuel_gap_table(fuel_gap_cases()))),
                       ], className="grid-2"),
                   ]))


def _astrophage_tab(catalog: pd.DataFrame) -> dcc.Tab:
    """Záložka s modely astrofága."""
    spread_controls = html.Div([
        _field("Model šíření", dcc.RadioItems(id="spread-model", value="nearest", className="radio stacked", options=[
            {"label": " Vždy k nejbližší hvězdě (strom nákazy)", "value": "nearest"},
            {"label": " Náhodné skoky (Monte Carlo, 200 běhů)", "value": "random"},
        ]), width="2 1 260px"),
        _field("Výchozí hvězda nákazy (známý počátek)", dcc.Dropdown(id="spread-origin", options=star_options(catalog),
                                                      value=TAU_CETI_ID, clearable=False),
               width="2 1 220px"),
        _field("Rychlost šíření [c]", dcc.Slider(id="spread-speed", allow_direct_input=False, min=0.01, max=0.5, step=0.01,
                                                  value=0.05, marks={0.01: "0,01", 0.25: "0,25", 0.5: "0,5"},
                                                  updatemode="mouseup"), width="2 1 200px"),
        _field("Dosah skoku [ly]", dcc.Slider(id="spread-reach", allow_direct_input=False, min=1, max=10, step=0.5, value=5,
                                              marks={1: "1", 5: "5", 10: "10"}, updatemode="mouseup"),
               width="2 1 200px"),
        _field("Časový horizont [rok]", dcc.Slider(id="spread-horizon", allow_direct_input=False, min=200, max=3000, step=100,
                                                   value=1500, marks={200: "200", 1500: "1 500", 3000: "3 000"},
                                                   updatemode="mouseup"), width="2 1 200px"),
        _field("Seed", dcc.Input(id="spread-seed", type="number", value=42, min=0, step=1,
                                    debounce=True, className="input"), width="0 0 90px"),
    ], className="row card panel")
    solar_controls = html.Div([
        _field("Vypuštění tauméby [rok]", dcc.Slider(id="release-year", allow_direct_input=False, min=0, max=60, step=1, value=30,
                                                     marks={0: "0", 15: "15", 30: "30", 45: "45", 60: "60"},
                                                     updatemode="mouseup"), width="2 1 260px"),
        _field("Rychlost růstu astrofága [1/rok]", dcc.Slider(id="growth-rate", allow_direct_input=False, min=0.1, max=1.0, step=0.05,
                                                              value=0.35, marks={0.1: "0,1", 0.5: "0,5", 1.0: "1"},
                                                              updatemode="mouseup"), width="2 1 260px"),
        _field("Zesílení klimatickými zpětnými vazbami", dcc.Slider(
            id="feedback", allow_direct_input=False, min=1, max=3, step=0.1, value=1, marks={1: "1×", 2: "2×", 3: "3×"},
            updatemode="mouseup"), width="2 1 260px"),
    ], className="row card panel")
    return dcc.Tab(label="Astrofág", value="astrophage", className="tab",
                   selected_className="tab--selected", children=html.Div([
                       html.H2("Šíření mezi hvězdami"),
                       html.P("Dva modely: „vždy k nejbližší hvězdě“ – každá nakažená hvězda (každá "
                              "Petrovova linie) posílá astrofága k nejbližší dosud nenakažené hvězdě; "
                              "„náhodné skoky“ – astrofág přeskakuje s pravděpodobností klesající se "
                              "vzdáleností. Rychlost a doba uchycení jsou předpoklady modelu, kniha je neuvádí.",
                              className="note"),
                       spread_controls,
                       html.Div(id="spread-status"),
                       dcc.Loading(html.Div([
                           html.Div([dcc.Graph(id="spread-map", config={"displaylogo": False}),
                                     html.P("Barva = čas nákazy (výraznější = dříve). U modelu „vždy k nejbližší "
                                            "hvězdě“ ukazují šipky, která hvězda nakazila kterou. Kroužek = počátek.",
                                            className="note")], className="card"),
                           html.Div([_graph_card("spread-curve"), _graph_card("infection-order")],
                                    className="grid-2"),
                       ]), type="circle", color="#d55181", delay_show=500),
                       html.H2("Stmívání Slunce a záchrana taumébou"),
                       solar_controls,
                       html.Div([_graph_card("solar"), _graph_card("phase")], className="grid-2"),
                       _graph_card("spectrum", "Astrofág vyzařuje téměř všechnu energii na jediné "
                                   "vlnové délce v infračervené oblasti, kde Slunce svítí slabě – "
                                   "proto astronomové Petrovovu linii snadno odlišili.",
                                   figure=figures.spectrum_figure()),
                   ]))


def _table_column(column_id: str, name: str) -> dict:
    """Definice sloupce DataTable; číselné sloupce se řadí číselně a zaokrouhlují."""
    czech = {"decimal": ",", "group": "\u00a0"}
    if column_id == "distance_ly":
        return {"name": name, "id": column_id, "type": "numeric",
                "format": {"locale": czech, "specifier": ".2f"}}
    if column_id == "luminosity_sun":
        # Svítivost má rozsah 1e-6 až 1e1, proto platné číslice místo pevných desetinných míst.
        return {"name": name, "id": column_id, "type": "numeric",
                "format": {"locale": czech, "specifier": ".3~r"}}
    return {"name": name, "id": column_id, "type": "text"}


def _data_tab(catalog: pd.DataFrame, catalog_warnings: list[str]) -> dcc.Tab:
    """Záložka s tabulkou dat (přístupná alternativa ke grafům) a zdroji."""
    columns = [("name", "Hvězda"), ("distance_ly", "Vzdálenost [ly]"), ("spectral_type", "Spektrální typ"),
               ("spectral_class", "Třída"), ("luminosity_sun", "Svítivost [L☉]"),
               ("constellation", "Souhvězdí")]
    return dcc.Tab(label="Data a zdroje", value="data", className="tab",
                   selected_className="tab--selected", children=html.Div([
                       html.Div([
                           html.H2("Katalog hvězd"),
                           html.Div([html.Div(f"ℹ {w}", className="alert alert-info") for w in catalog_warnings],
                                    id="catalog-alerts"),
                           html.P("Tabulka obsahuje stejná data jako hvězdná mapa. Sloupce lze řadit "
                                  "a filtrovat (např. do filtru Třída napište G).", className="note"),
                           dash_table.DataTable(
                               id="star-table", data=to_store(catalog),
                               columns=[_table_column(c, n) for c, n in columns],
                               sort_action="native", filter_action="native", page_size=15,
                               filter_options={"placeholder_text": "Filtrovat…"},
                               style_as_list_view=True, style_table={"overflowX": "auto"},
                               # Barvy z CSS proměnných, takže tabulka sleduje světlý/tmavý režim.
                               style_header={"backgroundColor": "var(--page)", "color": "var(--ink)",
                                             "fontWeight": "600", "border": "none"},
                               style_cell={"backgroundColor": "var(--surface)", "color": "var(--ink-2)",
                                           "border": "none", "borderBottom": "1px solid var(--grid)",
                                           "fontFamily": "system-ui, sans-serif", "padding": "8px",
                                           "textAlign": "left"},
                               style_filter={"backgroundColor": "var(--surface)", "color": "var(--ink)"},
                           ),
                       ], className="card"),
                       html.Div(dcc.Markdown(SOURCES_MD, link_target="_blank"), className="card prose"),
                   ]))


SOURCES_MD = """
## Zdroje

Úplný strojově čitelný přehled údajů o misi se statusem každé hodnoty je v souboru
`simulation_figures.md`. Číslování stran se liší podle vydání, proto kniha cituje kapitoly;
časy ve filmu se mezi verzemi liší o několik sekund.

### Kniha a film

* Weir, Andy: *Project Hail Mary*. New York: Ballantine Books, 2021.
* *Project Hail Mary* (film). Režie Phil Lord a Christopher Miller, Amazon MGM Studios, 2026.

| Údaj | Hodnota | Zdroj | Status |
|---|---|---|---|
| Vzdálenost Tau Ceti | 11,9 ly | kniha kap. 25; film 00:25:27–00:26:23 | kánon |
| Návrhová hmotnost lodi a potřebné palivo | 100 000 kg lodi → 2 000 000 kg astrofága | kniha kap. 5 (výpočet Xi) | kánon |
| Suchá hmotnost lodi | přibližně 100 000 kg | kniha kap. 22 | kánon |
| Zrychlení při cestě tam | konstantních 1,5 g | kniha kap. 25 | kánon |
| Čas posádky při cestě tam | 3 roky 9 měsíců | kniha kap. 25 | kánon |
| Čas na Zemi při cestě tam | „něco kolem třinácti let“ | kniha kap. 25 | kánon |
| Palivové nádrže | 9 nádrží, 3 nepoužitelné po poškození | kniha kap. 25 | kánon |
| Plánovaný návrat | 1 330 000 kg, 0,9 g, 5,5 roku | kniha kap. 25 | kánon |
| Pozdější doplnění paliva | 2 200 000 kg (o 200 000 kg víc než při startu) | kniha kap. 25 | kánon |
| Palivo pro misi (film) | 2 000 000 kg | film 00:25:27–00:26:23 | kánon |
| Zbývající palivo na obrazovce | 11 581 kg | film 00:06:26–00:06:35 (i lokalizované titulky) | přepis obrazovky |
| Spotřeba paliva na obrazovce | 6,04 g/s | film 00:06:26–00:06:35; komunitní přepis „Grace's whiteboard calculation“, Reddit r/ProjectHailMary, 7. 7. 2026 | nutno ověřit na snímku |
| Odhozené nádrže | levé nádrže 12 a 11 | film 01:51:48 a 01:52:14 (titulky 2160p) | kánon |
| Návrat (film) | 4 roky, 2 měsíce a 11 dní | film 02:17:40 | kánon |
| Petrovova linie | 25,984 μm | kniha | kánon |
| Pobyt u Tau Ceti | 6 měsíců | vlastní předpoklad | odhad |
| Let k Eridu | 0,9 g, 1 330 t paliva | vlastní předpoklad podle plánovaného návratu | odhad |
| Prázdná hmotnost lodi (film) | ≈ 109 t | odvozeno: 6,04 g/s · c / 15 m/s² − 11 581 kg | odvozeno |

### Katalog hvězd

* Nash, David: *HYG Database*, verze 4.1. Licence CC BY-SA 4.0.
  [github.com/astronexus/HYG-Database](https://github.com/astronexus/HYG-Database)
  (spojuje katalogy Hipparcos, Yale Bright Star a Gliese).
* Zpracování: výběr hvězd do 20 ly, převod z parseků na světelné roky, české názvy, vyřazení dvou
  záznamů, které si odporují (viz níže). Skript `scripts/build_star_catalog.py`.

### Fyzikální konstanty

| Konstanta | Hodnota | Zdroj |
|---|---|---|
| Rychlost světla c | 299 792 458 m/s | SI (přesná hodnota, definice metru) |
| Normální tíhové zrychlení g | 9,806 65 m/s² | 3. CGPM 1901 (přesná hodnota) |
| Světelný rok | 9 460 730 472 580 800 m | IAU (juliánský rok × c) |
| Juliánský rok | 365,25 dne = 31 557 600 s | IAU |
| Parsek | 3,261 563 777 ly | IAU 2015, rezoluce B2 |
| Astronomická jednotka | 149 597 870 700 m | IAU 2012, rezoluce B2 |
| Gravitační parametr Slunce GM☉ | 1,327 124 400 18 × 10²⁰ m³/s² | IAU 2009, systém astronomických konstant |
| Efektivní teplota Slunce | 5 772 K | IAU 2015, rezoluce B3 |
| Planckova a Boltzmannova konstanta | 6,626 070 15 × 10⁻³⁴ J·s; 1,380 649 × 10⁻²³ J/K | SI 2019 (přesné hodnoty) |

### Fyzikální modely a metody

* **Relativistický let se stálým vlastním zrychlením a fotonová raketa:**
  Gibbs, Philip; Baez, John: *The Relativistic Rocket*. Usenet Physics FAQ.
  [math.ucr.edu/home/baez/physics/Relativity/SR/Rocket/rocket.html](https://math.ucr.edu/home/baez/physics/Relativity/SR/Rocket/rocket.html);
  Rindler, Wolfgang: *Relativity: Special, General, and Cosmological*. 2. vyd. Oxford University Press, 2006.
* **Hmotnosti červených trpaslíků (gravitační kompas):** Delfosse, X. a kol. (2000): Accurate masses of
  very low mass stars IV. *Astronomy & Astrophysics* 364, 217–224.
* **Vztah hmotnost–svítivost jasnějších hvězd:** Duric, Nebojsa: *Advanced Astrophysics*.
  Cambridge University Press, 2004.
* **Typická hmotnost bílého trpaslíka (0,6 M☉):** Kepler, S. O. a kol. (2007): White dwarf mass
  distribution in the SDSS. *Monthly Notices of the Royal Astronomical Society* 375, 1315–1324.
* **Model dravec–kořist (astrofág a tauméba):** Murray, J. D.: *Mathematical Biology I: An Introduction*.
  3. vyd. Springer, 2002 (Lotkův–Volterrův model s logistickým růstem kořisti).
* **Nejkratší cesty v síti hvězd:** Floyd, Robert W. (1962): Algorithm 97: Shortest Path.
  *Communications of the ACM* 5(6), 345.
* **Numerická integrace:** metoda Runge–Kutta 4. řádu; Press, W. H. a kol.: *Numerical Recipes*.
  3. vyd. Cambridge University Press, 2007.
* **Spektrum Slunce a teplota Země:** Planckův zákon a Stefanův–Boltzmannův zákon (standardní vztahy).
* **Gravitační kompas:** Newtonův gravitační zákon a = G·M/r² v klidové soustavě hvězd; relativistické
  jevy se zanedbávají.

### Software

| Knihovna | Verze | Použití |
|---|---|---|
| [Python](https://www.python.org/) | 3.10+ (vyvíjeno na 3.13) | programovací jazyk |
| [Dash](https://dash.plotly.com/) | 4.4.1 | webová aplikace, interaktivita (callbacky) |
| [Plotly](https://plotly.com/python/) | 7.1.0 | grafy včetně 3D scén |
| [NumPy](https://numpy.org/) | 2.5.3 | vektorizované výpočty |
| [pandas](https://pandas.pydata.org/) | 3.0.6 | tabulková data |

### Inspirace

* The Overview Effekt: *Time Dilation Visualized* (video). YouTube.
  [youtube.com/watch?v=8FT-oz9aZU4](https://www.youtube.com/watch?v=8FT-oz9aZU4)

## Fyzikální model

* **Relativita:** stálé vlastní zrychlení, obrat v polovině cesty; výpočet přes rapiditu η
  (v = c·tanh η, γ = cosh η), který je stabilní i těsně pod rychlostí světla.
* **Pohon:** ideální fotonová raketa (100 % hmoty → světlo), m₀/m₁ = e^Δη. Jde o nejlepší možný případ,
  takže chybějící palivo je dolní odhad.
* **Mise z více etap:** lety a pobyty se řetězí do jedné časové osy; mezi etapami se doplňuje palivo.
* **Astrofág:** šíření, růst a dravec–kořist s taumébou jsou **modelové předpoklady** – kniha
  neuvádí jejich čísla. Parametry lze měnit posuvníky.
* **Gravitační kompas:** hmotnosti hvězd jsou odhadnuté z jasnosti (přesnost zhruba ±20 %),
  nejmenší vzdálenost od hvězdy je 1 au.

## Známé problémy dat

* **Vyřazené záznamy:** katalog uvádí dvě hvězdy, jejichž údaje si odporují (obří třída svítivosti,
  ale jasnost trpaslíka). HIP 58910 (F0Ib-II, „18 ly“) je ve skutečnosti vzdálený veleobr se špatnou
  paralaxou; Guniibuu (36 Oph A, „K2 III“) je trpaslík se špatnou klasifikací. Obě jsou z katalogu
  vyřazené automatickou kontrolou (funkce `quality_issue`), která platí i pro nahrané soubory.
* 6 hvězd nemá spektrální typ – zobrazují se šedě jako „neznámá třída“.
* Hmotnosti hvězd v katalogu nejsou, aplikace je odhaduje (viz Fyzikální model).
"""


# Kroky průvodce pro nového uživatele. ``target`` je CSS selektor zvýrazněné části
# (u grafu se zvýrazní celá karta), ``tab`` je záložka, která se má otevřít.
TOUR_STEPS = [
    {"title": "Vítejte na palubě Hail Mary",
     "text": "Dashboard simuluje fyziku mise z knihy Project Hail Mary: relativistický let, palivo "
             "z astrofága a šíření nákazy mezi hvězdami. Prohlídka zabere minutu.",
     "target": "#app-header", "tab": None},
    {"title": "Panel mise",
     "text": "Zvolte scénář z knihy nebo filmu, případně vlastní start, cíl, zrychlení a palivo. "
             "Všechny grafy se přepočítají. Tabulka etap ukazuje, které údaje jsou z knihy a které odhadnuté.",
     "target": "#mission-panel", "tab": None},
    {"title": "Hodiny mise",
     "text": "Tlačítkem Přehrát spustíte let, posuvníkem se přesunete do libovolného okamžiku. "
             "Hodiny řídí mapu, ukazatele i grafy ve všech záložkách.",
     "target": "#clock-bar", "tab": None},
    {"title": "Ukazatele",
     "text": "Čas na Zemi a na lodi, rychlost, Lorentzův faktor, uražená vzdálenost a hmotnost lodi "
             "v aktuálním okamžiku mise.",
     "target": "#kpi-row", "tab": None},
    {"title": "Hvězdná mapa",
     "text": "Skutečné hvězdy do 20 světelných let. Mapou otáčíte myší, kliknutím na hvězdu zobrazíte "
             "její údaje. Gravitační kompas vedle mapy se otáčí spolu s ní.",
     "target": ".map-card", "tab": "map"},
    {"title": "Pohled z lodi",
     "text": "Obloha očima posádky. Při rychlosti blízké světlu se hvězdy stáhnou dopředu a zmodrají. "
             "Zkuste spustit přehrávání.",
     "target": "#sky", "tab": "sky"},
    {"title": "Dilatace času",
     "text": "Kolik času uběhne na lodi a kolik na Zemi. Kliknutím do mapy vrstevnic změníte zrychlení.",
     "target": "#clocks", "tab": "relativity"},
    {"title": "Pohon a palivo",
     "text": "Doba letu v knize sedí s relativitou, ale paliva by bylo potřeba desítkykrát víc.",
     "target": "#fuel-gap", "tab": "propulsion"},
    {"title": "Astrofág",
     "text": "Šíření nákazy mezi hvězdami, stmívání Slunce a záchrana taumébou. Parametry modelu "
             "měníte posuvníky.",
     "target": "#spread-map", "tab": "astrophage"},
    {"title": "Data a zdroje",
     "text": "Tabulka všech hvězd (řazení, filtrování) a úplný seznam zdrojů: kapitoly knihy, časy ve filmu, "
             "katalog a fyzikální vztahy.",
     "target": "#star-table", "tab": "data"},
    {"title": "Hotovo",
     "text": "Vpravo nahoře přepnete světlý a tmavý vzhled a prohlídku kdykoli spustíte znovu. "
             "Šťastnou cestu!",
     "target": "#header-actions", "tab": "map"},
]


def _tour_card() -> html.Div:
    """Karta průvodce (Zpět / Další / Přeskočit); obsah plní clientside callback."""
    return html.Div([
        html.Div(id="tour-progress", className="tour-progress"),
        html.Div(id="tour-title", className="tour-title"),
        html.P(id="tour-text", className="tour-text"),
        html.Div([
            html.Button("Přeskočit", id="tour-skip", className="btn btn-ghost", n_clicks=0),
            html.Div([
                html.Button("‹ Zpět", id="tour-back", className="btn btn-ghost", n_clicks=0),
                html.Button("Další ›", id="tour-next", className="btn btn-primary", n_clicks=0),
            ], className="tour-nav"),
        ], className="tour-buttons"),
    ], id="tour", className="tour", role="dialog", **{"aria-live": "polite", "aria-label": "Prohlídka"})


def build_layout(catalog: pd.DataFrame, catalog_warnings: list[str]) -> html.Div:
    """Sestaví celé rozvržení aplikace.

    Args:
        catalog: Výchozí katalog hvězd.
        catalog_warnings: Varování z načtení katalogu (zobrazí se v záložce Data a zdroje).

    Returns:
        Kořenový ``html.Div`` aplikace.
    """
    return html.Div([
        # Location umožní odkaz přímo na záložku, např. http://127.0.0.1:8050/?tab=astrophage
        dcc.Location(id="url", refresh=False),
        dcc.Store(id="catalog-store", data=to_store(catalog)),
        dcc.Store(id="trajectory-store"),
        dcc.Store(id="spread-store"),
        dcc.Store(id="selected-star"),
        # Volba režimu a prohlídky se pamatuje v prohlížeči (localStorage).
        dcc.Store(id="theme-store", storage_type="local", data="dark"),
        dcc.Store(id="tour-seen", storage_type="local", data=False),
        dcc.Store(id="tour-step", data=None),
        dcc.Store(id="tour-steps", data=TOUR_STEPS),
        html.Header([
            html.Div(className="mission-patch", role="img", **{"aria-label": "Emblém mise Hail Mary"}),
            html.Div([
                html.Div("Palubní počítač · záznam mise k Tau Ceti", className="header-kicker"),
                html.H1("Project Hail Mary: fyzika mise"),
                html.P("Relativistická cesta k Tau Ceti, palivo z astrofága a šíření nákazy mezi hvězdami. "
                       "Interaktivní simulace podle knihy Andyho Weira a filmu z roku 2026."),
            ], className="header-text"),
            html.Div([
                html.Button("? Prohlídka", id="tour-start", className="btn btn-ghost", n_clicks=0,
                            title="Krátká prohlídka všech částí dashboardu"),
                html.Button("☀ Světlý režim", id="theme-toggle", className="btn btn-ghost", n_clicks=0,
                            title="Přepne světlý a tmavý vzhled (světlý je čitelnější na projektoru)"),
            ], className="header-actions", id="header-actions"),
        ], className="header", id="app-header"),
        _mission_panel(catalog),
        html.Div([
            _clock_bar(),
            html.Div([_kpi("kpi-earth", "Čas na Zemi"), _kpi("kpi-ship", "Čas posádky"),
                      _kpi("kpi-speed", "Rychlost"), _kpi("kpi-gamma", "Lorentzův faktor γ"),
                      _kpi("kpi-distance", "Uraženo"), _kpi("kpi-mass", "Hmotnost lodi")],
                     className="kpi-row", id="kpi-row"),
        ], className="sticky-bar", id="sticky-bar"),
        html.Div(id="trip-alerts"),
        # Rockyho radost při příletu na Erid (zobrazí ji clientside callback hodin mise).
        html.Div([html.Div("♫ Amaze! Amaze! Amaze! ♫", className="amaze-title"),
                  html.Div("Hail Mary dorazila k Eridu. Rocky má radost.", className="amaze-sub")],
                 id="amaze", className="amaze", role="status", **{"aria-live": "polite"}),
        dcc.Tabs(id="tabs", value="map", className="tabs", children=[
            _map_tab(), _sky_tab(), _relativity_tab(), _propulsion_tab(), _astrophage_tab(catalog),
            _data_tab(catalog, catalog_warnings),
        ]),
        _tour_card(),
        html.Footer("Semestrální projekt MDIP · Python, Plotly, Dash · data HYG v4.1 (CC BY-SA 4.0)",
                    className="footer"),
    ], className="app")
