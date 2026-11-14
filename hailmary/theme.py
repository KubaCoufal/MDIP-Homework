"""Barevné palety (tmavý a světlý režim) a šablony grafů Plotly.

Dashboard má tmavý a světlý režim; uživatel je přepíná tlačítkem v záhlaví
(světlý je čitelnější na projektoru). Obě palety vychází z ověřené palety
pro datové vizualizace: kategorické barvy se přiřazují v pevném pořadí a jsou
rozlišitelné i pro barvoslepé (ověřeno validátorem, ΔE ≥ 8); světlý režim
používá tytéž odstíny v krocích pro světlé pozadí.

Jak se barvy používají: kód píše ``theme.INK``, ``theme.ENTITY_COLORS[...]``
atd. Modul tyto názvy nemá jako pevné konstanty – vrací je funkce
``__getattr__`` podle aktuálního režimu uloženého v ``ContextVar``. Režim
nastavuje dekorátor ``themed`` kolem každé funkce, která tvoří graf.
``ContextVar`` je oddělený pro každé vlákno serveru, takže dva uživatelé
s různým režimem se neovlivní.

Pravidla použitá v celé aplikaci:
* barva patří entitě (Hail Mary je vždy modrá), ne pořadí v grafu,
* jedna osa y na graf (žádné grafy se dvěma osami),
* veličiny (velikost) = jeden odstín; nízké hodnoty splývají s pozadím,
* text má vlastní barvy, nikdy barvu datové řady.
"""

from __future__ import annotations

import functools
from contextlib import contextmanager
from contextvars import ContextVar

import plotly.graph_objects as go
import plotly.io as pio

FONT_FAMILY = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
MODES = ("dark", "light")
DEFAULT_MODE = "dark"

# Stavové barvy – jen pro stav (OK / varování / chyba), vždy s ikonou a textem; v obou režimech stejné.
STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b"}

# Pohled z lodi je obraz vesmíru – obloha zůstává černá v obou režimech.
SKY_BG, SKY_GRID, SKY_GRID_2, SKY_INK = "#050507", "#24242a", "#1c1c22", "#ffffff"
# Mřížka oblohy se kreslí jako HUD promítaný na čelní sklo kokpitu (zelená, průsvitná).
SKY_HUD, SKY_HUD_DIM, SKY_HUD_TEXT = "rgba(124, 245, 176, 0.30)", "rgba(124, 245, 176, 0.14)", "rgba(124, 245, 176, 0.75)"


def _palette(page, surface, ink, ink_2, muted, grid, axis, categorical, seq_blue, seq_orange_prominent,
             spectral, shade, shade_strong, contour_line, legend_bg):
    """Sestaví slovník palety; kategorické barvy v pevném pořadí přiřadí entitám příběhu."""
    blue, orange, aqua, yellow, magenta, green, violet, red = categorical
    return {
        "PAGE": page, "SURFACE": surface, "INK": ink, "INK_2": ink_2, "MUTED": muted,
        "GRID": grid, "AXIS": axis,
        "BLUE": blue, "ORANGE": orange, "AQUA": aqua, "YELLOW": yellow, "MAGENTA": magenta,
        "GREEN": green, "VIOLET": violet, "RED": red, "COLORWAY": list(categorical),
        # Pevné přiřazení barev entitám příběhu.
        "ENTITY_COLORS": {
            "hail_mary": blue,      # loď Hail Mary a čas posádky
            "earth": orange,        # Země / čas na Zemi
            "blip_a": aqua,         # Rockyho loď Blip-A
            "beetles": yellow,      # sondy Beetles
            "astrophage": magenta,  # astrofág (nákaza, stmívání bez zásahu)
            "taumoeba": green,      # tauméba (záchrana)
            "grace_erid": violet,   # Graceova cesta na Erid
        },
        # Sekvenční škála od nízkých hodnot (splývají s pozadím) po vysoké.
        "SEQ_BLUE": seq_blue,
        # Oranžová škála od nejvýraznější barvy po nejméně výraznou (čas nákazy: dříve = výrazněji).
        "SEQ_ORANGE_PROMINENT": seq_orange_prominent,
        # Barvy hvězd podle spektrální třídy (přibližná barva černého tělesa).
        "SPECTRAL_COLORS": spectral,
        "SHADE": shade, "SHADE_STRONG": shade_strong,   # podbarvení úseků (plachtění, pobyt)
        "CONTOUR_LINE": contour_line, "LEGEND_BG": legend_bg,
        "STATUS": STATUS,
    }


