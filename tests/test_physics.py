"""Testy fyzikálních modelů proti referenčním hodnotám ze simulation_figures.md.

Spuštění::

    python -m unittest discover tests
"""

import math
import unittest

import numpy as np

from hailmary import astrophage, mission, propulsion, relativity
from hailmary.constants import G_STANDARD, accel_to_natural, g_to_ms2
from hailmary.formatting import fmt_number, fmt_years
from hailmary.presets import FILM_RETURN_ACCEL_MS2, FILM_RETURN_SHIP_TIME_YR


class TestRelativity(unittest.TestCase):
    """Trajektorie se stálým vlastním zrychlením."""

    def test_book_outbound_15_ms2(self):
        """Kniha, 15 m/s²: 3,840649 r. posádka, 13,105579 r. Země, 0,995362 c."""
        plan = relativity.plan_trip(11.9, 15.0)
        self.assertAlmostEqual(plan.ship_time_yr, 3.840649087, places=6)
        self.assertAlmostEqual(plan.earth_time_yr, 13.105578577, places=6)
        self.assertAlmostEqual(plan.peak_beta, 0.995361913, places=6)
        self.assertAlmostEqual(plan.peak_rapidity, 3.032139345, places=6)
        self.assertAlmostEqual(plan.peak_gamma, 10.395, places=3)

    def test_exact_1_5_g(self):
        """Přesně 1,5 g: 3,893494 r. posádka, 13,128235 r. Země."""
        plan = relativity.plan_trip(11.9, g_to_ms2(1.5))
        self.assertAlmostEqual(plan.ship_time_yr, 3.893493593, places=6)
        self.assertAlmostEqual(plan.earth_time_yr, 13.128235164, places=6)

    def test_fuel_limited_book_fuel(self):
        """2 000 t paliva, 100 t loď: max 0,909091 c, 6,57 r. posádka, 13,90 r. Země."""
        plan = relativity.plan_trip(11.9, 15.0, mass_ratio_available=21.0)
        self.assertTrue(plan.fuel_limited)
        self.assertAlmostEqual(plan.peak_beta, 10 / 11, places=6)
        self.assertAlmostEqual(plan.ship_time_yr, 6.57, places=2)
        self.assertAlmostEqual(plan.earth_time_yr, 13.90, places=2)

    def test_book_return(self):
        """Návrat 0,9 g: 5,518 r. (kniha uvádí 5,5 r.)."""
        plan = relativity.plan_trip(11.9, g_to_ms2(0.9))
        self.assertAlmostEqual(plan.ship_time_yr, 5.518059131, places=6)
        self.assertAlmostEqual(plan.earth_time_yr, 13.886837804, places=6)

    def test_film_return_inferred_acceleration(self):
        """Film: 4 r. 2 m. 11 d. odpovídá ≈ 1,347 g, 0,99417 c, 13,26 r. na Zemi."""
        self.assertAlmostEqual(FILM_RETURN_SHIP_TIME_YR, 4.1968, places=4)
        self.assertAlmostEqual(FILM_RETURN_ACCEL_MS2 / G_STANDARD, 1.347, places=3)
        plan = relativity.plan_trip(11.9, FILM_RETURN_ACCEL_MS2)
        self.assertAlmostEqual(plan.peak_beta, 0.99417, places=5)
        self.assertAlmostEqual(plan.earth_time_yr, 13.26, places=2)

    def test_book_3y9m_requires_1_583_g(self):
        """3,75 roku přesně by vyžadovalo 15,519 m/s² (1,5825 g)."""
        accel = relativity.solve_acceleration_for_ship_time(11.9, 3.75)
        self.assertAlmostEqual(accel, 15.519446636, places=5)

    def test_no_false_coast_phase(self):
        """Zaokrouhlovací chyba nesmí vytvořit fázi plachtění (chyba nalezená při testování)."""
        plan = relativity.plan_trip(11.904815852838716, 15.0)
        self.assertEqual(plan.coast_distance_ly, 0.0)

    def test_simulation_consistent_with_plan(self):
        """Navzorkovaná trajektorie končí v cíli ve stejném čase jako souhrn."""
        plan = relativity.plan_trip(11.9, 15.0, mass_ratio_available=21.0)
        df = relativity.simulate_trip(plan, final_mass_kg=100_000)
        self.assertAlmostEqual(df["x"].iloc[-1], 11.9, places=6)
        self.assertAlmostEqual(df["t"].iloc[-1], plan.earth_time_yr, places=6)
        self.assertAlmostEqual(df["mass_kg"].iloc[0], 2_100_000, delta=1)
        self.assertTrue((np.diff(df["t"]) > 0).all(), "čas na Zemi musí monotónně růst")
        self.assertTrue((df["beta"] < 1).all(), "loď nesmí dosáhnout rychlosti světla")

    def test_extreme_acceleration_is_stable(self):
        """Extrémní zrychlení (100 g) nesmí vést k přetečení ani NaN."""
        with np.errstate(all="raise"):
            plan = relativity.plan_trip(20.0, 100 * G_STANDARD)
            df = relativity.simulate_trip(plan, 100_000)
        self.assertTrue(np.isfinite(df.select_dtypes("number").to_numpy()).all())

    def test_invalid_inputs_raise(self):
        """Nesmyslné vstupy vyhodí srozumitelnou ValueError."""
        for distance, accel in ((0, 15), (-1, 15), (11.9, 0), (11.9, float("nan"))):
            with self.assertRaises(ValueError):
                relativity.plan_trip(distance, accel)
        with self.assertRaises(ValueError):
            relativity.plan_trip(11.9, 15, mass_ratio_available=0.5)

    def test_zero_fuel_never_arrives(self):
        """Bez paliva (poměr hmotností 1) loď nikdy nedorazí."""
        plan = relativity.plan_trip(11.9, 15.0, mass_ratio_available=1.0)
        self.assertTrue(math.isinf(plan.ship_time_yr))

    def test_state_clamps_out_of_range_time(self):
        """Čas mimo rozsah mise se ořízne na začátek/konec."""
        df = relativity.simulate_trip(relativity.plan_trip(11.9, 15.0), 100_000)
        self.assertEqual(relativity.state_at_earth_time(df, -5)["x"], 0.0)
        self.assertAlmostEqual(relativity.state_at_earth_time(df, 1e6)["x"], 11.9, places=6)


