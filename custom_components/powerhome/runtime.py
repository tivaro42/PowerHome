"""One OAuth session and one site poll per Powerwall."""
import asyncio
from datetime import timedelta
import logging

import aiohttp
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .fleet import SERVERS, command, values


class Site(DataUpdateCoordinator):
    def __init__(self, hass, entry, session):
        super().__init__(
            hass, logging.getLogger(__name__), name=entry.title, config_entry=entry,
            update_interval=timedelta(minutes=5),
        )
        self.session = session
        self.site = entry.data["energy_site"]
        self.base = SERVERS[entry.data["region"]] + "/api/1/energy_sites/" + self.site + "/"
        self.lock = asyncio.Lock()

    async def request(self, endpoint, payload=None):
        try:
            async with asyncio.timeout(30):
                response = await self.session.async_request(
                    "GET" if payload is None else "POST", self.base + endpoint,
                    json=payload, allow_redirects=False,
                )
                async with response:
                    if response.status == 401:
                        raise ConfigEntryAuthFailed("Please sign in to Tesla again")
                    response.raise_for_status()
                    body = await response.json()
                    result = body.get("response")
                    if endpoint.startswith("telemetry_history?") and isinstance(result, list):
                        result = {"time_series": result}
                    if (body.get("error") or not isinstance(result, dict)
                            or result.get("result") is False
                            or result.get("code", 200) not in (200, 201, 202)):
                        raise HomeAssistantError("Tesla declined the request")
                    return result
        except aiohttp.ClientResponseError as err:
            if err.status in (400, 401) and "oauth2" in str(err.request_info.url):
                raise ConfigEntryAuthFailed("Please sign in to Tesla again") from err
            raise HomeAssistantError(f"Tesla returned HTTP {err.status}") from err
        except (TimeoutError, aiohttp.ClientError, ValueError) as err:
            raise HomeAssistantError("Tesla communication failed") from err

    async def _async_update_data(self):
        try:
            async with self.lock:
                self.info = await self.request("site_info")
                return values(self.info)
        except ConfigEntryAuthFailed:
            raise
        except HomeAssistantError as err:
            raise UpdateFailed(str(err)) from err

    async def write(self, key, value):
        if self.data.get(key) is None:
            raise HomeAssistantError("This setting is unavailable")
        try:
            endpoint, payload = command(key, value)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        async with self.lock:
            await self.request(endpoint, payload)
        await self.async_request_refresh()


class Telemetry(DataUpdateCoordinator):
    """Independent polling keeps optional telemetry failures away from controls."""

    def __init__(self, site, name, seconds, fetch):
        super().__init__(
            site.hass, logging.getLogger(__name__), config_entry=site.config_entry,
            name=f"{site.name} {name}", update_interval=timedelta(seconds=seconds),
            update_method=fetch,
        )
        self.data = {}


async def setup_readings(site):
    from urllib.parse import urlencode
    from homeassistant.util import dt
    from homeassistant.helpers.storage import Store
    from .readings import battery_readings, connectors, delivered, energy, history_shape, sample_charge

    store = Store(site.hass, 1, f"powerhome.charge_{site.config_entry.entry_id}")
    site.charge = await store.async_load() or {}
    for record in site.charge.values():
        record.pop("watts", None)  # Do not bridge restarts.
    site.history_status = "pending"

    zone = site.info.get("installation_time_zone")
    site.zone = (await dt.async_get_time_zone(zone) if zone else None) or dt.get_default_time_zone()
    site.dins = set(connectors(site.info.get("components") or {}))

    async def optional(endpoint):
        try:
            return await site.request(endpoint)
        except ConfigEntryAuthFailed:
            raise
        except HomeAssistantError as err:
            logging.getLogger(__name__).debug("Cannot read %s: %s", endpoint.split("?")[0], err)
            return {}

    async def live():
        data = await optional("live_status")
        units = connectors(data)
        if site.dins.difference(units) or (not units and not site.dins):
            units.update(connectors(await optional("charger_live_status")))
        site.dins.update(units)
        sample_charge(site.charge, units, dt.now(site.zone))
        if site.charge:
            store.async_delay_save(lambda: site.charge, 15)
        return {**data, **battery_readings(data, site.info), "units": units}

    async def daily():
        now = dt.now(site.zone)
        result = energy(await optional("calendar_history?kind=energy&period=day"), now)
        if site.dins:
            query = urlencode({
                "kind": "charge", "time_zone": str(site.zone),
                "start_date": now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(),
                "end_date": now.isoformat(timespec="seconds"),
            })
            history = await optional("telemetry_history?" + query)
            site.history_shape = history_shape(history)
            totals = delivered(history, now, site.dins)
            site.history_status = ("reported" if totals else
                                   "unrecognized" if history.get("time_series") else "no readings")
            day = now.date().isoformat()
            if totals and dt.now(site.zone).date() == now.date():
                for din, wh in totals.items():
                    record = site.charge.get(din)
                    if not record or record["day"] != day:
                        record = site.charge[din] = {"day": day}
                    record["reported"] = wh
                store.async_delay_save(lambda: site.charge, 15)
            result["units"] = totals
        return result

    site.live = Telemetry(site, "live", 60, live)
    site.daily = Telemetry(site, "daily", 300, daily)
    async def initial_refresh():
        await site.live.async_refresh()
        await site.daily.async_refresh()

    site.config_entry.async_create_background_task(
        site.hass, initial_refresh(), "PowerHome first telemetry refresh"
    )
