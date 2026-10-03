"""Načtení, kontrola a výběry z katalogu hvězd.

Výchozí katalog ``data/stars_20ly.csv`` vzniká skriptem
``scripts/build_star_catalog.py`` z databáze HYG v4.1. Uživatel může
v aplikaci nahrát vlastní CSV (např. novější verzi katalogu); funkce
``parse_upload`` ho zkontroluje a vrátí srozumitelná varování místo pádu.
"""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_CATALOG = Path(__file__).resolve().parent.parent / "data" / "stars_20ly.csv"

REQUIRED_COLUMNS = ("name", "x_ly", "y_ly", "z_ly")
NUMERIC_COLUMNS = ("x_ly", "y_ly", "z_ly", "distance_ly", "abs_mag",
                   "luminosity_sun", "color_index", "mass_sun")
SUN_ABS_MAG = 4.83          # absolutní hvězdná velikost Slunce (V)
WHITE_DWARF_MASS = 0.6      # typická hmotnost bílého trpaslíka [M☉]
DEFAULT_MASS = 0.3          # hmotnost, když chybí absolutní velikost [M☉]
MAX_DISTANCE_LY = 100.0   # vzdálenější hvězdy by mapu zbytečně „rozředily“
MAX_ROWS = 5000           # ochrana výkonu (simulace šíření je O(n³))

# Názvy spektrálních tříd pro legendu a popisky.
SPECTRAL_LABELS = {
    "O": "O – modrá, nejžhavější", "B": "B – modrobílá", "A": "A – bílá",
    "F": "F – žlutobílá", "G": "G – žlutá (jako Slunce)", "K": "K – oranžová",
    "M": "M – červený trpaslík", "D": "D – bílý trpaslík", "?": "neznámá třída",
}


class CatalogError(ValueError):
    """Katalog nelze použít (chybí sloupce, je prázdný, nejde přečíst)."""


# Třída svítivosti obra/veleobra (I, II, III, Ia, Ib) – ale ne IV (podobr) ani V (trpaslík).
_GIANT_CLASS = re.compile(r"(?<![VI])(I{1,3}|Ia|Ib)(?![V])")


def estimate_mass_sun(abs_mag: float, luminosity: float, spectral_class: str) -> float:
    """Odhad hmotnosti hvězdy [M☉] z katalogových údajů (HYG hmotnosti neuvádí).

    Hmotnost je potřeba pro gravitační kompas. Použité vztahy podle typu hvězdy:

    * bílý trpaslík (třída D): pevně 0,6 M☉ – jeho svítivost o hmotnosti nic neříká,
    * červení trpaslíci (M_V ≥ 9): vztah hmotnost–absolutní velikost
      (Delfosse a kol. 2000), platný pro M_V 9–17,
    * trpaslíci K a G (4,83 ≤ M_V < 9): log M = −0,0532 · (M_V − 4,83), interpolace
      mezi Sluncem a hvězdou M0 V (0,6 M☉),
    * jasnější hvězdy: vztah hmotnost–svítivost M = L^(1/4), pro L > 16 L☉
      M = (L / 1,4)^(1/3,5).

    Přesnost je zhruba ±20 %, pro směr a pořadí gravitačních tahů to stačí.

    Args:
        abs_mag: Absolutní hvězdná velikost ve filtru V [mag].
        luminosity: Svítivost [L☉].
        spectral_class: Hlavní spektrální třída (O, B, A, F, G, K, M, D, ?).

    Returns:
        Odhad hmotnosti [M☉].

    Example:
        >>> round(estimate_mass_sun(4.83, 1.0, "G"), 2)        # Slunce
        1.0
        >>> round(estimate_mass_sun(15.447, 5.8e-5, "M"), 2)   # Proxima Centauri (skutečně 0,12)
        0.11
        >>> round(estimate_mass_sun(1.454, 22.8, "A"), 2)      # Sírius A (skutečně 2,06)
        2.22
        >>> estimate_mass_sun(11.3, 0.0025, "D")              # Sírius B
        0.6
    """
    if spectral_class == "D":
        return WHITE_DWARF_MASS
    if abs_mag is None or pd.isna(abs_mag):
        return DEFAULT_MASS
    mv = float(abs_mag)
    if mv >= 9.0:
        x = min(mv, 17.5)
        log_m = 1e-3 * (0.3 + 1.87 * x + 7.614 * x**2 - 1.698 * x**3 + 0.06096 * x**4)
        return float(max(10**log_m, 0.075))
    if mv >= SUN_ABS_MAG:
        return float(10 ** (-0.0532 * (mv - SUN_ABS_MAG)))
    lum = float(luminosity) if luminosity is not None and pd.notna(luminosity) else 10 ** (-0.4 * (mv - SUN_ABS_MAG))
    return float(lum ** 0.25 if lum <= 16 else (lum / 1.4) ** (1 / 3.5))


