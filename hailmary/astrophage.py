"""Modely astrofága: šíření mezi hvězdami, stmívání Slunce a spektrum.

Kniha udává jen kvalitativní chování astrofága (žije na hvězdách, množí se
na planetách s CO₂, „Petrovova linie“ vyzařuje na vlnové délce 25,984 μm).
Číselné parametry níže jsou proto **předpoklady modelu**, ne kánon; v
aplikaci je uživatel může měnit posuvníky.

Obsah:
    simulate_spread       Monte Carlo šíření nákazy po síti hvězd
    simulate_nearest_spread  deterministické šíření vždy k nejbližší hvězdě (strom nákazy)
    spread_curve          počet nakažených hvězd v čase (průměr a pásmo)
    star_infection_stats  pravděpodobnost a medián času nákazy pro každou hvězdu
    solar_dimming         stmívání Slunce a ochlazení Země, s taumébou i bez ní
    planck_radiance       Planckův zákon pro spektrum Slunce
"""

from __future__ import annotations

import heapq
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd

PETROVA_WAVELENGTH_M = 25.984e-6   # vlnová délka Petrovovy linie (kniha)
SUN_TEMPERATURE_K = 5772.0         # efektivní teplota Slunce (IAU)
EARTH_BASE_TEMPERATURE_K = 288.0   # průměrná teplota povrchu Země
MAX_SPREAD_STARS = 300             # strop pro O(n³) výpočet nejkratších cest

H_PLANCK = 6.626_070_15e-34
K_BOLTZMANN = 1.380_649e-23
C_LIGHT = 299_792_458.0


@dataclass(frozen=True)
class SpreadResult:
    """Výsledek Monte Carlo simulace šíření astrofága.

    Attributes:
        arrival_years: Pole (běhy × hvězdy) s časem nákazy [rok]; ``inf`` = nenakažena.
        star_ids: HYG id hvězd ve stejném pořadí jako sloupce ``arrival_years``.
        origin_id: HYG id hvězdy, kde nákaza začala.
        warnings: Upozornění pro uživatele (např. oříznutí katalogu).
        parent_ids: Jen u deterministického modelu: HYG id hvězdy, která danou
            hvězdu nakazila (−1 = počátek nebo nenakažena). Tvoří strom šíření.
    """

    arrival_years: np.ndarray
    star_ids: np.ndarray
    origin_id: int
    warnings: tuple[str, ...] = ()
    parent_ids: np.ndarray | None = None


