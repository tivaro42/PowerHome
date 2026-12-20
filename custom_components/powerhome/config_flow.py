"""Sign in with Tesla, register a personal app and select the home site."""
import logging
import re

import aiohttp
import voluptuous as vol
from homeassistant.core import callback
from .options import LocalOptions
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import AbstractOAuth2FlowHandler

from . import DOMAIN
from .application_credentials import TOKEN
from .fleet import SERVERS, batteries


class PowerHomeFlow(AbstractOAuth2FlowHandler, domain=DOMAIN):
    DOMAIN = DOMAIN

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return LocalOptions()

    @property
    def logger(self):
        return logging.getLogger(__name__)

    async def async_step_reauth(self, entry_data):
        return self.async_show_form(step_id="reauth_confirm")

    async def async_step_reauth_confirm(self, user_input=None):
        return await super().async_step_user()

    async def async_oauth_create_entry(self, data):
        self.auth = data
        if self.source == "reauth":
            old = self._get_reauth_entry()
            try:
                sites = await self.products(old.data["region"])
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError):
                return self.async_abort(reason="cannot_connect")
            if old.data["energy_site"] not in sites:
                return self.async_abort(reason="wrong_site")
            return self.async_update_reload_and_abort(old, data_updates=data)
        return await self.async_step_register()

    async def products(self, region):
        session = async_get_clientsession(self.hass)
        async with session.get(
            SERVERS[region] + "/api/1/products",
            headers={"Authorization": "Bearer " + self.auth["token"]["access_token"]},
            allow_redirects=False, timeout=20,
        ) as response:
            response.raise_for_status()
            return batteries((await response.json())["response"])

    async def register(self, domain):
        session = async_get_clientsession(self.hass)
        server = SERVERS[self.region]
        async with session.post(TOKEN, data={
            "grant_type": "client_credentials", "scope": "openid",
            "client_id": self.flow_impl.client_id,
            "client_secret": self.flow_impl.client_secret,
            "audience": server,
        }, allow_redirects=False, timeout=20) as response:
            response.raise_for_status()
            token = (await response.json())["access_token"]
        async with session.post(
            server + "/api/1/partner_accounts", json={"domain": domain},
            headers={"Authorization": "Bearer " + token},
            allow_redirects=False, timeout=20,
        ) as response:
            response.raise_for_status()
            if not (await response.json()).get("response"):
                raise ValueError("Registration failed")

    async def async_step_register(self, user_input=None):
        errors = {}
        if user_input:
            self.region = user_input["region"]
            try:
                if domain := user_input.get("domain"):
                    await self.register(domain)
                self.sites = await self.products(self.region)
            except (aiohttp.ClientError, TimeoutError, KeyError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                if self.sites:
                    return await self.async_step_site()
                errors["base"] = "no_sites"
        return self.async_show_form(step_id="register", errors=errors, data_schema=vol.Schema({
            vol.Required("region"): vol.In({"na": "North America / Asia Pacific", "eu": "Europe / Middle East / Africa"}),
            vol.Optional("domain"): vol.Match(r"^(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}$"),
        }))

    async def async_step_site(self, user_input=None):
        if user_input:
            site = user_input["energy_site"]
            await self.async_set_unique_id("tesla_" + site)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=self.sites[site], data={**self.auth, "region": self.region, "energy_site": site}
            )
        return self.async_show_form(step_id="site", data_schema=vol.Schema({
            vol.Required("energy_site"): vol.In(self.sites)
        }))