PALETTES = {
    "dark": _palette(
        page="#0d0d0d", surface="#1a1a19", ink="#ffffff", ink_2="#c3c2b7", muted="#898781",
        grid="#2c2c2a", axis="#383835",
        categorical=("#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"),
        seq_blue=["#104281", "#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5",
                  "#5598e7", "#6da7ec", "#86b6ef", "#9ec5f4", "#b7d3f6", "#cde2fb"],
        seq_orange_prominent=["#fde3d6", "#f9cbb6", "#f4ad8e", "#ee9068", "#e57444",
                              "#d95926", "#c04716", "#9c3810", "#7a2a0c", "#5c1f08"],
        # Na tmavém pozadí skutečné barvy hvězd (modrobílé až oranžové).
        spectral={"O": "#9bb0ff", "B": "#aabfff", "A": "#cad7ff", "F": "#f8f7ff", "G": "#fff4ea",
                  "K": "#ffd2a1", "M": "#ff9f5a", "D": "#d6e2ff", "?": "#6b6a66"},
        shade="rgba(255,255,255,0.05)", shade_strong="rgba(255,255,255,0.09)",
        contour_line="rgba(255,255,255,0.25)", legend_bg="rgba(13,13,13,0.6)",
    ),
    "light": _palette(
        page="#f9f9f7", surface="#fcfcfb", ink="#0b0b0b", ink_2="#52514e", muted="#898781",
        grid="#e1e0d9", axis="#c3c2b7",
        categorical=("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"),
        seq_blue=["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7",
                  "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281"],
        seq_orange_prominent=["#5c1f08", "#7a2a0c", "#9c3810", "#c04716", "#d95926",
                              "#e57444", "#ee9068", "#f4ad8e", "#f9cbb6", "#fde3d6"],
        # Bílé a žluté hvězdy by na bílém pozadí zmizely: stejné pořadí odstínů
        # (modrá → bílá → žlutá → oranžová → červená), ale tmavší kroky.
        spectral={"O": "#2f4fc4", "B": "#4a6fd8", "A": "#7389c9", "F": "#9c9670", "G": "#c49a1c",
                  "K": "#d9822b", "M": "#c8461e", "D": "#6f7fb3", "?": "#a3a19a"},
        shade="rgba(0,0,0,0.04)", shade_strong="rgba(0,0,0,0.07)",
        contour_line="rgba(0,0,0,0.25)", legend_bg="rgba(252,252,251,0.75)",
    ),
}

_mode: ContextVar[str] = ContextVar("theme_mode", default=DEFAULT_MODE)


def normalize_mode(mode: str | None) -> str:
    """Vrátí platný režim (``"dark"``/``"light"``); neznámou hodnotu nahradí výchozím."""
    return mode if mode in MODES else DEFAULT_MODE


@contextmanager
def use(mode: str | None):
    """Kontext, ve kterém ``theme.INK`` apod. vrací barvy zvoleného režimu.

    Example:
        >>> with use("light"):
        ...     ink_light = current()["INK"]
        >>> ink_light, current()["INK"]
        ('#0b0b0b', '#ffffff')
    """
    token = _mode.set(normalize_mode(mode))
    try:
        yield
    finally:
        _mode.reset(token)


def current() -> dict:
    """Paleta aktuálního režimu (slovník názvů barev)."""
    return PALETTES[_mode.get()]


def template_name() -> str:
    """Název šablony Plotly pro aktuální režim (``hailmary_dark`` / ``hailmary_light``)."""
    return f"hailmary_{_mode.get()}"


def __getattr__(name: str):
    """Barvy palety jako atributy modulu (``theme.INK``) podle aktuálního režimu."""
    palette = PALETTES[_mode.get()]
    if name in palette:
        return palette[name]
    raise AttributeError(f"modul 'theme' nemá atribut {name!r}")


def themed(builder):
    """Dekorátor funkce tvořící graf: přidá parametr ``theme_mode`` a nastaví šablonu.

    Uvnitř funkce vrací ``theme.INK`` apod. barvy zvoleného režimu a výsledný
    graf dostane odpovídající šablonu Plotly.

    Example:
        >>> register_template()
        >>> @themed
        ... def demo():
        ...     return go.Figure()
        >>> demo(theme_mode="light").layout.template.layout.paper_bgcolor
        '#fcfcfb'
    """
    @functools.wraps(builder)
    def wrapper(*args, theme_mode: str | None = None, **kwargs):
        with use(theme_mode):
            fig = builder(*args, **kwargs)
            fig.update_layout(template=pio.templates[template_name()])
        return fig
    return wrapper


def register_template() -> None:
    """Zaregistruje šablony ``hailmary_dark`` a ``hailmary_light`` (výchozí je tmavá).

    Šablony sjednocují pozadí, písmo, mřížku, popisky při najetí myší a
    český formát čísel (desetinná čárka, mezera jako oddělovač tisíců).
    """
    for mode, p in PALETTES.items():
        axis = dict(gridcolor=p["GRID"], linecolor=p["AXIS"], zeroline=False, ticks="outside",
                    tickcolor=p["AXIS"], title_font=dict(color=p["INK_2"], size=13),
                    tickfont=dict(color=p["MUTED"], size=12), showline=True)
        pio.templates[f"hailmary_{mode}"] = go.layout.Template(layout=go.Layout(
            paper_bgcolor=p["SURFACE"],
            plot_bgcolor=p["SURFACE"],
            font=dict(family=FONT_FAMILY, color=p["INK_2"], size=13),
            # Nadpis nahoře, legenda těsně nad grafem – nepřekrývají se.
            title=dict(font=dict(color=p["INK"], size=15), x=0, xref="container", xanchor="left",
                       pad=dict(l=12), y=0.98, yref="container", yanchor="top"),
            colorway=p["COLORWAY"],
            separators=", ",
            xaxis=axis,
            yaxis=axis,
            legend=dict(font=dict(color=p["INK_2"]), bgcolor="rgba(0,0,0,0)",
                        orientation="h", yanchor="bottom", y=1.02, x=0),
            hoverlabel=dict(bgcolor=p["PAGE"], bordercolor=p["AXIS"],
                            font=dict(color=p["INK"], family=FONT_FAMILY)),
            margin=dict(l=60, r=20, t=80, b=50),
        ))
    pio.templates.default = f"hailmary_{DEFAULT_MODE}"
