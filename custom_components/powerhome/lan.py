"""Optional device-specific LAN adapters. No Tesla account secrets go to LAN hosts."""
import asyncio
from ipaddress import IPv4Address, IPv4Network
from time import monotonic

import aiohttp

from .readings import numeric

NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def address(value):
    ip = IPv4Address(value.strip())
    if not any(ip in network for network in NETWORKS):
        raise ValueError("Expected a private IPv4 address")
    return str(ip)


def gateway_ids(info):
    gateways = (info.get("components") or {}).get("gateways") or []
    return {v for v in [info.get("id"), *(g.get("din") for g in gateways)] if v}


def match_connector(serial, dins):
    matches = [din for din in dins if serial and din.rsplit("-", 1)[-1] == serial]
    if len(matches) != 1:
        raise ValueError("Connector serial does not match this site")
    return matches[0]


def vitals(data, three_phase):
    readings = {key: data[key] for key in (
        "grid_v", "grid_hz", "vehicle_current_a", "session_energy_wh",
        "handle_temp_c", "mcu_temp_c", "pcba_temp_c", "evse_state",
        "currentA_a", "currentB_a", "currentC_a", "voltageA_v", "voltageB_v", "voltageC_v",
    ) if numeric(data.get(key))}
    for key in ("vehicle_connected", "contactor_closed"):
        if isinstance(data.get(key), bool):
            readings[key] = data[key]
    pairs = ([(f"voltage{x}_v", f"current{x}_a") for x in "ABC"]
             if three_phase else [("grid_v", "vehicle_current_a")])
    if all(v in readings and a in readings for v, a in pairs):
        readings["local_power"] = True
        readings["wall_connector_power"] = sum(readings[v] * readings[a] for v, a in pairs)
    if "vehicle_connected" in readings:
        readings["cable_connected"] = readings["vehicle_connected"]
    return readings


class Charger:
    def __init__(self, session, host, three_phase):
        self.session = session
        self.host = address(host)
        self.three_phase = three_phase
        self.energy = None
        self.next_energy = 0

    async def read(self, path):
        async with self.session.get(
            f"http://{self.host}/api/1/{path}", allow_redirects=False, timeout=4
        ) as response:
            if response.status != 200:
                raise ValueError("Unexpected connector response")
            data = await response.json(content_type=None)
            if not isinstance(data, dict):
                raise ValueError("Invalid connector data")
            return data

    async def poll(self, dins):
        serial = (await self.read("version")).get("serial_number")
        din = match_connector(serial, dins)
        data = vitals(await self.read("vitals"), self.three_phase)
        if not data:
            raise ValueError("No supported readings")
        if monotonic() >= self.next_energy:
            self.next_energy = monotonic() + 60
            try:
                self.energy = (await self.read("lifetime")).get("energy_wh")
            except (aiohttp.ClientError, TimeoutError, ValueError):
                self.energy = None
        if numeric(self.energy):
            data["energy_wh"] = self.energy
        return din, data


class Gateway:
    """Bind the local gateway to the selected cloud site before reading or writing."""

    def __init__(self, client, adapter, allowed):
        self.client = client
        self.adapter = adapter
        self.allowed = allowed
        self.lock = asyncio.Lock()
        self.last_success = None

    async def verify(self):
        if await self.client.connect() not in self.allowed:
            raise ValueError("Gateway belongs to another site")

    async def poll(self):
        async with self.lock:
            await self.verify()
            result = (await self.adapter.live_status())["response"]
            if not any(numeric(result.get(k)) for k in ("percentage_charged", "grid_power", "load_power", "battery_power")):
                raise ValueError("No site measurements")
            self.last_success = monotonic()
            return {k: v for k, v in result.items() if v is not None and k != "wall_connectors"}

    async def settings(self):
        from .fleet import GRID, EXPORT
        async with self.lock:
            await self.verify()
            mapped = await self.adapter.local_config()
            info = (await self.client.get_config()).get("site_info") or {}
        return {k: v for k, v in {
            "reserve": mapped.get("backup_reserve_percent"),
            "mode": mapped.get("default_real_mode"),
            "grid_charging": not info[GRID] if isinstance(info.get(GRID), bool) else None,
            "export": info.get(EXPORT),
        }.items() if v is not None}

    async def send(self, endpoint, payload):
        if (endpoint not in ("operation", "backup", "grid_import_export")
                or self.last_success is None or monotonic() - self.last_success > 30):
            return False
        async with self.lock:
            await self.verify()
            await getattr(self.adapter, endpoint)(**payload)
        return True


async def setup_lan(site):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from . import pairing

    options = site.config_entry.options
    site.chargers = {
        din: Charger(async_get_clientsession(site.hass), **config)
        for din, config in options.get("chargers", {}).items()
    }
    site.dins.update(site.chargers)
    site.gateway = None
    site.local_status = {}
    site.local_retry = {}
    if host := options.get("gateway"):
        try:
            secrets = await pairing.storage(site.hass, site.config_entry).async_load()
            site.gateway = await pairing.gateway(site, host, secrets)
        except Exception:
            site.local_status["gateway"] = "setup_failed"


async def overlay(site, data, units):
    """Merge fresh readings only. A failed device never replaces another's data."""
    async def read(name, fetch):
        if monotonic() < retry.get(name, 0):
            return {}
        try:
            async with asyncio.timeout(9):
                result = await fetch()
        except Exception as err:
            site.local_status[name] = type(err).__name__
            retry[name] = monotonic() + 60
            if name == "gateway":
                site.gateway.last_success = None
            return {}
        site.local_status[name] = "local"
        return result

    retry = site.local_retry
    jobs = {din: read(din, lambda d=din, c=c: c.poll({d})) for din, c in site.chargers.items()}
    if site.gateway:
        jobs["gateway"] = read("gateway", site.gateway.poll)
    for name, result in zip(jobs, await asyncio.gather(*jobs.values())):
        if not result:
            continue
        if name == "gateway":
            data.update(result)
            data["local_fields"] = sorted(result)
        else:
            din, readings = result
            units[din] = {**units.get(din, {}), **readings, "local": True}
