import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj

import yaml

sys.path.insert(0, str(Path(__file__).parent / "custom_components" / "powerhome"))
from controls import FIELDS, card, discover, plan


class TestPowerHome(unittest.TestCase):
    def setUp(self):
        self.entries = [
            Obj(domain=d, platform="tesla_fleet", disabled_by=None,
                translation_key=k, entity_id=f"{d}.house_{field}")
            for field, (d, k, _) in FIELDS.items()
        ]
        self.ids = discover(self.entries)
        self.states = {
            entity: Obj(state=value, attributes={"options": options})
            for entity, value, options in zip(self.ids.values(),
                ["off", "pv_only", "20.0", "autonomous", "on"],
                [[], ["pv_only", "battery_ok"], [], ["autonomous", "self_consumption"], []])
        }

    def test_card(self):
        result = yaml.safe_load(card(self.ids))
        self.assertFalse(result["show_header_toggle"])
        self.assertEqual([r["entity"] for r in result["entities"]], list(self.ids.values()))
        self.assertEqual(len(result["entities"]), 5)

    def test_controls(self):
        result = plan(self.ids, dict(grid_charging=True, export="battery_ok",
                      reserve=35, mode="self_consumption", storm_watch=False), self.states.get)
        self.assertEqual([r[1] for r in result],
                         ["turn_on", "select_option", "set_value", "select_option", "turn_off"])
        self.assertEqual(result[2][2]["value"], 35)

    def test_no_change(self):
        self.assertEqual(plan(self.ids, dict(reserve=20, grid_charging=False), self.states.get), [])

    def test_reject(self):
        for request in [{}, {"reserve": -1}, {"reserve": 101}, {"reserve": 0.5},
                        {"reserve": 30, "export": "invalid"}, {"storm_watch": "false"}]:
            with self.assertRaises(ValueError):
                plan(self.ids, request, self.states.get)

    def test_disabled(self):
        self.entries[0].disabled_by = "user"
        self.assertNotIn("grid_charging", discover(self.entries))

    def test_unavailable(self):
        self.states[self.ids["mode"]].state = "unavailable"
        with self.assertRaises(ValueError):
            plan(self.ids, {"reserve": 50, "mode": "self_consumption"}, self.states.get)
