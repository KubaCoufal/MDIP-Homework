"""Palivová bilance ideální fotonové rakety (pohon astrofágem).

Astrofág ukládá energii jako hmotu a vyzařuje ji jako infračervené světlo,
takže motor Hail Mary je fotonová raketa s výtokovou rychlostí c. Pro ni
platí relativistická raketová rovnice

    m₀ / m₁ = exp(Δη),

kde Δη je celková změna rapidity. Model předpokládá ideální případ: 100 %
přeměny hmoty na světlo a dokonale nasměrovaný paprsek. Skutečná potřeba
paliva by tedy byla ještě vyšší – vypočtené mezery jsou dolní odhad.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .constants import C_M_S
from .relativity import plan_trip


def mass_ratio_for_rapidity(delta_rapidity: float) -> float:
    """Poměr počáteční a konečné hmotnosti pro změnu rapidity Δη.

    Args:
        delta_rapidity: Celková změna rapidity Δη během letu (bezrozměrná).

    Returns:
        Poměr hmotností m₀ / m₁ = exp(Δη).

    Example:
        >>> round(mass_ratio_for_rapidity(np.log(21.0)), 6)
        21.0
    """
    return float(np.exp(delta_rapidity))


def required_fuel_kg(distance_ly: float, accel_ms2: float, dry_mass_kg: float) -> float:
    """Palivo potřebné pro cestu se zrychlením a brzděním bez plachtění.

    Args:
        distance_ly: Vzdálenost [ly].
        accel_ms2: Vlastní zrychlení [m/s²].
        dry_mass_kg: Hmotnost lodi bez paliva [kg].

    Returns:
        Hmotnost paliva [kg].

    Example:
        >>> round(required_fuel_kg(11.9, 15.0, 100_000) / 1e6, 2)   # kniha, cesta tam
        42.92
    """
    return dry_mass_kg * (plan_trip(distance_ly, accel_ms2).mass_ratio - 1.0)


def max_peak_beta(mass_ratio: float) -> float:
    """Nejvyšší rychlost (v/c), ze které loď ještě stihne zabrzdit.

    Polovina rapidity slouží k rozjezdu a polovina k brzdění, takže
    η_max = ln(R)/2 a v/c = tanh(η_max) = (R − 1)/(R + 1).

    Args:
        mass_ratio: Poměr počáteční a konečné hmotnosti R = m₀ / m₁ (≥ 1).

    Returns:
        Maximální dosažitelná rychlost jako zlomek rychlosti světla [c].

    Example:
        >>> round(max_peak_beta(21.0), 6)       # 2 000 t paliva, 100 t loď
        0.909091
    """
    # půlka změny rapidity padne na brzdění
    return float(np.tanh(np.log(mass_ratio) / 2.0))


def fuel_flow_kg_s(mass_kg: float, accel_ms2: float) -> float:
    """Okamžitá spotřeba paliva fotonové rakety, ṁ = m·a / c.

    Plyne z tahu F = ṁ·c a druhého Newtonova zákona v okamžité klidové
    soustavě lodi.

    Args:
        mass_kg: Okamžitá celková hmotnost lodi včetně paliva [kg].
        accel_ms2: Vlastní zrychlení lodi [m/s²].

    Returns:
        Hmotnostní průtok paliva [kg/s].

    Example:
        >>> round(fuel_flow_kg_s(2_100_000, 15.0) * 1000, 1)   # g/s při startu
        105.1
    """
    return mass_kg * accel_ms2 / C_M_S


def mass_from_fuel_flow(flow_kg_s: float, accel_ms2: float) -> float:
    """Okamžitá hmotnost lodi odvozená ze spotřeby a zrychlení, m = ṁ·c / a.

    Použito pro odhad prázdné hmotnosti lodi z údajů na obrazovce ve filmu.

    Args:
        flow_kg_s: Naměřená spotřeba paliva [kg/s].
        accel_ms2: Vlastní zrychlení lodi [m/s²].

    Returns:
        Odvozená okamžitá hmotnost lodi [kg].

    Example:
        >>> round(mass_from_fuel_flow(0.00604, 15.0))    # film: 6,04 g/s
        120716
    """
    return flow_kg_s * C_M_S / accel_ms2


def fuel_gap_table(cases: list[dict]) -> pd.DataFrame:
    """Porovná potřebné a dostupné palivo pro seznam případů.

    Args:
        cases: Slovníky s klíči ``label``, ``distance_ly``, ``accel_ms2``,
            ``dry_mass_kg`` a ``available_kg`` (viz ``presets.fuel_gap_cases``).

    Returns:
        DataFrame se sloupci ``label``, ``required_kg``, ``available_kg``
        a ``shortfall_factor`` (kolikrát palivo nestačí).

    Example:
        >>> from hailmary.presets import fuel_gap_cases
        >>> fuel_gap_table(fuel_gap_cases())["shortfall_factor"].round(2).tolist()
        [21.46, 12.59]
    """
    rows = []
    for case in cases:
        required = required_fuel_kg(case["distance_ly"], case["accel_ms2"], case["dry_mass_kg"])
        rows.append({
            "label": case["label"],
            "required_kg": required,
            "available_kg": case["available_kg"],
            "shortfall_factor": required / case["available_kg"],
        })
    return pd.DataFrame(rows)
