"""Sestavení lokálního katalogu hvězd do 20 světelných let z databáze HYG.

Skript stáhne (nebo načte z disku) katalog HYG v4.1, vybere hvězdy v okolí
Slunce, převede souřadnice z parseků na světelné roky, doplní české názvy
a vyřadí podezřelé záznamy. Výsledek se uloží do ``data/stars_20ly.csv``,
který aplikace používá. Díky tomu aplikace nepotřebuje připojení k internetu.

Zdroj dat:
    HYG Database v4.1, David Nash (astronexus), licence CC BY-SA 4.0
    https://github.com/astronexus/HYG-Database

Použití::

    python scripts/build_star_catalog.py                 # stáhne HYG z GitHubu
    python scripts/build_star_catalog.py cesta/hyg.csv   # použije lokální soubor
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

# Kontrola kvality a převodní konstanta jsou sdílené s aplikací (platí i pro nahrané katalogy).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hailmary.constants import PARSEC_LY  # noqa: E402
from hailmary.stars import quality_issue  # noqa: E402

HYG_URL = (
    "https://raw.githubusercontent.com/astronexus/HYG-Database/main/"
    "hyg/CURRENT/hygdata_v41.csv"
)
MAX_DISTANCE_LY = 20.0
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "stars_20ly.csv"

# České názvy hvězd, které se v aplikaci a příběhu objevují (klíč = HYG id).
CZECH_NAMES = {
    0: "Slunce",
    70666: "Proxima Centauri",
    71456: "Alfa Centauri A",
    71453: "Alfa Centauri B",
    87665: "Barnardova hvězda",
    32263: "Sírius A",
    118441: "Sírius B",
    16496: "Epsilon Eridani",
    8087: "Tau Ceti",
    19799: "40 Eridani A (Erid)",
    118281: "40 Eridani B",
    118282: "40 Eridani C",
    37173: "Prokyon A",
    118493: "Prokyon B",
    36107: "Luytenova hvězda",
    24129: "Kapteynova hvězda",
    3820: "Van Maanenova hvězda",
    97338: "Altair",
    108526: "Epsilon Indi",
    103879: "61 Cygni A",
    103883: "61 Cygni B",
}

# Rozepsání zkratek Bayerova označení (HYG používá třípísmenné zkratky).
GREEK = {
    "Alp": "Alfa", "Bet": "Beta", "Gam": "Gama", "Del": "Delta", "Eps": "Epsilon",
    "Zet": "Zéta", "Eta": "Éta", "The": "Théta", "Iot": "Ióta", "Kap": "Kappa",
    "Lam": "Lambda", "Mu": "Mí", "Nu": "Ný", "Xi": "Ksí", "Omi": "Omikron",
    "Pi": "Pí", "Rho": "Ró", "Sig": "Sigma", "Tau": "Tau", "Ups": "Ypsilon",
    "Phi": "Fí", "Chi": "Chí", "Psi": "Psí", "Ome": "Omega",
}


def display_name(row: pd.Series) -> str:
    """Vrátí čitelný název hvězdy podle priority: český název, vlastní jméno,
    Bayerovo označení, Flamsteedovo číslo, Glieseho katalog, číslo HIP."""
    if row["id"] in CZECH_NAMES:
        return CZECH_NAMES[row["id"]]
    if isinstance(row["proper"], str) and row["proper"]:
        return row["proper"]
    con = row["con"] if isinstance(row["con"], str) else ""
    if isinstance(row["bayer"], str) and row["bayer"]:
        letter, _, index = row["bayer"].partition("-")
        return f"{GREEK.get(letter, letter)}{('-' + index) if index else ''} {con}".strip()
    if pd.notna(row["flam"]):
        return f"{int(row['flam'])} {con}".strip()
    if isinstance(row["gl"], str) and row["gl"].strip():
        return re.sub(r"\s+", " ", row["gl"].strip())
    if pd.notna(row["hip"]):
        return f"HIP {int(row['hip'])}"
    return f"HYG {row['id']}"


def spectral_class(spect: object) -> str:
    """Zjednoduší spektrální typ na hlavní třídu (O, B, A, F, G, K, M, D).

    Vrací ``"?"``, pokud typ chybí nebo ho nelze rozpoznat. Prefixy ``sd``
    (podtrpaslík) a ``d`` (trpaslík) se ignorují; ``D`` znamená bílého trpaslíka.
    """
    if not isinstance(spect, str) or not spect.strip():
        return "?"
    text = spect.strip()
    text = re.sub(r"^(sd|d)(?=[OBAFGKM])", "", text)
    first = text[0].upper()
    return first if first in "OBAFGKMD" else "?"


def build(source: str) -> pd.DataFrame:
    """Načte HYG ze ``source`` (URL nebo cesta) a vrátí upravený katalog."""
    raw = pd.read_csv(source, low_memory=False)
    near = raw[raw["dist"] * PARSEC_LY <= MAX_DISTANCE_LY].copy()

    out = pd.DataFrame({
        "hyg_id": near["id"].astype(int),
        "name": near.apply(display_name, axis=1),
        "gliese": near["gl"].fillna("").str.strip(),
        "spectral_type": near["spect"].fillna("").str.strip(),
        "spectral_class": near["spect"].map(spectral_class),
        "distance_ly": (near["dist"] * PARSEC_LY).round(4),
        # HYG uvádí kartézské rovníkové souřadnice v parsecích.
        "x_ly": (near["x"] * PARSEC_LY).round(4),
        "y_ly": (near["y"] * PARSEC_LY).round(4),
        "z_ly": (near["z"] * PARSEC_LY).round(4),
        "abs_mag": near["absmag"].round(3),
        "luminosity_sun": near["lum"],
        "color_index": near["ci"],
        "constellation": near["con"].fillna(""),
    })
    issues = [quality_issue(t, m) for t, m in zip(near["spect"], near["absmag"])]
    suspicious = pd.Series([bool(i) for i in issues], index=out.index)
    out.attrs["removed"] = list(out.loc[suspicious, "name"])
    out = out[~suspicious]
    return out.sort_values("distance_ly").reset_index(drop=True)


def main() -> None:
    # Windows konzole standardně používá cp1252, který neumí české znaky.
    sys.stdout.reconfigure(encoding="utf-8")
    source = sys.argv[1] if len(sys.argv) > 1 else HYG_URL
    catalog = build(source)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    catalog.to_csv(OUTPUT, index=False, encoding="utf-8")
    print(f"Uloženo {len(catalog)} hvězd do {OUTPUT}")
    print(f"Chybí spektrální typ: {(catalog['spectral_class'] == '?').sum()}")
    print(f"Vyřazené podezřelé záznamy: {', '.join(catalog.attrs.get('removed', [])) or 'žádné'}")


if __name__ == "__main__":
    main()
