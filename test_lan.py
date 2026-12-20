"""Exercise network adapters without connecting to physical equipment."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

ROOT = Path(__file__).parent / "custom_components" / "powerhome"
spec = importlib.util.spec_from_loader("lan_test", loader=None, is_package=True)
package = importlib.util.module_from_spec(spec)
package.__path__ = [str(ROOT)]
sys.modules["lan_test"] = package
from lan_test.lan import Charger, Gateway, address, match_connector, overlay, vitals


class LanTests(unittest.IsolatedAsyncioTestCase):
    def test_address(self):
        for host in ("127.0.0.1", "192.168.1.2:9000", "example.com", "169.254.169.254", "8.8.8.8"):
            with self.assertRaises(ValueError):
                address(host)
        self.assertEqual(address(" 192.168.0.2 "), "192.168.0.2")

    def test_phase_supply(self):
        data = {"grid_v": 230, "vehicle_current_a": 31, "vehicle_connected": False,
                **{f"voltage{x}_v":230 for x in "ABC"},
                **{f"current{x}_a":16 for x in "ABC"}}
        self.assertEqual(vitals(data, False)["wall_connector_power"], 7130)
        self.assertEqual(vitals(data, True)["wall_connector_power"], 11040)
        self.assertFalse(vitals(data, False)["cable_connected"])
        del data["currentC_a"]
        self.assertNotIn("wall_connector_power", vitals(data, True))

    def test_matching(self):
        self.assertEqual(match_connector("x", {"a-x","b-y"}), "a-x")
        for dins in ({"a-x","b-x"}, {"a-y"}, set()):
            with self.assertRaises(ValueError):
                match_connector("x", dins)

    async def test_charger(self):
        device = Charger(None, "10.0.0.4", False)
        device.read = AsyncMock(side_effect=[{"serial_number":"x"},
                                             {"vehicle_connected":True}, {"energy_wh":56000}])
        din, data = await device.poll({"a-x"})
        self.assertEqual(din,"a-x")
        self.assertTrue(data["cable_connected"])
        self.assertEqual(data["energy_wh"], 56000)

    async def test_gateway_identity(self):
        client, adapter = AsyncMock(), AsyncMock()
        client.connect.return_value = "another"
        gw = Gateway(client, adapter, {"local"})
        with self.assertRaises(ValueError):
            await gw.poll()
        adapter.live_status.assert_not_called()
        self.assertFalse(await gw.send("backup", {"backup_reserve_percent": 20}))

    async def test_routes(self):
        client, adapter = AsyncMock(), AsyncMock()
        client.connect.return_value = "local"
        adapter.live_status.return_value = {"response":{"load_power":0,"solar_power":None}}
        gw = Gateway(client, adapter, {"local"})
        self.assertEqual(await gw.poll(), {"load_power":0})
        for route in ("operation","backup","grid_import_export"):
            self.assertTrue(await gw.send(route, {}))
        self.assertFalse(await gw.send("storm_mode", {"enabled":True}))
        adapter.storm_mode.assert_not_called()
        adapter.backup.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await gw.send("backup", {})

    async def test_isolation(self):
        a, b = AsyncMock(), AsyncMock()
        a.poll.return_value = ("a", {"wall_connector_power":0})
        b.poll.side_effect = TimeoutError
        site = SimpleNamespace(chargers={"a":a,"b":b}, gateway=None, local_retry={}, local_status={})
        units = {"a":{"vin":"car"}, "b":{"wall_connector_power":7000}}
        await overlay(site, {}, units)
        self.assertEqual(units["a"]["vin"], "car")
        self.assertEqual(units["a"]["wall_connector_power"], 0)
        self.assertEqual(units["b"]["wall_connector_power"], 7000)
        self.assertIn("b", site.local_retry)
