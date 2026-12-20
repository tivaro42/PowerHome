from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity


from .entity import connector_device
from .readings import cable_connected, charging


async def async_setup_entry(hass, entry, async_add_entities):
    site = entry.runtime_data
    async_add_entities([Storm(site)])
    known = set()

    @callback
    def discover():
        units = (site.live.data or {}).get("units", {})
        new = []
        for din in sorted(site.dins):
            for key in ("charging_status", "cable_connected", "contactor_closed"):
                if (din, key) in known:
                    continue
                if key == "contactor_closed" and din not in site.chargers:
                    continue
                if key == "cable_connected" and cable_connected(units.get(din, {})) is None:
                    continue
                new.append(ConnectorStatus(site, din, key))
                known.add((din, key))
        if new:
            async_add_entities(new)

    discover()
    entry.async_on_unload(site.live.async_add_listener(discover))


class ConnectorStatus(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True

    def __init__(self, site, din, key):
        super().__init__(site.live)
        self.din = din
        self._attr_device_info = connector_device(site, din)
        self._attr_unique_id = f"{site.site}_wc_{din}_{key}"
        if key == "charging_status":
            self._attr_name = "Charging status"
            self._attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
            self._read = charging
        elif key == "contactor_closed":
            self._attr_name = "Contactor closed"
            self._read = lambda unit: unit.get("contactor_closed")
        else:
            self._attr_name = "Cable connected"
            self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
            self._read = cable_connected

    @property
    def is_on(self):
        unit = (self.coordinator.data or {}).get("units", {}).get(self.din, {})
        return self._read(unit)

    @property
    def available(self):
        return super().available and self.is_on is not None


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
