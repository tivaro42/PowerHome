from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Storm(entry.runtime_data)])


class Storm(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Storm watch active"
    _attr_icon = "mdi:weather-hurricane"

    def __init__(self, site):
        super().__init__(site.live)
        self._attr_unique_id = site.site + "_storm_active"
        self._attr_device_info = {"identifiers": {("powerhome", site.site)}}

    @property
    def is_on(self):
        return (self.coordinator.data or {}).get("storm_mode_active")

    @property
    def available(self):
        return super().available and self.is_on is not None
