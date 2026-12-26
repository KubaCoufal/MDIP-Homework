"""Mise z více etap: řetězení letů a pobytů do jedné časové osy.

Kniha nepopisuje jediný let, ale celou cestu: Země → Tau Ceti, pobyt
u Tau Ceti (setkání s Rockym, výzkum tauméby) a let k 40 Eridani (Erid).
Tento modul spojí jednotlivé etapy do jedné trajektorie se společnými
hodinami na Zemi i na lodi, s polohou lodi v prostoru (sloupce ``px``,
``py``, ``pz``) a s hmotností včetně doplnění paliva mezi etapami.

Každá etapa nese ``status``: ``"kánon"`` (údaje z knihy/filmu),
``"odhad"`` (kniha číslo neuvádí, hodnota je náš předpoklad) nebo
``"vlastní"`` (zadal uživatel). Aplikace status zobrazuje v tabulce etap.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from .relativity import PHASE_ACCEL, PHASE_DECEL, plan_trip, simulate_trip

PHASE_STAY = "pobyt u hvězdy"


@dataclass(frozen=True)
class CanonFigure:
    """Hodnota uvedená přímo v knize nebo ve filmu.

    Attributes:
        label: Popisek pro uživatele (česky).
        value: Číselná hodnota v jednotkách simulace.
        source: Odkaz na zdroj (kapitola, čas ve filmu).
    """

    label: str
    value: float
    source: str


@dataclass(frozen=True)
class Leg:
    """Jedna etapa mise.

    Attributes:
        kind: ``"travel"`` (let mezi hvězdami) nebo ``"stay"`` (pobyt u hvězdy).
        origin_id: HYG id výchozí hvězdy.
        destination_id: HYG id cílové hvězdy (u pobytu stejné jako ``origin_id``).
        label: Název etapy pro uživatele.
        accel_ms2: Vlastní zrychlení [m/s²] (jen let).
        fuel_kg: Palivo na začátku etapy [kg]; ``None`` = neznámé (jen let).
        duration_yr: Délka pobytu [rok] (jen pobyt).
        status: ``"kánon"``, ``"odhad"`` nebo ``"vlastní"``.
        source: Zdroj nebo zdůvodnění odhadu.
        canon_ship_time: Kánonový vlastní čas etapy, pokud ho kniha/film uvádí.
    """

    kind: str
    origin_id: int
    destination_id: int
    label: str
    accel_ms2: float = 0.0
    fuel_kg: float | None = None
    duration_yr: float = 0.0
    status: str = "kánon"
    source: str = ""
    canon_ship_time: CanonFigure | None = None


@dataclass(frozen=True)
class LegResult:
    """Výsledek simulace jedné etapy (pro tabulku etap a grafy).

    Časy ``start_*``/``end_*`` jsou od začátku celé mise [rok].
    ``required_fuel_kg`` je palivo, které by etapa potřebovala bez plachtění.
    """

    index: int
    label: str
    kind: str
    status: str
    source: str
    origin_id: int
    destination_id: int
    distance_ly: float
    accel_ms2: float
    fuel_kg: float | None
    required_fuel_kg: float
    coasting: bool
    peak_beta: float
    start_t: float
    end_t: float
    start_tau: float
    end_tau: float
    canon_label: str | None
    canon_ship_time: float | None

    @property
    def ship_time_yr(self) -> float:
        """Vlastní čas posádky v této etapě [rok]."""
        return self.end_tau - self.start_tau

    @property
    def earth_time_yr(self) -> float:
        """Čas na Zemi uplynulý během etapy [rok]."""
        return self.end_t - self.start_t


class MissionError(ValueError):
    """Misi nelze simulovat (např. etapa bez paliva nikdy nedoletí)."""


def simulate_mission(legs: Sequence[Leg], positions: Mapping[int, np.ndarray],
                     dry_mass_kg: float, fuel_limited: bool = False,
                     n_points_per_leg: int = 300) -> tuple[pd.DataFrame, list[LegResult]]:
    """Nasimuluje celou misi etapu po etapě.

    Args:
        legs: Etapy v pořadí, v jakém je loď absolvuje.
        positions: Souřadnice hvězd {HYG id: pole [x, y, z]} v ly.
        dry_mass_kg: Suchá hmotnost lodi [kg].
        fuel_limited: ``True`` = každá etapa smí spotřebovat jen své palivo
            (při nedostatku loď plachtí); ``False`` = trasa podle příběhu,
            potřebné palivo se dopočítá.
        n_points_per_leg: Počet vzorků na jeden let.

    Returns:
        Dvojice (trajektorie, výsledky etap). Trajektorie má sloupce
        ``t``, ``tau``, ``x`` (uražená dráha od startu mise), ``px``, ``py``,
        ``pz``, ``beta``, ``gamma``, ``mass_kg``, ``accel`` (aktuální vlastní
        zrychlení), ``phase`` a ``leg`` (index etapy).

    Raises:
        MissionError: Etapa nemá palivo, nebo je let mezi totožnými hvězdami.
        KeyError: Hvězda etapy chybí v ``positions``.

    Example:
        >>> pos = {0: np.zeros(3), 1: np.array([11.9, 0.0, 0.0])}
        >>> legs = [Leg("travel", 0, 1, "Země → cíl", accel_ms2=15.0, fuel_kg=2e6),
        ...         Leg("stay", 1, 1, "pobyt", duration_yr=0.5)]
        >>> df, results = simulate_mission(legs, pos, dry_mass_kg=100_000)
        >>> round(results[0].ship_time_yr, 4), round(float(df["tau"].iloc[-1]), 4)
        (3.8406, 4.3406)
    """
    frames, results = [], []
    t0 = tau0 = x0 = 0.0
    mass_end = dry_mass_kg
    for index, leg in enumerate(legs):
        a = np.asarray(positions[leg.origin_id], dtype=float)
        if leg.kind == "stay":
            n = 20
            t = np.linspace(t0, t0 + leg.duration_yr, n)
            frame = pd.DataFrame({
                "t": t, "tau": tau0 + (t - t0), "x": np.full(n, x0),
                "px": np.full(n, a[0]), "py": np.full(n, a[1]), "pz": np.full(n, a[2]),
                "beta": 0.0, "gamma": 1.0, "mass_kg": mass_end, "accel": 0.0,
                "phase": PHASE_STAY, "leg": index,
            })
            results.append(LegResult(index, leg.label, leg.kind, leg.status, leg.source,
                                     leg.origin_id, leg.destination_id, 0.0, 0.0, None, 0.0,
                                     False, 0.0, t0, t0 + leg.duration_yr, tau0,
                                     tau0 + leg.duration_yr, None, None))
            t0 += leg.duration_yr
            tau0 += leg.duration_yr
            frames.append(frame)
            continue

        b = np.asarray(positions[leg.destination_id], dtype=float)
        distance = float(np.linalg.norm(b - a))
        if distance == 0:
            raise MissionError(f"Etapa {index + 1}: start a cíl jsou stejná hvězda.")
        limited = fuel_limited and leg.fuel_kg is not None
        ratio = (dry_mass_kg + leg.fuel_kg) / dry_mass_kg if limited else None
        plan = plan_trip(distance, leg.accel_ms2, ratio)
        if not np.isfinite(plan.ship_time_yr):
            raise MissionError(f"Etapa {index + 1} ({leg.label}): bez paliva se loď nerozjede.")

        # při příletu může ještě zbýt palivo
        final_mass = (dry_mass_kg + leg.fuel_kg) / plan.mass_ratio if limited else dry_mass_kg
        trip = simulate_trip(plan, final_mass, n_points_per_leg)
        # x je uletěná dráha, ne souřadnice na mapě
        direction = (b - a) / distance
        frame = pd.DataFrame({
            "t": t0 + trip["t"], "tau": tau0 + trip["tau"], "x": x0 + trip["x"],
            "px": a[0] + direction[0] * trip["x"], "py": a[1] + direction[1] * trip["x"],
            "pz": a[2] + direction[2] * trip["x"],
            "beta": trip["beta"], "gamma": trip["gamma"], "mass_kg": trip["mass_kg"],
            "accel": np.where(trip["phase"].isin([PHASE_ACCEL, PHASE_DECEL]), leg.accel_ms2, 0.0),
            "phase": trip["phase"], "leg": index,
        })
        canon = leg.canon_ship_time
        results.append(LegResult(
            index, leg.label, leg.kind, leg.status, leg.source, leg.origin_id, leg.destination_id,
            distance, leg.accel_ms2, leg.fuel_kg,
            dry_mass_kg * (plan_trip(distance, leg.accel_ms2).mass_ratio - 1.0),
            plan.coast_distance_ly > 0, plan.peak_beta,
            t0, t0 + plan.earth_time_yr, tau0, tau0 + plan.ship_time_yr,
            canon.label if canon else None, canon.value if canon else None,
        ))
        t0 += plan.earth_time_yr
        tau0 += plan.ship_time_yr
        x0 += distance
        mass_end = float(trip["mass_kg"].iloc[-1])
        frames.append(frame)

    if not frames:
        raise MissionError("Mise nemá žádnou etapu.")
    return pd.concat(frames, ignore_index=True), results


def leg_results_to_store(results: list[LegResult]) -> list[dict]:
    """Převede výsledky etap na seznam slovníků pro ``dcc.Store`` (JSON)."""
    return [{**asdict(r), "ship_time_yr": r.ship_time_yr, "earth_time_yr": r.earth_time_yr}
            for r in results]
