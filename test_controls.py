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


class DirectTesla(unittest.TestCase):
    def test_discovery(self):
        from fleet import batteries
        products = [{"resource_type": "battery", "energy_site_id": 123, "site_name": "Home"},
                    {"resource_type": "solar", "energy_site_id": 1}, {"vin": "car"}]
        self.assertEqual(batteries(products), {"123": "Home"})

    def test_read(self):
        from fleet import values, GRID, EXPORT
        result = values({"components": {GRID: True, EXPORT: "battery_ok"},
                         "backup_reserve_percent": 30, "default_real_mode": "autonomous",
                         "user_settings": {"storm_mode_enabled": False}})
        self.assertEqual(result, dict(reserve=30, grid_charging=False, export="battery_ok",
                                      mode="autonomous", storm_watch=False))
        self.assertIsNone(values({})["storm_watch"])
        self.assertIsNone(values({"components": {"battery": True}})["export"])

    def test_body(self):
        from fleet import command, GRID, EXPORT
        self.assertEqual(command("grid_charging", True), ("grid_import_export", {GRID: False}))
        self.assertEqual(command("export", "never"), ("grid_import_export", {EXPORT: "never"}))
        self.assertEqual(command("reserve", 0), ("backup", {"backup_reserve_percent": 0}))
        self.assertEqual(command("mode", "backup"), ("operation", {"default_real_mode": "backup"}))
        self.assertEqual(command("storm_watch", False), ("storm_mode", {"enabled": False}))
        for k, v in [("reserve", 101), ("grid_charging", 1), ("export", "bad")]:
            with self.assertRaises(ValueError):
                command(k, v)


class TelemetryTests(unittest.TestCase):
    def test_history_with_midnight_and_fallback(self):
        from datetime import datetime
        from readings import energy
        now = datetime.fromisoformat("2026-06-10T09:00:00+01:00")
        rows = [{"timestamp": "2026-06-09T22:00:00Z", "total_home_usage": 8000},
                {"timestamp": "2026-06-09T23:00:00Z", "total_home_usage": 100,
                 "consumer_energy_imported_from_grid": 20, "grid_energy_imported": 0},
                {"timestamp": "2026-06-10T00:05:00Z", "consumer_energy_imported_from_grid": 120,
                 "consumer_energy_imported_from_solar": 80}]
        self.assertEqual(energy({"time_series": rows}, now),
                         {"total_home_usage": 300, "grid_energy_imported": 0,
                          "consumer_energy_imported_from_grid": 140,
                          "consumer_energy_imported_from_solar": 80})
        self.assertEqual(energy({}, now), {})

    def test_charge_history(self):
        from datetime import datetime
        from readings import delivered
        now = datetime.now()
        rows = [{"din": "a", "energy_delivered": 60}, {"din": "b", "energy_delivered": 0},
                {"wall_connectors": [{"din": "a", "wall_connector_energy": 50}]},
                {"energy_delivered": 5000}]
        self.assertEqual(delivered({"time_series": rows}, now, {"a", "b"}), {"a": 110, "b": 0})
        self.assertEqual(delivered({}, now, {"a"}), {})

    def test_live_connectors(self):
        from readings import connectors
        units = connectors({"wall_connectors": [None, {}, {"din": "a", "wall_connector_power": 0}]})
        self.assertEqual(units["a"]["wall_connector_power"], 0)
        self.assertEqual(connectors({}), {})

    def test_overnight_tariff(self):
        from readings import tariff_events
        from datetime import datetime, timedelta
        now = datetime.fromisoformat("2026-01-01T00:30:00+00:00")
        period = {"fromHour": 23, "toHour": 6, "toDayOfWeek": 6}
        winter = {"fromMonth": 10, "toMonth": 4,
                  "tou_periods": {"OFF_PEAK": {"periods": [period]}}}
        events = list(tariff_events({"seasons": {"winter": winter}}, now, now + timedelta(hours=1)))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0].year, 2025)
        self.assertEqual(events[0][1].hour, 6)


