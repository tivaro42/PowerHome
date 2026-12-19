from homeassistant.components.switch import SwitchEntity
from .entity import Control


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Toggle(entry.runtime_data, k) for k in ("grid_charging", "storm_watch")])


class Toggle(Control, SwitchEntity):
    @property
    def is_on(self):
        return self.value

    async def async_turn_on(self, **kwargs):
        await self.coordinator.write(self.key, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.write(self.key, False)
