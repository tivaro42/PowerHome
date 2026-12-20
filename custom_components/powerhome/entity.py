"""Shared site device and availability."""
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .controls import FIELDS


class Control(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key):
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = coordinator.site + "_" + key
        self._attr_translation_key = FIELDS[key][1]
        self._attr_name = FIELDS[key][2]
        self._attr_device_info = {
            "identifiers": {("powerhome", coordinator.site)},
            "manufacturer": "Tesla", "model": "Powerwall",
            "name": coordinator.config_entry.title,
        }

    @property
    def available(self):
        return super().available and self.coordinator.data.get(self.key) is not None

    @property
    def value(self):
        return self.coordinator.data.get(self.key)


def connector_device(site, din):
    return {
        "identifiers": {("powerhome", f"{site.site}_wc_{din}")},
        "via_device": ("powerhome", site.site),
        "manufacturer": "Tesla", "model": "Wall Connector",
        "serial_number": din.rsplit("-", 1)[-1],
        "name": "Wall Connector" if len(site.dins) == 1 else f"Wall Connector {din[-5:]}",
    }
