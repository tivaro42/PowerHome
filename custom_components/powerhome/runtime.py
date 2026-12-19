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
                return values(await self.request("site_info"))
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