class MissingReadings(unittest.TestCase):
    def test_capacity(self):
        from readings import battery_readings
        info = {"nameplate_energy": 13500}
        r = battery_readings({"percentage_charged": 52.2}, info)
        self.assertEqual(r["energy_left"], 7047)
        self.assertIn("Estimated", r["sources"]["energy_left"])
        self.assertEqual(battery_readings({"energy_left": 0}, info)["energy_left"], 0)
        self.assertEqual(battery_readings({"total_pack_energy": 12100}, info)["total_pack_energy"], 12100)
        self.assertIsNone(battery_readings({}, {})["total_pack_energy"])
        pair = {"components": {"batteries": [info, info]}}
        self.assertEqual(battery_readings({}, pair)["total_pack_energy"], 27000)
        pair["battery_count"] = 3
        self.assertIsNone(battery_readings({}, pair)["total_pack_energy"])

    def test_observed_charge(self):
        from datetime import datetime, timedelta, timezone
        from readings import sample_charge, charge_reading
        now = datetime(2026, 1, 1, 21, tzinfo=timezone.utc)
        records = {}
        unit = {"a": {"wall_connector_power": 7200}}
        sample_charge(records, unit, now)
        self.assertIsNone(charge_reading(records["a"])[0])
        sample_charge(records, unit, now + timedelta(minutes=1))
        self.assertEqual(charge_reading(records["a"])[0], 120)
        sample_charge(records, unit, now + timedelta(minutes=10))
        self.assertEqual(charge_reading(records["a"])[0], 120)
        sample_charge(records, {}, now + timedelta(minutes=11))
        sample_charge(records, unit, now + timedelta(minutes=12))
        self.assertEqual(charge_reading(records["a"])[0], 120)
        records["a"]["reported"] = 250
        self.assertEqual(charge_reading(records["a"])[0], 250)
        sample_charge(records, unit, now + timedelta(hours=3))
        self.assertIsNone(charge_reading(records["a"])[0])

    def test_diagnostics_hide_values_and_ids(self):
        from readings import history_shape
        shape = history_shape({"time_series": [{"din": "private", "energy": 12345,
                                                "private-key": "private"}]})
        self.assertNotIn("private", str(shape))
        self.assertNotIn("12345", str(shape))
        self.assertEqual(shape["time_series"]["first"]["energy"], "int")


class DetailTests(unittest.TestCase):
    def test_daily_details(self):
        from datetime import datetime
        from readings import DETAILS, energy
        self.assertEqual(len(DETAILS), 15)
        row = {k: i for i, k in enumerate(DETAILS)}
        totals = energy({"time_series": [row, row]}, datetime.now())
        for key, value in row.items():
            self.assertEqual(totals[key], 2 * value)
        self.assertEqual(totals["total_battery_discharge"], 0)
        self.assertEqual(totals["total_home_usage"], sum(
            2 * v for k, v in row.items() if k.startswith("consumer_")))


class ConnectorStatusTests(unittest.TestCase):
    def test_identification_is_independent(self):
        from readings import charging, vehicle_label
        unit = {"wall_connector_power": 7230, "vin": " "}
        self.assertTrue(charging(unit))
        self.assertEqual(vehicle_label(unit), "Unidentified")
        unit.update(vin="Example", wall_connector_power=0)
        self.assertFalse(charging(unit))
        self.assertEqual(vehicle_label(unit), "Example")
        self.assertIsNone(vehicle_label({}))

    def test_power(self):
        from readings import charging
        for watts in (None, -1, "0", True, float("nan")):
            self.assertIsNone(charging({"wall_connector_power": watts}))
        self.assertFalse(charging({"wall_connector_power": 6}))
        self.assertTrue(charging({"wall_connector_power": 100}))

    def test_cable_requires_explicit_signal(self):
        from readings import cable_connected
        for power in (0, 7230):
            self.assertIsNone(cable_connected({"wall_connector_power": power, "vin": ""}))
        self.assertIsNone(cable_connected({"vehicle_connected": "false"}))
        self.assertFalse(cable_connected({"cable_connected": False}))
        self.assertTrue(cable_connected({"plugged_in": True}))
