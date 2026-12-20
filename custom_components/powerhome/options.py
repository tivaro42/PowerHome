"""Optional local devices for an already configured Tesla site."""
import asyncio

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from . import pairing
from .lan import Charger, address


class LocalOptions(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if "energy_site" not in self.config_entry.data:
            return self.async_abort(reason="legacy")
        self.settings = dict(self.config_entry.options)
        self.site = self.config_entry.runtime_data
        choices = ["charger", "gateway"]
        if self.settings.get("chargers"):
            choices.append("remove_charger")
        if self.settings.get("gateway"):
            choices.append("remove_gateway")
        return self.async_show_menu(step_id="init", menu_options=choices)

    def save(self):
        return self.async_create_entry(title="", data=self.settings)

    async def async_step_charger(self, user_input=None):
        errors = {}
        if user_input:
            try:
                charger = Charger(async_get_clientsession(self.hass), user_input["host"],
                                  user_input["three_phase"])
                din, _ = await charger.poll(self.site.dins)
            except Exception:
                errors["base"] = "charger"
            else:
                self.settings["chargers"] = {**self.settings.get("chargers", {}),
                    din: {"host": charger.host, "three_phase": charger.three_phase}}
                return self.save()
        return self.async_show_form(step_id="charger", errors=errors, data_schema=vol.Schema({
            vol.Required("host"): str, vol.Required("three_phase", default=False): bool,
        }))

    async def async_step_gateway(self, user_input=None):
        errors = {}
        if user_input:
            try:
                if user_input["register"]:
                    await pairing.register(self.site)
                else:
                    if not await pairing.storage(self.hass, self.config_entry).async_load():
                        raise ValueError
                    await pairing.library(self.hass)
            except (ImportError, AttributeError):
                errors["base"] = "library"
            except Exception:
                errors["base"] = "registration"
            else:
                return await self.async_step_verify()
        return self.async_show_form(step_id="gateway", errors=errors, data_schema=vol.Schema({
            vol.Required("register", default=not bool(self.settings.get("gateway"))): bool,
        }))

    async def async_step_verify(self, user_input=None):
        errors = {}
        if user_input:
            try:
                host = address(user_input["host"])
                store = pairing.storage(self.hass, self.config_entry)
                secrets = await store.async_load()
                module, *_ = await pairing.library(self.hass)
                password = user_input["password"]
                secrets["password"] = (password if module.is_legacy_gateway(self.site.info)
                                       else password[-5:])
                gateway = await pairing.gateway(self.site, host, secrets)
                async with asyncio.timeout(18):
                    await gateway.poll()
                    await gateway.adapter.local_config()
            except Exception:
                errors["base"] = "gateway"
            else:
                await store.async_save(secrets)
                self.settings.update(gateway=host, local_writes=user_input["local_writes"])
                return self.save()
        return self.async_show_form(step_id="verify", errors=errors, data_schema=vol.Schema({
            vol.Required("host", default=self.settings.get("gateway", "")): str,
            vol.Required("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Required("local_writes", default=self.settings.get("local_writes", False)): bool,
        }))

    async def async_step_remove_charger(self, user_input=None):
        chargers = dict(self.settings["chargers"])
        if user_input:
            del chargers[user_input["charger"]]
            self.settings["chargers"] = chargers
            return self.save()
        return self.async_show_form(step_id="remove_charger", data_schema=vol.Schema({
            vol.Required("charger"): vol.In({k: v["host"] for k, v in chargers.items()})
        }))

    async def async_step_remove_gateway(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="remove_gateway", data_schema=vol.Schema({}))
        self.settings.pop("gateway", None)
        self.settings.pop("local_writes", None)
        await pairing.storage(self.hass, self.config_entry).async_remove()
        return self.save()