def quality_issue(spectral_type: object, abs_mag: object) -> str:
    """Zjistí, zda záznam hvězdy odporuje sám sobě; vrátí důvod, nebo prázdný text.

    Obr nebo veleobr (třídy svítivosti I–III) má absolutní hvězdnou velikost
    zhruba pod +3 mag. Pokud katalog uvádí obří třídu a zároveň slabou
    absolutní velikost, je jeden z údajů chybný – typicky špatná paralaxa
    (HIP 58910 je ve skutečnosti vzdálený veleobr, ne hvězda 18 ly od nás)
    nebo špatná klasifikace (Guniibuu je trpaslík K2 V, ne obr).

    Args:
        spectral_type: Spektrální typ z katalogu, např. ``"F0Ib-II"``.
        abs_mag: Absolutní hvězdná velikost [mag].

    Returns:
        Popis problému pro uživatele, nebo ``""``, pokud je záznam v pořádku.

    Example:
        >>> quality_issue("F0Ib-II", 8.86)
        'obří třída svítivosti neodpovídá jasnosti'
        >>> quality_issue("G8V", 5.68), quality_issue("F5IV-V", 2.67)
        ('', '')
    """
    if not isinstance(spectral_type, str) or pd.isna(abs_mag):
        return ""
    if _GIANT_CLASS.search(spectral_type) and float(abs_mag) > 3.0:
        return "obří třída svítivosti neodpovídá jasnosti"
    return ""


