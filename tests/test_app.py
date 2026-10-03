"""Integrační testy callbacků (bez prohlížeče) a kontrola katalogu.

Callbacky se volají přes HTTP endpoint Dash stejně, jako by je volal
prohlížeč. Testují se i chybové stavy: neplatný vstup, start = cíl,
poškozený nahraný soubor.
"""

import base64
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from dash_client import DashClient  # noqa: E402
from hailmary.stars import CatalogError, load_catalog, parse_upload, to_store  # noqa: E402


def _upload(text: str, encoding: str = "utf-8") -> str:
    """Zakóduje text tak, jak ho posílá dcc.Upload."""
    return "data:text/csv;base64," + base64.b64encode(text.encode(encoding)).decode()


class TestCatalog(unittest.TestCase):
    def test_default_catalog(self):
        catalog, warnings = load_catalog()
        self.assertEqual(len(catalog), 108)
        tau = catalog[catalog["name"] == "Tau Ceti"].iloc[0]
        self.assertAlmostEqual(tau["distance_ly"], 11.905, places=3)
        self.assertFalse((catalog["name"] == "HIP 58910").any(), "podezřelý záznam musí být vyřazen")

    def test_upload_czech_excel(self):
        """CSV z českého Excelu: středník, desetinná čárka, kódování Windows-1250."""
        text = "name;x_ly;y_ly;z_ly\nSlunce;0;0;0\nHvězda;1,5;2;-0,5\n"
        catalog, _ = parse_upload(_upload(text, "cp1250"), "hvezdy.csv")
        self.assertEqual(list(catalog["name"]), ["Slunce", "Hvězda"])
        self.assertAlmostEqual(catalog["x_ly"].iloc[1], 1.5)

    def test_upload_errors(self):
        with self.assertRaises(CatalogError):
            parse_upload(_upload("a,b\n1,2\n"), "spatne.csv")          # chybí sloupce
        with self.assertRaises(CatalogError):
            parse_upload(_upload("name,x_ly,y_ly,z_ly\n"), "prazdny.csv")  # žádné hvězdy
        with self.assertRaises(CatalogError):
            parse_upload(_upload("cokoliv"), "obrazek.png")             # špatná přípona

    def test_upload_removes_suspicious_rows(self):
        """Nahraný katalog prochází stejnou kontrolou kvality jako výchozí."""
        text = ("name,x_ly,y_ly,z_ly,spectral_type,abs_mag\n"
                "Slunce,0,0,0,G2V,4.85\nFalešný obr,1,1,1,K2III,6.0\nSkutečný obr,50,0,0,K0III,0.5\n")
        catalog, warnings = parse_upload(_upload(text), "obri.csv")
        self.assertEqual(list(catalog["name"]), ["Slunce", "Skutečný obr"])
        self.assertTrue(any("Falešný obr" in w for w in warnings))

    def test_upload_drops_missing_coordinates(self):
        text = "name,x_ly,y_ly,z_ly\nA,1,2,3\nB,,2,3\n"
        catalog, warnings = parse_upload(_upload(text), "chybi.csv")
        self.assertEqual(len(catalog), 1)
        self.assertTrue(any("bez platných souřadnic" in w for w in warnings))


class TestCallbacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.client = DashClient(cls.app)
        cls.catalog = to_store(load_catalog()[0])
        cls.inputs = {"accel.value": 15.0, "dry-mass.value": 100, "fuel.value": 2000,
                      "fuel-limit.value": [], "origin.value": 0, "destination.value": 8087,
                      "catalog-store.data": cls.catalog, "scenario.value": "book_outbound",
                      "clock.value": 0}

    def _trajectory(self, **changes):
        return self.client.call("trajectory-store.data", {**self.inputs, **changes})

    def test_trajectory_and_fuel_warning(self):
        res = self._trajectory()
        self.assertEqual(res["status"], 200)
        leg = res["response"]["trajectory-store"]["data"]["legs"][0]
        self.assertAlmostEqual(leg["ship_time_yr"], 3.84, places=2)
        alert = res["response"]["trip-alerts"]["children"][0]["props"]["children"]
        self.assertIn("21,5×", alert)

    def test_same_origin_and_destination(self):
        res = self._trajectory(**{"destination.value": 0})
        self.assertNotIn("trajectory-store", res["response"])
        self.assertIn("různé", res["response"]["trip-alerts"]["children"]["props"]["children"])

    def test_empty_input_shows_error(self):
        res = self._trajectory(**{"dry-mass.value": None})
        self.assertIn("platné", res["response"]["trip-alerts"]["children"]["props"]["children"])

    def test_book_journey_has_three_legs(self):
        """Výchozí scénář: Země -> Tau Ceti -> pobyt -> Erid, s odhadnutými etapami."""
        res = self._trajectory(**{"scenario.value": "book_journey", "destination.value": 19799})
        data = res["response"]["trajectory-store"]["data"]
        self.assertEqual([leg["kind"] for leg in data["legs"]], ["travel", "stay", "travel"])
        self.assertEqual(len(data["waypoints"]), 3)
        self.assertEqual(data["legs"][1]["status"], "odhad")
        self.assertIn("px", data["columns"])
        self.assertIn("Tau Ceti", str(res["response"]["clock"]["marks"]))

    def test_changed_destination_becomes_single_leg(self):
        """Jiný cíl než ve scénáři = jednoduchá mise o jedné etapě."""
        res = self._trajectory(**{"scenario.value": "book_journey", "destination.value": 16496})
        legs = res["response"]["trajectory-store"]["data"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["status"], "vlastní")

    def test_clock_runs_in_browser(self):
        """Ukazatele hodin plní clientside callback – žádný serverový callback je nemá."""
        server_outputs = " ".join(d["output"] for d in self.client.deps if "clientside_function" not in d
                                  or d["clientside_function"] is None)
        self.assertNotIn("kpi-earth", server_outputs)

    def test_all_figures_render(self):
        store = self._trajectory()["response"]["trajectory-store"]["data"]
        res = self.client.call("clocks.figure", {"trajectory-store.data": store, "clock.value": 3})
        self.assertEqual(res["status"], 200)
        for mode in ("spectral", "infection"):
            res = self.client.call("star-map.figure", {
                "trajectory-store.data": store, "layers.value": ["hail_mary", "blip_a", "beetles", "grace_erid"],
                "color-mode.value": mode, "spread-store.data": None, "catalog-store.data": self.catalog,
                "selected-star.data": None, "clock.value": 0})
            self.assertEqual(res["status"], 200, mode)

    def test_star_click_ignores_routes(self):
        res = self.client.call("selected-star.data", {"star-map.clickData": {"points": [{"x": 1}]},
                                                      "catalog-store.data": self.catalog})
        self.assertEqual(res["status"], 204, "klik na trasu (bez customdata) nic nemění")

    def test_bad_upload_keeps_catalog(self):
        res = self.client.call("catalog-store.data", {"upload.contents": _upload("a,b\n1,2"),
                                                      "upload.filename": "spatne.csv"})
        self.assertNotIn("catalog-store", res["response"])
        self.assertIn("nebyl načten", str(res["response"]["upload-status"]))


if __name__ == "__main__":
    unittest.main()
