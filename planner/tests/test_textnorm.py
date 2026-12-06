from planner.services.textnorm import US_STATES, normalize_place, state_code
from planner.tests.base import PlannerTestCase


class TextNormalizationTests(PlannerTestCase):
    def test_place_keys(self):
        cases = {
            "Mc Calla": "mccalla",
            "McCalla": "mccalla",
            "St. Louis": "st louis",
            "Saint Louis": "st louis",
            "Fort Worth": "ft worth",
            "Winston-Salem": "winston salem",
            "Coeur d'Alene": "coeur dalene",
            "  Big Cabin   ": "big cabin",
            "De Forest": "deforest",
            "DeForest": "deforest",
            "La Salle": "lasalle",
            "Mount Vernon": "mt vernon",
            "Mt. Vernon": "mt vernon",
            "Hot Springs": "hot spgs",
            "Los Angeles": "los angeles",
            "El Paso": "elpaso",
            "Sault Ste. Marie": "sault ste marie",
            "Sault Sainte Marie": "sault ste marie",
        }
        for entered, expected in cases.items():
            with self.subTest(entered=entered):
                self.assertEqual(normalize_place(entered), expected)

    def test_state_codes(self):
        self.assertEqual(len(US_STATES), 51)
        cases = {
            "TX": "TX", "tx": "TX", "Texas": "TX", " texas ": "TX",
            "D.C.": "DC", "New  York": "NY", "ZZ": None, "ON": None, "": None,
        }
        for entered, expected in cases.items():
            with self.subTest(entered=entered):
                self.assertEqual(state_code(entered), expected)
