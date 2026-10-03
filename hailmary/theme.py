"""Barevná paleta a šablona grafů Plotly.

Dashboard má tmavý vzhled – hvězdná mapa na tmavém pozadí působí přirozeně
a jasné body hvězd jsou lépe čitelné. Paleta vychází z ověřené palety pro
datové vizualizace (tmavý režim): kategorické barvy se přiřazují v pevném
pořadí a jsou rozlišitelné i pro barvoslepé (ověřeno validátorem, ΔE ≥ 8).

Pravidla použitá v celé aplikaci:
* barva patří entitě (Hail Mary je vždy modrá), ne pořadí v grafu,
* jedna osa y na graf (žádné grafy se dvěma osami),
* veličiny (velikost) = jeden odstín od světlé po tmavou,
* text má vlastní barvy, nikdy barvu datové řady.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

# Povrchy a text (tmavý režim).
PAGE = "#0d0d0d"
SURFACE = "#1a1a19"
INK = "#ffffff"
INK_2 = "#c3c2b7"
MUTED = "#898781"
GRID = "#2c2c2a"
AXIS = "#383835"

# Kategorické barvy v pevném pořadí (tmavý režim).
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = (
    "#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767")

# Pevné přiřazení barev entitám příběhu.
ENTITY_COLORS = {
    "hail_mary": BLUE,      # loď Hail Mary a čas posádky
    "earth": ORANGE,        # Země / čas na Zemi
    "blip_a": AQUA,         # Rockyho loď Blip-A
    "beetles": YELLOW,      # sondy Beetles
    "astrophage": MAGENTA,  # astrofág (nákaza, stmívání bez zásahu)
    "taumoeba": GREEN,      # tauméba (záchrana)
    "grace_erid": VIOLET,   # Graceova cesta na Erid (konec knihy)
}

# Stavové barvy – jen pro stav (OK / varování / chyba), vždy s ikonou a textem.
STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b"}

# Sekvenční škála (modrá) pro velikost veličiny, od tmavé (blízko pozadí) po světlou.
SEQ_BLUE = ["#104281", "#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5",
            "#5598e7", "#6da7ec", "#86b6ef", "#9ec5f4", "#b7d3f6", "#cde2fb"]
# Druhá sekvenční škála (oranžová) pro čas nákazy – odlišný kontext od modré.
SEQ_ORANGE = ["#5c1f08", "#7a2a0c", "#9c3810", "#c04716", "#d95926", "#e57444",
              "#ee9068", "#f4ad8e", "#f9cbb6", "#fde3d6"]

# Fyzikální barvy hvězd podle spektrální třídy (přibližná barva černého tělesa).
# Tady barva nese skutečnou fyzikální informaci (teplotu), proto se nepoužívá
# kategorická paleta.
SPECTRAL_COLORS = {
    "O": "#9bb0ff", "B": "#aabfff", "A": "#cad7ff", "F": "#f8f7ff",
    "G": "#fff4ea", "K": "#ffd2a1", "M": "#ff9f5a", "D": "#d6e2ff", "?": "#6b6a66",
}

FONT_FAMILY = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'


def register_template() -> None:
    """Zaregistruje šablonu ``hailmary`` a nastaví ji jako výchozí pro Plotly.

    Šablona sjednocuje pozadí, písmo, mřížku, popisky při najetí myší a
    český formát čísel (desetinná čárka, mezera jako oddělovač tisíců).
    """
    axis = dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, ticks="outside",
                tickcolor=AXIS, title_font=dict(color=INK_2, size=13),
                tickfont=dict(color=MUTED, size=12), showline=True)
    pio.templates["hailmary"] = go.layout.Template(layout=go.Layout(
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(family=FONT_FAMILY, color=INK_2, size=13),
        # Nadpis nahoře, legenda těsně nad grafem – nepřekrývají se.
        title=dict(font=dict(color=INK, size=15), x=0, xref="container", xanchor="left",
                   pad=dict(l=12), y=0.98, yref="container", yanchor="top"),
        colorway=[BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED],
        separators=", ",
        xaxis=axis,
        yaxis=axis,
        legend=dict(font=dict(color=INK_2), bgcolor="rgba(0,0,0,0)",
                    orientation="h", yanchor="bottom", y=1.02, x=0),
        hoverlabel=dict(bgcolor=PAGE, bordercolor=AXIS, font=dict(color=INK, family=FONT_FAMILY)),
        margin=dict(l=60, r=20, t=80, b=50),
    ))
    pio.templates.default = "hailmary"