class TestMission(unittest.TestCase):
    """Řetězení etap mise."""

    def setUp(self):
        self.pos = {0: np.zeros(3), 1: np.array([11.9, 0.0, 0.0]), 2: np.array([11.9, 10.0, 0.0])}
        self.legs = [
            mission.Leg("travel", 0, 1, "A → B", accel_ms2=15.0, fuel_kg=2e6),
            mission.Leg("stay", 1, 1, "pobyt", duration_yr=0.5),
            mission.Leg("travel", 1, 2, "B → C", accel_ms2=g_to_ms2(0.9), fuel_kg=1.33e6),
        ]

    def test_times_add_up(self):
        df, res = mission.simulate_mission(self.legs, self.pos, 100_000)
        expected_tau = (relativity.plan_trip(11.9, 15.0).ship_time_yr + 0.5
                        + relativity.plan_trip(10.0, g_to_ms2(0.9)).ship_time_yr)
        self.assertAlmostEqual(df["tau"].iloc[-1], expected_tau, places=6)
        self.assertAlmostEqual(res[1].ship_time_yr, res[1].earth_time_yr)  # pobyt: γ = 1
        self.assertTrue((np.diff(df["t"]) >= 0).all())

    def test_path_is_continuous_and_ends_at_target(self):
        df, _ = mission.simulate_mission(self.legs, self.pos, 100_000)
        np.testing.assert_allclose(df[["px", "py", "pz"]].iloc[-1], [11.9, 10.0, 0.0], atol=1e-6)
        jumps = np.linalg.norm(np.diff(df[["px", "py", "pz"]].to_numpy(), axis=0), axis=1)
        self.assertLess(jumps.max(), 0.2, "poloha lodi nesmí mezi vzorky skákat")
        self.assertAlmostEqual(df["x"].iloc[-1], 21.9, places=6)

    def test_refuel_between_legs(self):
        """S omezením paliva začíná každá letová etapa s vlastním palivem."""
        df, _ = mission.simulate_mission(self.legs, self.pos, 100_000, fuel_limited=True)
        first_leg3 = df[df["leg"] == 2]["mass_kg"].iloc[0]
        self.assertAlmostEqual(df["mass_kg"].iloc[0], 2_100_000, delta=1)
        self.assertAlmostEqual(first_leg3, 1_430_000, delta=1)

    def test_errors(self):
        with self.assertRaises(mission.MissionError):
            mission.simulate_mission([mission.Leg("travel", 0, 0, "x", accel_ms2=10)], self.pos, 1e5)
        with self.assertRaises(KeyError):
            mission.simulate_mission([mission.Leg("travel", 0, 9, "x", accel_ms2=10)], self.pos, 1e5)


class TestPropulsion(unittest.TestCase):
    """Ideální fotonová raketa."""

    def test_outbound_fuel_gap(self):
        """Cesta tam vyžaduje 42 921 225 kg, tj. 21,46× víc než 2 000 t."""
        required = propulsion.required_fuel_kg(11.9, 15.0, 100_000)
        self.assertAlmostEqual(required, 42_921_224.917, delta=1)
        self.assertAlmostEqual(required / 2_000_000, 21.460612, places=5)

    def test_return_fuel_gap(self):
        """Návrat 0,9 g vyžaduje 16 745 013 kg, tj. 12,59× víc než 1 330 t."""
        required = propulsion.required_fuel_kg(11.9, g_to_ms2(0.9), 100_000)
        self.assertAlmostEqual(required, 16_745_012.880, delta=1)
        self.assertAlmostEqual(required / 1_330_000, 12.590235, places=5)

    def test_film_screen_mass_inference(self):
        """6,04 g/s při 15 m/s² → 120 716 kg; minus 11 581 kg paliva → 109 135 kg."""
        mass = propulsion.mass_from_fuel_flow(0.00604, 15.0)
        self.assertAlmostEqual(mass, 120_716.430, delta=0.01)
        self.assertAlmostEqual(mass - 11_581, 109_135.430, delta=0.01)

    def test_max_beta_formula(self):
        """v/c = (R − 1)/(R + 1) pro poměr hmotností R."""
        for ratio in (2.0, 21.0, 430.0):
            self.assertAlmostEqual(propulsion.max_peak_beta(ratio), (ratio - 1) / (ratio + 1))


