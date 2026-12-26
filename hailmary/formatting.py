"""Formátování čísel a časů v češtině (desetinná čárka, správné tvary slov)."""

from __future__ import annotations

import math

NBSP = " "  # nezlomitelná mezera – oddělovač tisíců


def fmt_number(value: float, decimals: int = 1) -> str:
    """Naformátuje číslo česky: mezera mezi tisíci, desetinná čárka.

    Args:
        value: Číselná hodnota k naformátování (``None`` a ``NaN`` se zobrazí jako ``–``).
        decimals: Počet desetinných míst.

    Returns:
        Naformátovaný řetězec podle českých typografických pravidel.

    Example:
        >>> fmt_number(42921224.917, 0)
        '42\\xa0921\\xa0225'
        >>> fmt_number(0.995362, 4)
        '0,9954'
        >>> fmt_number(float("inf"))
        '∞'
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    if math.isinf(value):
        return "∞"
    text = f"{value:,.{decimals}f}"
    return text.replace(",", NBSP).replace(".", ",")


def _plural(n: int, one: str, few: str, many: str) -> str:
    """Vybere tvar slova podle čísla (1 rok, 2–4 roky, 5 a více let)."""
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def fmt_years(years: float) -> str:
    """Převede čas v letech na text „X let Y měsíců“.

    Args:
        years: Doba v juliánských letech.

    Returns:
        Česky vyskloňovaný text doby (např. ``"3 roky 9 měsíců"``), případně ``"nikdy"``.

    Example:
        >>> fmt_years(3.75)
        '3 roky 9 měsíců'
        >>> fmt_years(13.1056)
        '13 let 1 měsíc'
        >>> fmt_years(0.4)
        '5 měsíců'
    """
    if years is None or math.isnan(years):
        return "–"
    if math.isinf(years):
        return "nikdy"
    total_months = round(years * 12)
    y, m = divmod(total_months, 12)
    parts = []
    if y:
        parts.append(f"{y} {_plural(y, 'rok', 'roky', 'let')}")
    if m or not y:
        parts.append(f"{m} {_plural(m, 'měsíc', 'měsíce', 'měsíců')}")
    return " ".join(parts)


def fmt_mass(kg: float) -> str:
    """Hmotnost v tunách s vhodnou přesností.

    Args:
        kg: Hmotnost v kilogramech [kg].

    Returns:
        Hmotnost převedená na tuny (celá čísla od 100 t výše, jinak 1 desetinné místo).

    Example:
        >>> fmt_mass(2_100_000)
        '2\\xa0100 t'
        >>> fmt_mass(11_581)
        '11,6 t'
    """
    tonnes = kg / 1000.0
    return f"{fmt_number(tonnes, 0 if tonnes >= 100 else 1)} t"