def _clean(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Sjednotí sloupce, převede čísla a odstraní nepoužitelné řádky.

    Args:
        df: Surová tabulka hvězd.

    Returns:
        Dvojice (vyčištěný katalog, seznam varování pro uživatele).

    Raises:
        CatalogError: Pokud chybí povinné sloupce nebo nezůstane žádná hvězda.
    """
    warnings: list[str] = []
    df = df.rename(columns=lambda c: str(c).strip())
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise CatalogError("V souboru chybí povinné sloupce: " + ", ".join(missing)
                           + ". Povinné jsou: " + ", ".join(REQUIRED_COLUMNS) + ".")
    if len(df) > MAX_ROWS:
        raise CatalogError(f"Katalog má {len(df)} řádků, maximum je {MAX_ROWS}.")

    df = df.copy()
    for col in NUMERIC_COLUMNS:
        if col in df.columns:
            # Česká čísla s desetinnou čárkou („11,9“) převedeme na tečku.
            df[col] = pd.to_numeric(df[col].astype(str).str.replace(",", ".", regex=False)
                                    .replace({"": np.nan, "nan": np.nan}), errors="coerce")

    bad = df[list(REQUIRED_COLUMNS[1:])].isna().any(axis=1)
    if bad.any():
        warnings.append(f"Vynecháno {int(bad.sum())} hvězd bez platných souřadnic.")
        df = df[~bad]

    # Volitelné sloupce doplníme výchozími hodnotami.
    if "hyg_id" not in df.columns:
        df["hyg_id"] = np.arange(len(df)) + 1_000_000
    df["hyg_id"] = pd.to_numeric(df["hyg_id"], errors="coerce")
    if df["hyg_id"].isna().any():
        df.loc[df["hyg_id"].isna(), "hyg_id"] = np.arange(int(df["hyg_id"].isna().sum())) + 2_000_000
    df["hyg_id"] = df["hyg_id"].astype(int)
    dupes = df["hyg_id"].duplicated()
    if dupes.any():
        warnings.append(f"Vynecháno {int(dupes.sum())} duplicitních záznamů.")
        df = df[~dupes]

    df["distance_ly"] = np.sqrt(df["x_ly"] ** 2 + df["y_ly"] ** 2 + df["z_ly"] ** 2)
    far = df["distance_ly"] > MAX_DISTANCE_LY
    if far.any():
        warnings.append(f"Vynecháno {int(far.sum())} hvězd dál než {MAX_DISTANCE_LY:.0f} ly.")
        df = df[~far]

    for col, default in (("spectral_class", "?"), ("spectral_type", ""),
                         ("gliese", ""), ("constellation", "")):
        if col not in df.columns:
            df[col] = default
        df[col] = df[col].fillna(default).astype(str)
    df.loc[~df["spectral_class"].isin(list(SPECTRAL_LABELS)), "spectral_class"] = "?"
    for col in ("abs_mag", "luminosity_sun", "color_index"):
        if col not in df.columns:
            df[col] = np.nan

    # Záznamy, které si samy odporují, vyřadíme – do mapy ani simulace nepatří.
    issues = [quality_issue(t, m) for t, m in zip(df["spectral_type"], df["abs_mag"])]
    suspicious = np.array([bool(i) for i in issues], dtype=bool)
    if suspicious.any():
        names = ", ".join(df.loc[suspicious, "name"].astype(str))
        warnings.append(f"Vyřazeno {int(suspicious.sum())} podezřelých záznamů ({names}): "
                        "obří třída svítivosti neodpovídá jasnosti.")
        df = df[~suspicious]
    df = df.drop(columns=["quality_flag"], errors="ignore")

    # Hmotnost pro gravitační kompas: vlastní sloupec mass_sun má přednost před odhadem.
    estimated = [estimate_mass_sun(m, lum, c) for m, lum, c in
                 zip(df["abs_mag"], df["luminosity_sun"], df["spectral_class"])]
    given = df["mass_sun"] if "mass_sun" in df.columns else pd.Series(np.nan, index=df.index)
    df["mass_sun"] = given.where(given > 0, estimated).astype(float)

    unknown = int((df["spectral_class"] == "?").sum())
    if unknown:
        warnings.append(f"{unknown} hvězd nemá známou spektrální třídu (zobrazeny šedě).")
    if df.empty:
        raise CatalogError("Po kontrole nezůstala v katalogu žádná použitelná hvězda.")
    return df.sort_values("distance_ly").reset_index(drop=True), warnings


def load_catalog(path: str | Path = DEFAULT_CATALOG) -> tuple[pd.DataFrame, list[str]]:
    """Načte katalog hvězd ze souboru CSV.

    Args:
        path: Cesta k CSV; výchozí je ``data/stars_20ly.csv``.

    Returns:
        Dvojice (katalog, varování). Katalog obsahuje mimo jiné sloupce
        ``hyg_id``, ``name``, ``x_ly``, ``y_ly``, ``z_ly``, ``distance_ly``,
        a ``spectral_class``. Podezřelé záznamy (viz ``quality_issue``) jsou vyřazené.

    Raises:
        CatalogError: Soubor neexistuje nebo je nepoužitelný.

    Example:
        >>> catalog, warnings = load_catalog()
        >>> len(catalog), round(float(star_by_id(catalog, 8087)["distance_ly"]), 3)
        (108, 11.905)
    """
    path = Path(path)
    if not path.exists():
        raise CatalogError(f"Katalog {path} neexistuje. Spusťte scripts/build_star_catalog.py.")
    return _clean(pd.read_csv(path, encoding="utf-8"))


def parse_upload(contents: str, filename: str) -> tuple[pd.DataFrame, list[str]]:
    """Zpracuje soubor nahraný komponentou ``dcc.Upload``.

    Zvládá kódování UTF-8 i Windows-1250 (český Excel) a oddělovač čárku
    i středník.

    Args:
        contents: Řetězec ``data:<typ>;base64,<data>`` z ``dcc.Upload``.
        filename: Původní název souboru (kontroluje se přípona).

    Returns:
        Dvojice (katalog, varování).

    Raises:
        CatalogError: Soubor není CSV, nejde dekódovat nebo neprošel kontrolou.
    """
    if not filename or not filename.lower().endswith(".csv"):
        raise CatalogError("Nahrajte prosím soubor ve formátu CSV.")
    try:
        _, encoded = contents.split(",", 1)
        raw = base64.b64decode(encoded)
    except (ValueError, TypeError) as exc:
        raise CatalogError("Soubor se nepodařilo přečíst.") from exc
    for encoding in ("utf-8-sig", "cp1250"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise CatalogError("Neznámé kódování souboru (podporováno UTF-8 a Windows-1250).")
    try:
        df = pd.read_csv(io.StringIO(text), sep=None, engine="python")
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise CatalogError(f"Soubor není platné CSV: {exc}") from exc
    return _clean(df)


def star_by_id(catalog: pd.DataFrame, hyg_id: int) -> pd.Series:
    """Vrátí řádek hvězdy podle HYG id.

    Raises:
        KeyError: Hvězda v katalogu není.
    """
    match = catalog[catalog["hyg_id"] == int(hyg_id)]
    if match.empty:
        raise KeyError(f"Hvězda s id {hyg_id} v katalogu chybí.")
    return match.iloc[0]


def distance_between(catalog: pd.DataFrame, id_a: int, id_b: int) -> float:
    """Vzdálenost dvou hvězd v katalogu [ly].

    Example:
        >>> catalog, _ = load_catalog()
        >>> round(distance_between(catalog, 8087, 19799), 2)   # Tau Ceti – 40 Eridani
        10.02
    """
    a, b = star_by_id(catalog, id_a), star_by_id(catalog, id_b)
    return float(np.sqrt(sum((a[c] - b[c]) ** 2 for c in ("x_ly", "y_ly", "z_ly"))))


def positions(catalog: pd.DataFrame) -> np.ndarray:
    """Souřadnice všech hvězd jako pole tvaru (n, 3) [ly]."""
    return catalog[["x_ly", "y_ly", "z_ly"]].to_numpy(dtype=float)


def to_store(catalog: pd.DataFrame) -> list[dict]:
    """Převede katalog do formátu pro ``dcc.Store`` (seznam záznamů JSON)."""
    return catalog.replace({np.nan: None}).to_dict("records")


def from_store(records: list[dict]) -> pd.DataFrame:
    """Obnoví katalog z ``dcc.Store`` (inverzní k ``to_store``)."""
    return pd.DataFrame.from_records(records)