class TestAstrophage(unittest.TestCase):
    """Modely šíření, stmívání a spektra."""

    def test_spread_reproducible_with_seed(self):
        """Stejné semínko = stejný výsledek (opakovatelnost Monte Carlo)."""
        pos = np.random.default_rng(1).uniform(-10, 10, (30, 3))
        ids = np.arange(30)
        a = astrophage.simulate_spread(pos, ids, 0, n_runs=20, seed=7)
        b = astrophage.simulate_spread(pos, ids, 0, n_runs=20, seed=7)
        np.testing.assert_array_equal(a.arrival_years, b.arrival_years)
        self.assertTrue((a.arrival_years[:, 0] == 0).all(), "výchozí hvězda je nakažena v čase 0")

    def test_spread_respects_light_speed(self):
        """Nákaza nikdy nedorazí rychleji, než dovoluje zvolená rychlost šíření."""
        pos = np.random.default_rng(2).uniform(-10, 10, (25, 3))
        res = astrophage.simulate_spread(pos, np.arange(25), 0, speed_c=0.2, n_runs=30)
        direct = np.linalg.norm(pos - pos[0], axis=1) / 0.2
        finite = np.isfinite(res.arrival_years)
        self.assertTrue((res.arrival_years[finite] >= np.broadcast_to(direct, res.arrival_years.shape)[finite] - 1e-9).all())

    def test_spread_rejects_bad_params(self):
        with self.assertRaises(ValueError):
            astrophage.simulate_spread(np.zeros((2, 3)), np.array([0, 1]), 0, speed_c=1.5)
        with self.assertRaises(ValueError):
            astrophage.simulate_spread(np.zeros((2, 3)), np.array([0, 1]), origin_id=99)

    def test_nearest_spread_tree(self):
        """Model „vždy k nejbližší“: strom pokrývá všechny hvězdy, rodič je nakažen dřív."""
        pos = np.random.default_rng(3).uniform(-10, 10, (40, 3))
        ids = np.arange(100, 140)
        res = astrophage.simulate_nearest_spread(pos, ids, origin_id=100, speed_c=0.1)
        arrival = dict(zip(res.star_ids, res.arrival_years[0]))
        self.assertTrue(np.isfinite(res.arrival_years).all(), "všechny hvězdy se nakonec nakazí")
        edges = astrophage.spread_edges(res, horizon_years=np.inf)
        self.assertEqual(len(edges), 39, "strom o n uzlech má n − 1 hran")
        for parent, child in edges:
            self.assertLess(arrival[parent], arrival[child])

    def test_nearest_spread_first_hop_is_nearest(self):
        """První nakažená hvězda je nejbližší sousedka počátku."""
        pos = np.random.default_rng(4).uniform(-10, 10, (30, 3))
        res = astrophage.simulate_nearest_spread(pos, np.arange(30), origin_id=0, speed_c=0.5)
        first = int(np.argsort(res.arrival_years[0])[1])
        nearest = int(np.argsort(np.linalg.norm(pos - pos[0], axis=1))[1])
        self.assertEqual(first, nearest)

    def test_taumoeba_restores_sun(self):
        """S taumébou se svítivost vrátí téměř na 100 %, bez ní zůstane na 90 %."""
        without = astrophage.solar_dimming(release_year=None)
        with_t = astrophage.solar_dimming(release_year=30)
        self.assertAlmostEqual(without["luminosity"].iloc[-1], 0.90, places=2)
        self.assertGreater(with_t["luminosity"].iloc[-1], 0.995)

    def test_wien_peak(self):
        """Maximum Planckovy křivky Slunce leží u ~502 nm (Wienův zákon)."""
        lam = np.linspace(100e-9, 3e-6, 5000)
        peak = lam[np.argmax(astrophage.planck_radiance(lam, 5772))]
        self.assertAlmostEqual(peak * 1e9, 2.897771955e-3 / 5772 * 1e9, delta=1)


class TestFormatting(unittest.TestCase):
    def test_czech_formats(self):
        self.assertEqual(fmt_years(3.75), "3 roky 9 měsíců")
        self.assertEqual(fmt_years(1 / 12), "1 měsíc")
        self.assertEqual(fmt_years(5), "5 let")
        self.assertEqual(fmt_number(1234.5, 1), "1 234,5")
        self.assertEqual(fmt_number(float("nan")), "–")

    def test_unit_conversion(self):
        self.assertAlmostEqual(accel_to_natural(G_STANDARD), 1.0323, places=4)


if __name__ == "__main__":
    unittest.main()
