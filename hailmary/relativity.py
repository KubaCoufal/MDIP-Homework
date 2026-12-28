"""Relativistická trajektorie lodi se stálým vlastním zrychlením.

Loď zrychluje se stálým vlastním zrychlením ``a`` (posádka cítí stálou
„tíhu“), v polovině cesty se otočí a stejně brzdí. Pokud palivo nestačí,
loď po dosažení maximální rychlosti vypne motor, letí setrvačně a brzdí
až před cílem (profil zrychlení – plachtění – brzdění).

Proč rapidita: výpočty probíhají přes rapiditu η, pro kterou platí
v = c·tanh(η) a γ = cosh(η). Rapidita při stálém zrychlení roste lineárně
(η = a·τ), takže je numericky stabilní i velmi blízko rychlosti světla, kde
by přímý výpočet γ = 1/√(1 − v²) ztrácel přesnost.

Jednotky: vzdálenost [ly], čas [rok], rychlost [c], zrychlení na vstupu [m/s²].
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .constants import accel_to_natural

# Fáze letu použité ve sloupci ``phase`` simulované trajektorie.
PHASE_ACCEL = "zrychlování"
PHASE_COAST = "setrvačný let"
PHASE_DECEL = "brzdění"


@dataclass(frozen=True)
class TripPlan:
    """Souhrnné parametry relativistické cesty mezi dvěma body.

    Attributes:
        distance_ly: Vzdálenost cíle [ly].
        accel_ms2: Vlastní zrychlení lodi [m/s²].
        peak_rapidity: Maximální dosažená rapidita η (bezrozměrná).
        coast_distance_ly: Vzdálenost uražená setrvačným letem [ly]; 0 bez plachtění.
        ship_time_yr: Celkový vlastní čas posádky [rok].
        earth_time_yr: Celkový čas v soustavě Země/cíle [rok].
        mass_ratio: Poměr počáteční a konečné hmotnosti potřebný pro let.
        fuel_limited: ``True``, pokud let omezuje dostupné palivo (je nutné plachtění).
    """

    distance_ly: float
    accel_ms2: float
    peak_rapidity: float
    coast_distance_ly: float
    ship_time_yr: float
    earth_time_yr: float
    mass_ratio: float
    fuel_limited: bool

    @property
    def peak_beta(self) -> float:
        """Maximální rychlost jako zlomek rychlosti světla, v/c = tanh(η)."""
        return float(np.tanh(self.peak_rapidity))

    @property
    def peak_gamma(self) -> float:
        """Maximální Lorentzův faktor, γ = cosh(η)."""
        return float(np.cosh(self.peak_rapidity))

    @property
    def accel_time_yr(self) -> float:
        """Vlastní čas jedné fáze zrychlování (nebo brzdění) [rok]."""
        return self.peak_rapidity / accel_to_natural(self.accel_ms2)


def _validate(distance_ly: float, accel_ms2: float) -> None:
    """Ověří, že vstupy dávají fyzikální smysl; jinak vyhodí ``ValueError``."""
    if not np.isfinite(distance_ly) or distance_ly <= 0:
        raise ValueError(f"Vzdálenost musí být kladná, zadáno {distance_ly} ly.")
    if not np.isfinite(accel_ms2) or accel_ms2 <= 0:
        raise ValueError(f"Zrychlení musí být kladné, zadáno {accel_ms2} m/s².")


def flip_rapidity(distance_ly: float, accel_ms2: float) -> float:
    """Maximální rapidita při cestě „zrychli do půlky, pak brzdi“ bez plachtění.

    Ze vztahu pro uraženou dráhu při stálém zrychlení x = (cosh η − 1)/a
    a podmínky x = d/2 plyne η = arccosh(1 + a·d/2).

    Args:
        distance_ly: Vzdálenost cíle [ly].
        accel_ms2: Vlastní zrychlení [m/s²].

    Returns:
        Rapidita v bodě obratu.

    Example:
        >>> round(flip_rapidity(11.9, 15.0), 6)
        3.032139
    """
    _validate(distance_ly, accel_ms2)
    a = accel_to_natural(accel_ms2)
    return float(np.arccosh(1.0 + a * distance_ly / 2.0))


def plan_trip(distance_ly: float, accel_ms2: float,
              mass_ratio_available: float | None = None) -> TripPlan:
    """Spočítá souhrn cesty se stálým vlastním zrychlením.

    Bez omezení paliva (``mass_ratio_available=None``) loď zrychluje do
    poloviny dráhy a pak brzdí. S omezením je maximální rapidita dána
    raketovou rovnicí fotonové rakety: celková změna rapidity 2η nesmí
    překročit ln(m₀/m₁). Pokud to na obrat v půlce nestačí, loď mezi
    zrychlováním a brzděním letí setrvačně.

    Args:
        distance_ly: Vzdálenost cíle [ly], kladná.
        accel_ms2: Vlastní zrychlení [m/s²], kladné.
        mass_ratio_available: Poměr (suchá hmotnost + palivo) / suchá hmotnost,
            nebo ``None`` pro neomezené palivo.

    Returns:
        TripPlan se souhrnem cesty.

    Raises:
        ValueError: Pro nekladnou vzdálenost, zrychlení nebo poměr hmotností < 1.

    Example:
        >>> plan = plan_trip(11.9, 15.0)                 # kniha, 1,5 g
        >>> round(plan.ship_time_yr, 4), round(plan.earth_time_yr, 4)
        (3.8406, 13.1056)
        >>> limited = plan_trip(11.9, 15.0, mass_ratio_available=21.0)
        >>> round(limited.peak_beta, 4), round(limited.ship_time_yr, 2)
        (0.9091, 6.57)
    """
    _validate(distance_ly, accel_ms2)
    a = accel_to_natural(accel_ms2)
    eta_flip = flip_rapidity(distance_ly, accel_ms2)

    if mass_ratio_available is None:
        eta_peak, fuel_limited = eta_flip, False
    else:
        if not np.isfinite(mass_ratio_available) or mass_ratio_available < 1.0:
            raise ValueError("Poměr hmotností musí být alespoň 1.")
        eta_max = np.log(mass_ratio_available) / 2.0
        fuel_limited = eta_max < eta_flip
        eta_peak = eta_max if fuel_limited else eta_flip

    if eta_peak <= 0:
        # Bez paliva se loď nikdy nerozjede – cesta trvá nekonečně dlouho.
        return TripPlan(distance_ly, accel_ms2, 0.0, distance_ly,
                        float("inf"), float("inf"), 1.0, True)

    accel_distance = 2.0 * (np.cosh(eta_peak) - 1.0) / a  # zrychlení + brzdění
    coast_distance = distance_ly - accel_distance
    # Zaokrouhlovací chyba (~1e-15 ly) nesmí vytvořit „falešnou“ fázi plachtění.
    coast_distance = coast_distance if coast_distance > 1e-9 * distance_ly else 0.0
    beta, gamma = np.tanh(eta_peak), np.cosh(eta_peak)

    ship_time = 2.0 * eta_peak / a + coast_distance / (beta * gamma)
    earth_time = 2.0 * np.sinh(eta_peak) / a + coast_distance / beta
    return TripPlan(
        distance_ly=float(distance_ly),
        accel_ms2=float(accel_ms2),
        peak_rapidity=float(eta_peak),
        coast_distance_ly=float(coast_distance),
        ship_time_yr=float(ship_time),
        earth_time_yr=float(earth_time),
        mass_ratio=float(np.exp(2.0 * eta_peak)),
        fuel_limited=bool(fuel_limited),
    )


def simulate_trip(plan: TripPlan, final_mass_kg: float,
                  n_points: int = 400) -> pd.DataFrame:
    """Navzorkuje průběh cesty v rovnoměrných krocích vlastního času lodi.

    Pro každou fázi se používají analytické vztahy (žádná numerická
    integrace, tedy žádná kumulace chyb):

    * zrychlování: η = aτ, t = sinh(η)/a, x = (cosh η − 1)/a
    * setrvačný let: η = konst., dt = γ·dτ, dx = γβ·dτ
    * brzdění: zrcadlově k zrychlování

    Hmotnost lodi sleduje raketovou rovnici fotonové rakety
    m(τ) = m₀·exp(−Δη(τ)), kde Δη je dosud „spotřebovaná“ rapidita.

    Args:
        plan: Souhrn cesty z ``plan_trip``.
        final_mass_kg: Hmotnost lodi po přistání (suchá hmotnost + zbylé palivo) [kg].
        n_points: Počet vzorků (alespoň 2).

    Returns:
        DataFrame se sloupci ``tau`` (vlastní čas), ``t`` (čas Země),
        ``x`` (uražená vzdálenost), ``beta``, ``gamma``, ``rapidity``,
        ``mass_kg`` a ``phase`` (název fáze letu).

    Example:
        >>> df = simulate_trip(plan_trip(11.9, 15.0), final_mass_kg=100_000)
        >>> round(float(df["x"].iloc[-1]), 6), round(float(df["mass_kg"].iloc[0]) / 1e6, 2)
        (11.9, 43.02)
    """
    if not np.isfinite(plan.ship_time_yr):
        raise ValueError("Cestu nelze simulovat: loď bez paliva nikdy nedorazí.")
    n_points = max(int(n_points), 2)
    a = accel_to_natural(plan.accel_ms2)
    eta_p = plan.peak_rapidity
    beta_p, gamma_p = np.tanh(eta_p), np.cosh(eta_p)

    tau_acc = eta_p / a                                   # délka zrychlování
    tau_coast = plan.coast_distance_ly / (beta_p * gamma_p) if plan.coast_distance_ly > 0 else 0.0
    t_acc, x_acc = np.sinh(eta_p) / a, (gamma_p - 1.0) / a
    t_coast = tau_coast * gamma_p
    x_coast = plan.coast_distance_ly

    # Rovnoměrná mřížka vlastního času + přesné hranice fází (ostré zlomy v grafech).
    tau = np.unique(np.concatenate([
        np.linspace(0.0, plan.ship_time_yr, n_points),
        [tau_acc, tau_acc + tau_coast],
    ]))
    tau = tau[tau <= plan.ship_time_yr]

    accel = tau <= tau_acc
    coast = (tau > tau_acc) & (tau <= tau_acc + tau_coast)
    decel = ~(accel | coast)
    s = tau - tau_acc - tau_coast                        # čas od začátku brzdění

    # np.select vyhodnocuje všechny větve pro všechny vzorky; oříznutí
    # rapidity zabrání přetečení sinh/cosh ve větvích, které se nepoužijí.
    eta_acc = np.minimum(a * tau, eta_p)
    eta = np.where(accel, eta_acc, np.where(coast, eta_p, eta_p - a * s))
    eta = np.clip(eta, 0.0, eta_p)
    t = np.select(
        [accel, coast],
        [np.sinh(eta_acc) / a, t_acc + gamma_p * (tau - tau_acc)],
        default=t_acc + t_coast + (np.sinh(eta_p) - np.sinh(eta)) / a,
    )
    x = np.select(
        [accel, coast],
        [(np.cosh(eta_acc) - 1.0) / a, x_acc + gamma_p * beta_p * (tau - tau_acc)],
        default=x_acc + x_coast + (gamma_p - np.cosh(eta)) / a,
    )
    used_rapidity = np.where(accel | coast, eta_acc, eta_p + a * s)
    initial_mass = final_mass_kg * np.exp(2.0 * eta_p)

    return pd.DataFrame({
        "tau": tau,
        "t": t,
        "x": np.minimum(x, plan.distance_ly),
        "beta": np.tanh(eta),
        "gamma": np.cosh(eta),
        "rapidity": eta,
        "mass_kg": initial_mass * np.exp(-used_rapidity),
        "phase": np.select([accel, coast], [PHASE_ACCEL, PHASE_COAST], default=PHASE_DECEL),
    })


def state_at_earth_time(trajectory: pd.DataFrame, earth_time_yr: float) -> dict:
    """Vrátí stav lodi v daném okamžiku pozemského času (lineární interpolace).

    Čas mimo rozsah cesty se ořízne na začátek nebo konec, takže funkce je
    bezpečná i pro hodnoty z posuvníku mimo délku aktuální mise.

    Args:
        trajectory: Výstup ``simulate_trip`` nebo ``mission.simulate_mission``.
        earth_time_yr: Čas od startu v soustavě Země [rok].

    Returns:
        Slovník se všemi číselnými sloupci trajektorie (např. ``t``, ``tau``,
        ``x``, ``beta``, ``gamma``, ``mass_kg``; u mise i ``px``, ``py``, ``pz``)
        a textovým ``phase``. Sloupec ``leg`` (index etapy) se neinterpoluje.

    Example:
        >>> df = simulate_trip(plan_trip(11.9, 15.0), 100_000)
        >>> round(state_at_earth_time(df, 6.55)["beta"], 3)
        0.995
    """
    t = float(np.clip(earth_time_yr, trajectory["t"].iloc[0], trajectory["t"].iloc[-1]))
    numeric = [c for c in trajectory.select_dtypes("number").columns if c not in ("t", "leg")]
    state = {col: float(np.interp(t, trajectory["t"], trajectory[col])) for col in numeric}
    state["t"] = t
    # když se časy sejdou bereme první záznam
    index = min(int(np.searchsorted(trajectory["t"].to_numpy(), t, side="left")), len(trajectory) - 1)
    state["phase"] = trajectory["phase"].iloc[index]
    if "leg" in trajectory:
        state["leg"] = int(trajectory["leg"].iloc[index])
    return state


def ship_time_grid(distances_ly: np.ndarray, accels_ms2: np.ndarray) -> np.ndarray:
    """Vlastní čas cesty (bez omezení paliva) pro mřížku vzdáleností a zrychlení.

    Vektorizovaný výpočet τ = 2·arccosh(1 + a·d/2)/a pro heatmapu.

    Args:
        distances_ly: 1D pole vzdáleností [ly].
        accels_ms2: 1D pole zrychlení [m/s²].

    Returns:
        2D pole tvaru (len(accels_ms2), len(distances_ly)) s vlastním časem [rok].

    Example:
        >>> grid = ship_time_grid(np.array([11.9]), np.array([15.0]))
        >>> round(float(grid[0, 0]), 4)
        3.8406
    """
    a = accel_to_natural(np.asarray(accels_ms2, dtype=float))[:, None]
    d = np.asarray(distances_ly, dtype=float)[None, :]
    return 2.0 * np.arccosh(1.0 + a * d / 2.0) / a


def solve_acceleration_for_ship_time(distance_ly: float, ship_time_yr: float,
                                     low_ms2: float = 0.01,
                                     high_ms2: float = 1000.0) -> float:
    """Najde zrychlení, při kterém cesta bez plachtění trvá zadaný vlastní čas.

    Vlastní čas s rostoucím zrychlením monotónně klesá, proto stačí bisekce
    (není potřeba knihovna SciPy).

    Args:
        distance_ly: Vzdálenost [ly].
        ship_time_yr: Požadovaný vlastní čas posádky [rok].
        low_ms2, high_ms2: Interval hledání [m/s²].

    Returns:
        Zrychlení [m/s²].

    Raises:
        ValueError: Pokud požadovaný čas nelze v intervalu dosáhnout.

    Example:
        >>> round(solve_acceleration_for_ship_time(11.9, 3.75), 3)   # „3 roky 9 měsíců“
        15.519
    """
    def tau(acc: float) -> float:
        return plan_trip(distance_ly, acc).ship_time_yr

    if not tau(high_ms2) <= ship_time_yr <= tau(low_ms2):
        raise ValueError("Požadovaný čas leží mimo dosažitelný rozsah zrychlení.")
    for _ in range(100):
        mid = 0.5 * (low_ms2 + high_ms2)
        if tau(mid) > ship_time_yr:
            low_ms2 = mid
        else:
            high_ms2 = mid
    return 0.5 * (low_ms2 + high_ms2)
