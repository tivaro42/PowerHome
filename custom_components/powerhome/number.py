from homeassistant.components.number import NumberEntity
from .entity import Control


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Reserve(entry.runtime_data, "reserve")])


class Reserve(Control, NumberEntity):
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"

    @property
    def native_value(self):
        return self.value

    async def async_set_native_value(self, value):
        await self.coordinator.write(self.key, value)
