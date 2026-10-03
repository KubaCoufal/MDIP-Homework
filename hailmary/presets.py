"""Scénáře mise podle knihy a filmu Project Hail Mary.

Hodnoty pochází ze souboru ``simulation_figures.md``, kde je u každé uveden
zdroj (kapitola knihy nebo čas ve filmu). Scénář je posloupnost etap
(``mission.Leg``); každá etapa má status:

* ``kánon`` – hodnota přímo uvedená v knize nebo filmu,
* ``odhad`` – kniha číslo neuvádí, jde o náš předpoklad (k doplnění).

Aplikace kánonové hodnoty zobrazuje jako referenční značky, aby bylo vidět,
kde se příběh shoduje s fyzikou a kde ne.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .constants import DAYS_PER_YEAR, g_to_ms2
from .mission import CanonFigure, Leg
from .relativity import solve_acceleration_for_ship_time

# HYG identifikátory hvězd, které se v příběhu objevují.
SOL_ID = 0
TAU_CETI_ID = 8087
ERID_ID = 19799          # 40 Eridani A, domovská hvězda Rockyho

BOOK_DISTANCE_LY = 11.9  # kniha kap. 25, film 00:25:27
BOOK_ACCEL_MS2 = 15.0    # „1,5 g“ (kniha kap. 25) zaokrouhleno na 15 m/s²
BOOK_DRY_MASS_KG = 100_000           # kniha kap. 22
BOOK_FUEL_KG = 2_000_000             # kniha kap. 5 a 25
BOOK_RETURN_FUEL_KG = 1_330_000      # kniha kap. 25
FILM_RETURN_SHIP_TIME_YR = 4 + 2 / 12 + 11 / DAYS_PER_YEAR   # „4 roky, 2 měsíce a 11 dní“
FILM_EMPTY_MASS_PROXY_KG = 109_000   # odvozeno z obrazovky 00:06:26 (11 581 kg, 6,04 g/s)

# Odhady pro etapy, ke kterým kniha neuvádí čísla (status „odhad“).
ESTIMATE_TAU_CETI_STAY_YR = 0.5
ESTIMATE_ERID_ACCEL_MS2 = g_to_ms2(0.9)
ESTIMATE_ERID_FUEL_KG = BOOK_RETURN_FUEL_KG

BOOK_OUTBOUND_CANON = CanonFigure("Kniha: 3 roky 9 měsíců", 3.75, "kniha, kap. 25")


@dataclass(frozen=True)
class Scenario:
    """Přednastavený scénář mise.

    Attributes:
        key: Interní identifikátor (hodnota v rozbalovacím seznamu).
        label: Název scénáře pro uživatele.
        description: Krátké vysvětlení scénáře.
        dry_mass_kg: Suchá hmotnost lodi [kg].
        legs: Etapy mise v pořadí.
        fuel_limited: Zda má simulace ve výchozím stavu respektovat palivo.
        notes: Doplňující poznámky ke zdrojům.
    """

    key: str
    label: str
    description: str
    dry_mass_kg: float
    legs: tuple[Leg, ...]
    fuel_limited: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def first_travel(self) -> Leg:
        """První letová etapa – její parametry ukazují ovladače mise."""
        return next(leg for leg in self.legs if leg.kind == "travel")

    @property
    def origin_id(self) -> int:
        """Výchozí hvězda celé mise."""
        return self.legs[0].origin_id

    @property
    def destination_id(self) -> int:
        """Cílová hvězda celé mise."""
        return self.legs[-1].destination_id

    @property
    def accel_ms2(self) -> float:
        """Zrychlení první letové etapy [m/s²]."""
        return self.first_travel.accel_ms2

    @property
    def fuel_kg(self) -> float | None:
        """Palivo první letové etapy [kg]."""
        return self.first_travel.fuel_kg


FILM_RETURN_ACCEL_MS2 = solve_acceleration_for_ship_time(BOOK_DISTANCE_LY, FILM_RETURN_SHIP_TIME_YR)

OUTBOUND_LEG = Leg("travel", SOL_ID, TAU_CETI_ID, "Země → Tau Ceti", accel_ms2=BOOK_ACCEL_MS2,
                   fuel_kg=BOOK_FUEL_KG, status="kánon", source="kniha, kap. 5, 22 a 25",
                   canon_ship_time=BOOK_OUTBOUND_CANON)

SCENARIOS: dict[str, Scenario] = {
    s.key: s for s in [
        Scenario(
            key="book_journey",
            label="Kniha: celá cesta Země → Tau Ceti → Erid",
            description="Graceova cesta podle knihy: let k Tau Ceti (1,5 g), pobyt u Tau Ceti "
                        "a let s Rockym k 40 Eridani (Erid). Etapy označené „odhad“ kniha "
                        "číselně neuvádí – viz tabulka etap.",
            dry_mass_kg=BOOK_DRY_MASS_KG,
            legs=(
                OUTBOUND_LEG,
                Leg("stay", TAU_CETI_ID, TAU_CETI_ID, "Pobyt u Tau Ceti",
                    duration_yr=ESTIMATE_TAU_CETI_STAY_YR, status="odhad",
                    source="kniha délku pobytu neuvádí; odhad 6 měsíců"),
                Leg("travel", TAU_CETI_ID, ERID_ID, "Tau Ceti → Erid",
                    accel_ms2=ESTIMATE_ERID_ACCEL_MS2, fuel_kg=ESTIMATE_ERID_FUEL_KG, status="odhad",
                    source="odhad: 0,9 g a 1 330 t jako plánovaný návrat poškozené lodi (kap. 25)"),
            ),
        ),
        Scenario(
            key="book_outbound",
            label="Kniha: jen cesta k Tau Ceti (1,5 g)",
            description="Let Země → Tau Ceti tak, jak ho popisuje kniha: stálé zrychlení 1,5 g "
                        "(zaokrouhleno na 15 m/s²) a obrat v polovině cesty.",
            dry_mass_kg=BOOK_DRY_MASS_KG, legs=(OUTBOUND_LEG,),
            notes=("Kniha uvádí 2 000 t astrofága; ideální fotonová raketa by "
                   "potřebovala přibližně 42 900 t.",),
        ),
        Scenario(
            key="book_fuel_limited",
            label="Kniha: 2 000 t paliva (reálná fyzika)",
            description="Stejná loď, ale fyzika respektuje 2 000 t astrofága. "
                        "Loď dosáhne nejvýše 0,909 c a většinu cesty letí setrvačně.",
            dry_mass_kg=BOOK_DRY_MASS_KG, legs=(OUTBOUND_LEG,), fuel_limited=True,
        ),
        Scenario(
            key="book_return",
            label="Kniha: plánovaný návrat poškozené lodi (0,9 g)",
            description="Plánovaný návrat Tau Ceti → Země se 1 330 t paliva "
                        "(3 z 9 palivových nádrží nepoužitelné) a zrychlením 0,9 g.",
            dry_mass_kg=BOOK_DRY_MASS_KG,
            legs=(Leg("travel", TAU_CETI_ID, SOL_ID, "Tau Ceti → Země", accel_ms2=g_to_ms2(0.9),
                      fuel_kg=BOOK_RETURN_FUEL_KG, source="kniha, kap. 25",
                      canon_ship_time=CanonFigure("Kniha: 5,5 roku", 5.5, "kniha, kap. 25")),),
        ),
        Scenario(
            key="film_return",
            label="Film: návrat (4 roky, 2 měsíce, 11 dní)",
            description="Návrat podle filmu. Zrychlení není ve filmu řečeno; "
                        "odvodili jsme ho z udané délky cesty (≈ 1,347 g).",
            dry_mass_kg=FILM_EMPTY_MASS_PROXY_KG,
            legs=(Leg("travel", TAU_CETI_ID, SOL_ID, "Tau Ceti → Země", accel_ms2=FILM_RETURN_ACCEL_MS2,
                      fuel_kg=None, status="kánon", source="film, 02:17:40 (zrychlení odvozeno)",
                      canon_ship_time=CanonFigure("Film: 4 r. 2 m. 11 d.", FILM_RETURN_SHIP_TIME_YR,
                                                  "film, 02:17:40")),),
            notes=("Prázdná hmotnost ~109 t je odvozena z údajů na obrazovce "
                   "(11 581 kg paliva, spotřeba 6,04 g/s).",),
        ),
    ]
}

DEFAULT_SCENARIO = "book_journey"


def fuel_gap_cases() -> list[dict]:
    """Případy pro srovnání potřebného a dostupného paliva v grafu „Pohon“.

    Returns:
        Seznam slovníků s klíči ``label``, ``distance_ly``, ``accel_ms2``,
        ``dry_mass_kg`` a ``available_kg``.

    Example:
        >>> [c["label"] for c in fuel_gap_cases()]
        ['Kniha: cesta tam', 'Kniha: návrat']
    """
    return [
        {"label": "Kniha: cesta tam", "distance_ly": BOOK_DISTANCE_LY, "accel_ms2": BOOK_ACCEL_MS2,
         "dry_mass_kg": BOOK_DRY_MASS_KG, "available_kg": BOOK_FUEL_KG},
        {"label": "Kniha: návrat", "distance_ly": BOOK_DISTANCE_LY, "accel_ms2": g_to_ms2(0.9),
         "dry_mass_kg": BOOK_DRY_MASS_KG, "available_kg": BOOK_RETURN_FUEL_KG},
    ]