def _limit_stars(positions_ly: np.ndarray, star_ids: np.ndarray,
                 origin_id: int) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Ověří výchozí hvězdu a případně ořízne katalog na hvězdy nejbližší počátku.

    Raises:
        ValueError: Výchozí hvězda v katalogu chybí.
    """
    star_ids = np.asarray(star_ids)
    if origin_id not in star_ids:
        raise ValueError(f"Výchozí hvězda {origin_id} v katalogu chybí.")
    positions_ly = np.asarray(positions_ly, dtype=float)
    if len(star_ids) <= MAX_SPREAD_STARS:
        return positions_ly, star_ids, []
    origin_pos = positions_ly[star_ids == origin_id][0]
    keep = np.argsort(np.linalg.norm(positions_ly - origin_pos, axis=1))[:MAX_SPREAD_STARS]
    return (positions_ly[keep], star_ids[keep],
            [f"Simulace použila jen {MAX_SPREAD_STARS} hvězd nejbližších výchozí hvězdě."])


def simulate_spread(positions_ly: np.ndarray, star_ids: np.ndarray, origin_id: int,
                    speed_c: float = 0.05, reach_ly: float = 5.0,
                    establish_years: float = 50.0, n_runs: int = 200,
                    seed: int = 42) -> SpreadResult:
    """Simuluje šíření astrofága mezi hvězdami (Monte Carlo).

    Model: z každé nakažené hvězdy se astrofág může dostat k jiné hvězdě ve
    vzdálenosti d s pravděpodobností exp(−d / dosah). Cesta trvá d / rychlost
    a uchycení kolonie náhodnou dobu s exponenciálním rozdělením. V každém
    běhu se náhodně vylosuje síť spojení a čas nákazy každé hvězdy je
    nejkratší cesta od výchozí hvězdy (Floydův–Warshallův algoritmus
    vektorizovaný přes všechny běhy najednou pomocí NumPy).

    Args:
        positions_ly: Souřadnice hvězd, pole (n, 3) [ly].
        star_ids: HYG id hvězd, pole délky n.
        origin_id: HYG id výchozí hvězdy nákazy.
        speed_c: Rychlost šíření astrofága [c], 0 < v ≤ 1.
        reach_ly: Charakteristický dosah skoku [ly].
        establish_years: Střední doba uchycení kolonie [rok].
        n_runs: Počet Monte Carlo běhů.
        seed: Seed generátoru náhodných čísel (opakovatelnost).

    Returns:
        SpreadResult s časy nákazy.

    Raises:
        ValueError: Neplatné parametry nebo výchozí hvězda chybí.

    Example:
        >>> pos = np.array([[0, 0, 0], [1, 0, 0], [50, 0, 0]], dtype=float)
        >>> res = simulate_spread(pos, np.array([0, 1, 2]), origin_id=0,
        ...                       speed_c=0.1, reach_ly=2.0, n_runs=50)
        >>> bool(np.isinf(res.arrival_years[:, 2]).mean() > 0.9)   # 50 ly je moc daleko
        True
    """
    if not 0 < speed_c <= 1:
        raise ValueError("Rychlost šíření musí být v intervalu (0, 1] c.")
    if reach_ly <= 0 or establish_years < 0 or n_runs < 1:
        raise ValueError("Dosah musí být kladný, doba uchycení nezáporná a běhů aspoň 1.")
    # Ponecháme nejvýš MAX_SPREAD_STARS hvězd nejbližších počátku, aby výpočet zůstal rychlý.
    positions_ly, star_ids, warnings = _limit_stars(positions_ly, star_ids, origin_id)

    rng = np.random.default_rng(seed)
    n = len(star_ids)
    dist = np.linalg.norm(positions_ly[:, None, :] - positions_ly[None, :, :], axis=-1)

    # Náhodná síť: hrana existuje s pravděpodobností exp(-d/dosah).
    link = rng.random((n_runs, n, n)) < np.exp(-dist / reach_ly)
    delay = dist / speed_c + rng.exponential(establish_years, size=(n_runs, n, n))
    weights = np.where(link, delay, np.inf)
    idx = np.arange(n)
    weights[:, idx, idx] = 0.0

    # Floyd–Warshall pro všechny běhy současně: O(n³) operací, ale bez smyček v Pythonu
    # přes jednotlivé dvojice hvězd.
    for k in range(n):
        np.minimum(weights, weights[:, :, k:k + 1] + weights[:, k:k + 1, :], out=weights)

    origin_index = int(np.flatnonzero(star_ids == origin_id)[0])
    return SpreadResult(weights[:, origin_index, :].copy(), star_ids, int(origin_id), tuple(warnings))


def simulate_nearest_spread(positions_ly: np.ndarray, star_ids: np.ndarray, origin_id: int,
                            speed_c: float = 0.05, establish_years: float = 50.0) -> SpreadResult:
    """Deterministické šíření: astrofág letí vždy k nejbližší nenakažené hvězdě.

    Model: každá nakažená hvězda (každá Petrovova linie) začne po uchycení
    kolonie (``establish_years``) posílat astrofága k nejbližší hvězdě, která
    ještě není nakažená. Jakmile je cíl nakažen – touto nebo jinou hvězdou –,
    zdroj se přesměruje na další nejbližší nenakaženou hvězdu. Výsledkem je
    strom šíření („kdo nakazil koho“) a přesný čas nákazy každé hvězdy.

    Implementace je simulace diskrétních událostí s prioritní frontou
    (``heapq``): fronta drží přílety seřazené podle času; zastaralé přílety
    (zdroj se mezitím přesměroval) se přeskočí. Složitost O(n² log n).

    Args:
        positions_ly: Souřadnice hvězd, pole (n, 3) [ly].
        star_ids: HYG id hvězd, pole délky n.
        origin_id: HYG id výchozí hvězdy nákazy (známý počátek).
        speed_c: Rychlost letu astrofága [c], 0 < v ≤ 1.
        establish_years: Doba od nákazy, než hvězda sama začne šířit [rok].

    Returns:
        SpreadResult s jediným „během“ (``arrival_years`` tvaru (1, n))
        a stromem šíření v ``parent_ids``.

    Raises:
        ValueError: Neplatné parametry nebo výchozí hvězda chybí.

    Example:
        >>> pos = np.array([[0, 0, 0], [1, 0, 0], [3, 0, 0], [0, 5, 0]], dtype=float)
        >>> res = simulate_nearest_spread(pos, np.array([10, 11, 12, 13]), 10,
        ...                               speed_c=1.0, establish_years=0.0)
        >>> res.parent_ids.tolist()            # 10 nakazí 11, 11 nakazí 12, pak 10 nakazí 13
        [-1, 10, 11, 10]
        >>> res.arrival_years[0].tolist()
        [0.0, 1.0, 3.0, 8.0]
    """
    if not 0 < speed_c <= 1:
        raise ValueError("Rychlost šíření musí být v intervalu (0, 1] c.")
    if establish_years < 0:
        raise ValueError("Doba uchycení nesmí být záporná.")
    positions_ly, star_ids, warnings = _limit_stars(positions_ly, star_ids, origin_id)
    n = len(star_ids)
    dist = np.linalg.norm(positions_ly[:, None, :] - positions_ly[None, :, :], axis=-1)

    arrival = np.full(n, np.inf)
    parent = np.full(n, -1)
    target = np.full(n, -1)          # aktuální cíl každého zdroje
    ready = np.full(n, np.inf)       # kdy hvězda začne sama šířit
    queue: list[tuple[float, int, int]] = []

    def launch(source: int, start: float) -> None:
        """Pošle astrofága ze zdroje k nejbližší dosud nenakažené hvězdě."""
        free = np.flatnonzero(np.isinf(arrival))
        if free.size == 0:
            target[source] = -1
            return
        # volná je i hvězda ke který už něco letí
        nearest = int(free[np.argmin(dist[source, free])])
        target[source] = nearest
        heapq.heappush(queue, (start + dist[source, nearest] / speed_c, nearest, source))

    origin = int(np.flatnonzero(star_ids == origin_id)[0])
    arrival[origin] = 0.0
    ready[origin] = establish_years
    launch(origin, ready[origin])
    while queue:
        time, star, source = heapq.heappop(queue)
        if target[source] != star or np.isfinite(arrival[star]):
            continue  # zastaralý přílet: zdroj už míří jinam nebo je cíl nakažen
        arrival[star], parent[star] = time, source
        ready[star] = time + establish_years
        # Všechny zdroje, které mířily na právě nakaženou hvězdu, se přesměrují.
        for other in np.flatnonzero(target == star):
            launch(int(other), max(time, ready[other]))
        launch(star, ready[star])

    parent_ids = np.where(parent >= 0, star_ids[np.maximum(parent, 0)], -1)
    return SpreadResult(arrival[None, :], star_ids, int(origin_id), tuple(warnings), parent_ids)


def spread_edges(result: SpreadResult, horizon_years: float) -> list[tuple[int, int]]:
    """Hrany stromu šíření (zdroj → cíl) pro hvězdy nakažené do daného času.

    Returns:
        Seznam dvojic HYG id (kdo nakazil, koho nakazil); prázdný u Monte Carlo modelu.
    """
    if result.parent_ids is None:
        return []
    arrival = result.arrival_years[0]
    return [(int(p), int(c)) for p, c, t in zip(result.parent_ids, result.star_ids, arrival)
            if p >= 0 and t <= horizon_years]


def spread_curve(result: SpreadResult, horizon_years: float, n_points: int = 200) -> pd.DataFrame:
    """Počet nakažených hvězd v čase přes všechny běhy simulace.

    Args:
        result: Výstup ``simulate_spread``.
        horizon_years: Konec časové osy [rok].
        n_points: Počet bodů časové osy.

    Returns:
        DataFrame se sloupci ``t``, ``mean``, ``p10``, ``p90`` (počet hvězd).
    """
    t = np.linspace(0.0, horizon_years, n_points)
    counts = (result.arrival_years[:, :, None] <= t[None, None, :]).sum(axis=1)
    return pd.DataFrame({
        "t": t,
        "mean": counts.mean(axis=0),
        "p10": np.percentile(counts, 10, axis=0),
        "p90": np.percentile(counts, 90, axis=0),
    })


def star_infection_stats(result: SpreadResult, horizon_years: float) -> pd.DataFrame:
    """Pravděpodobnost nákazy do daného času a medián času nákazy pro každou hvězdu.

    Args:
        result: Výstup ``simulate_spread``.
        horizon_years: Časový horizont [rok].

    Returns:
        DataFrame se sloupci ``hyg_id``, ``probability`` (0–1) a
        ``median_arrival`` [rok] (``NaN``, pokud se hvězda v žádném běhu nenakazila).
    """
    arrivals = result.arrival_years
    infected = arrivals <= horizon_years
    masked = np.where(infected, arrivals, np.nan)
    # Hvězda nenakažená v žádném běhu má medián NaN – to je očekávaný stav, ne chyba.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        median = np.nanmedian(masked, axis=0)
    return pd.DataFrame({
        "hyg_id": result.star_ids,
        "probability": infected.mean(axis=0),
        "median_arrival": median,
    })


def _rk4(func, y0: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Integruje soustavu ODR metodou Runge–Kutta 4. řádu na pevné mřížce ``t``.

    Vlastní implementace místo SciPy: model je malý a aplikace tak nemá
    další závislost.
    """
    y = np.empty((len(t), len(y0)))
    y[0] = y0
    for i in range(len(t) - 1):
        h = t[i + 1] - t[i]
        k1 = func(t[i], y[i])
        k2 = func(t[i] + h / 2, y[i] + h / 2 * k1)
        k3 = func(t[i] + h / 2, y[i] + h / 2 * k2)
        k4 = func(t[i] + h, y[i] + h * k3)
        y[i + 1] = np.maximum(y[i] + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4), 0.0)
    return y


