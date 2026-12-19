from homeassistant.components.select import SelectEntity
from .entity import Control
from .fleet import OPTIONS


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Setting(entry.runtime_data, k) for k in OPTIONS])


class Setting(Control, SelectEntity):
    @property
    def options(self):
        return OPTIONS[self.key]

    @property
    def current_option(self):
        return self.value

    async def async_select_option(self, option):
        await self.coordinator.write(self.key, option)