def solar_dimming(years: float = 60.0, growth_rate: float = 0.35,
                  initial_fraction: float = 0.01, max_loss: float = 0.10,
                  release_year: float | None = 30.0, predation: float = 3.0,
                  efficiency: float = 0.8, predator_death: float = 0.05,
                  predator_seed: float = 1e-3, climate_feedback: float = 1.0,
                  dt: float = 0.02) -> pd.DataFrame:
    """Stmívání Slunce astrofágem a jeho potlačení taumébou (model dravec–kořist).

    Astrofág A (podíl nosné kapacity Slunce) roste logisticky. Po vypuštění
    tauméby T v roce ``release_year`` ji tauméba požírá (Lotkův–Volterrův model):

        dA/dt = r·A·(1 − A) − β·A·T
        dT/dt = ε·β·A·T − m·T

    Svítivost Slunce L = 1 − ztráta_max · A. Rovnovážná teplota Země je
    úměrná L^(1/4) (Stefanův–Boltzmannův zákon); ``climate_feedback`` > 1
    hrubě zesiluje změnu kvůli zpětným vazbám (led, vodní pára).

    Args:
        years: Délka simulace [rok od objevu Petrovovy linie].
        growth_rate: Rychlost růstu astrofága r [1/rok].
        initial_fraction: Počáteční zaplnění A(0) (0–1).
        max_loss: Ztráta svítivosti při úplném zaplnění (0–1).
        release_year: Rok vypuštění tauméby, ``None`` = bez tauméby.
        predation: Míra požírání β.
        efficiency: Účinnost přeměny potravy na nové tauméby ε.
        predator_death: Úmrtnost tauméby m [1/rok].
        predator_seed: Počáteční množství tauméby po vypuštění.
        climate_feedback: Násobek změny teploty (1 = bez zpětných vazeb).
        dt: Krok integrace [rok].

    Returns:
        DataFrame se sloupci ``t``, ``astrophage``, ``taumoeba``,
        ``luminosity`` (podíl dnešní svítivosti), ``temperature_k`` [K],
        ``temperature_c`` (průměrná teplota Země [°C]) a ``temperature_change``
        (změna teploty; v K i °C je číselně stejná).

    Example:
        >>> df = solar_dimming(release_year=None)
        >>> round(float(df["luminosity"].iloc[-1]), 3)     # bez tauméby: ~ -10 %
        0.9
    """
    if not 0 <= max_loss < 1:
        raise ValueError("Ztráta svítivosti musí být v intervalu [0, 1).")
    t = np.arange(0.0, years + dt / 2, dt)

    def rhs(_t: float, y: np.ndarray) -> np.ndarray:
        a, p = y
        return np.array([growth_rate * a * (1 - a) - predation * a * p,
                         efficiency * predation * a * p - predator_death * p])

    if release_year is None or release_year >= years:
        state = _rk4(rhs, np.array([initial_fraction, 0.0]), t)
    else:
        # Před vypuštěním tauméba neexistuje; po něm pokračujeme s přidanou populací.
        cut = int(np.searchsorted(t, max(release_year, 0.0)))
        before = _rk4(rhs, np.array([initial_fraction, 0.0]), t[:cut + 1])
        after = _rk4(rhs, np.array([before[-1, 0], predator_seed]), t[cut:])
        state = np.vstack([before[:-1], after])

    luminosity = 1.0 - max_loss * state[:, 0]
    equilibrium = EARTH_BASE_TEMPERATURE_K * luminosity ** 0.25
    change = climate_feedback * (equilibrium - EARTH_BASE_TEMPERATURE_K)
    return pd.DataFrame({
        "t": t,
        "astrophage": state[:, 0],
        "taumoeba": state[:, 1],
        "luminosity": luminosity,
        "temperature_k": EARTH_BASE_TEMPERATURE_K + change,
        "temperature_c": EARTH_BASE_TEMPERATURE_K + change - 273.15,
        "temperature_change": change,
    })


def planck_radiance(wavelength_m: np.ndarray, temperature_k: float) -> np.ndarray:
    """Spektrální zář absolutně černého tělesa (Planckův zákon) [W·sr⁻¹·m⁻³].

    Args:
        wavelength_m: Vlnové délky [m].
        temperature_k: Teplota [K].

    Returns:
        Spektrální zář pro každou vlnovou délku.

    Example:
        >>> lam = np.linspace(100e-9, 3e-6, 2000)
        >>> peak = lam[np.argmax(planck_radiance(lam, SUN_TEMPERATURE_K))]
        >>> round(peak * 1e9)          # Wienův zákon: ~502 nm
        502
    """
    wavelength_m = np.asarray(wavelength_m, dtype=float)
    x = H_PLANCK * C_LIGHT / (wavelength_m * K_BOLTZMANN * temperature_k)
    with np.errstate(over="ignore"):
        return 2 * H_PLANCK * C_LIGHT**2 / wavelength_m**5 / np.expm1(x)
