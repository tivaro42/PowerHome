"""Powerwall and Wall Connector telemetry."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .entity import connector_device
from .readings import DAILY, DETAILS, numeric, charge_reading, vehicle_label

LIVE = {
    "percentage_charged": ("Percentage charged", "%"),
    "battery_power": ("Battery power", "kW"),
    "grid_power": ("Grid power", "kW"),
    "load_power": ("Load power", "kW"),
    "solar_power": ("Solar power", "kW"),
    "island_status": ("Island status", None),
    "generator_power": ("Generator power", "kW"),
}
CHARGER = {
    "wall_connector_power": ("Power", "kW"),
    "vin": ("Vehicle", None),
    "wall_connector_state": ("State code", None),
    "wall_connector_fault_state": ("Fault state code", None),
    "delivered": ("Energy delivered", "kWh"),
}


LOCAL = {
    "session_energy_wh": ("Session energy", "kWh"),
    "energy_wh": ("Lifetime energy", "kWh"),
    "vehicle_current_a": ("Vehicle current", "A"),
    "grid_v": ("Grid voltage", "V"),
    "grid_hz": ("Grid frequency", "Hz"),
    "handle_temp_c": ("Handle temperature", "°C"),
    "mcu_temp_c": ("MCU temperature", "°C"),
    "pcba_temp_c": ("PCB temperature", "°C"),
    "evse_state": ("Connector status", None),
}
for phase in "ABC":
    LOCAL[f"voltage{phase}_v"] = (f"Phase {phase} voltage", "V")
    LOCAL[f"current{phase}_a"] = (f"Phase {phase} current", "A")

EVSE = {
    0: "Booting", 1: "Vehicle not connected", 2: "Vehicle connected",
    4: "Ready to charge", 6: "Negotiating", 7: "Error", 8: "Charging finished",
    9: "Waiting for car", 10: "Charging (reduced)", 11: "Charging",
}

DIAGNOSTICS = {"wall_connector_state", "wall_connector_fault_state"}
ICONS = {
    "battery_power": "home-battery",
    "total_battery_charge": "battery-arrow-up",
    "total_battery_discharge": "battery-arrow-down",
    "total_grid_energy_exported": "transmission-tower-export",
    "grid_energy_imported": "transmission-tower-import",
    "grid_power": "transmission-tower",
    "load_power": "power-plug",
    "total_home_usage": "home-lightning-bolt",
    "solar_power": "solar-power",
    "total_solar_generation": "solar-power-variant",
    "generator_power": "generator-stationary",
    "vin": "car-electric",
    "battery_energy_exported": "battery-arrow-down",
    "generator_energy_exported": "generator-stationary",
    "solar_energy_exported": "solar-power-variant",
    "grid_services_energy_exported": "transmission-tower-export",
    "grid_services_energy_imported": "transmission-tower-import",
}
for field in DETAILS:
    if "_from_" in field:
        ICONS[field] = {
            "solar": "solar-power", "grid": "transmission-tower-import",
            "generator": "generator-stationary",
            "battery": "home-battery" if field.startswith("consumer") else "battery-arrow-down",
        }[field.split("_from_")[1]]


async def async_setup_entry(hass, entry, async_add_entities):
    site = entry.runtime_data
    async_add_entities(
        [Reading(site, k, name, unit) for k, (name, unit) in LIVE.items()]
        + [Reading(site, k, name, "kWh") for k, (name, _) in DAILY.items()]
        + [Reading(site, k, name, "kWh") for k, name in DETAILS.items()]
    )
    if site.packs:
        from .packs import setup_packs
        setup_packs(site, entry, async_add_entities)
    known = set()

    @callback
    def add_connectors():
        new = site.dins - known
        if new:
            known.update(new)
            async_add_entities([
                Reading(site, key, name, unit, din)
                for din in sorted(new)
                for key, (name, unit) in (CHARGER | (LOCAL if din in site.chargers else {})).items()
            ])

    add_connectors()
    entry.async_on_unload(site.live.async_add_listener(add_connectors))


class Reading(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, site, key, name, unit, din=None):
        daily = key in DAILY or key in DETAILS or key == "delivered"
        super().__init__(site.daily if daily else site.live)
        self.site = site
        self.key, self.din = key, din
        self._attr_name = name
        parent = ("powerhome", site.site)
        device = f"{site.site}_wc_{din}" if din else site.site
        self._attr_unique_id = f"{device}_{key}"
        self._attr_device_info = {"identifiers": {parent}}
        if din:
            self._attr_device_info = connector_device(site, din)
        self._attr_entity_registry_enabled_default = (
            key not in DETAILS and key != "generator_power" and key not in DIAGNOSTICS
        )
        if key in LOCAL and (key.startswith(("voltage", "current")) or key.endswith("_temp_c")):
            self._attr_entity_registry_enabled_default = False
        if key in ICONS or din:
            self._attr_icon = "mdi:" + ICONS.get(key, "ev-station")
        if key == "island_status":
            self._attr_translation_key = "island_status"
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["on_grid", "off_grid", "off_grid_intentional",
                                  "off_grid_unintentional", "island_status_unknown"]
        if key in DIAGNOSTICS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if unit:
            self._attr_native_unit_of_measurement = unit
            self._attr_suggested_display_precision = 2
            self._attr_device_class = {
                "A": SensorDeviceClass.CURRENT, "V": SensorDeviceClass.VOLTAGE,
                "Hz": SensorDeviceClass.FREQUENCY, "°C": SensorDeviceClass.TEMPERATURE,
                "%": SensorDeviceClass.BATTERY, "kWh": SensorDeviceClass.ENERGY,
                "kW": SensorDeviceClass.POWER,
            }[unit]
            if key == "delivered":
                self._attr_state_class = SensorStateClass.TOTAL
            elif daily or key == "energy_wh":
                self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            elif unit != "kWh":
                self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.key == "delivered":
            self.async_on_remove(self.site.live.async_add_listener(self._handle_coordinator_update))

    @property
    def last_reset(self):
        if self.key != "delivered":
            return None
        from homeassistant.util import dt
        return dt.now(self.site.zone).replace(hour=0, minute=0, second=0, microsecond=0)

    @property
    def charge(self):
        from homeassistant.util import dt
        record = self.site.charge.get(self.din, {})
        if record.get("day") != dt.now(self.site.zone).date().isoformat():
            record = {}
        return charge_reading(record)

    @property
    def extra_state_attributes(self):
        if self.key == "delivered":
            return {"source": self.charge[1], "history_status": self.site.history_status}
        data = self.coordinator.data or {}
        if self.key == "wall_connector_power":
            local = data.get("units", {}).get(self.din, {}).get("local_power")
            return {"source": "Local calculation" if local else "Tesla cloud"}
        if self.key == "island_status":
            return {"grid_status": data.get("grid_status")}
        if self.key == "percentage_charged":
            attrs = {"source": "Local" if self.key in data.get("local_fields", []) else "Tesla cloud"}
            for key, label in (("total_pack_energy", "battery_capacity_kwh"),
                               ("energy_left", "energy_remaining_kwh")):
                if numeric(data.get(key)):
                    attrs[label] = data[key] / 1000
                    attrs[label + "_source"] = data.get("sources", {}).get(key)
            return attrs
        return None

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if self.din:
            data = data.get("units", {}).get(self.din)
            if self.key == "delivered":
                wh, _ = self.charge
                return wh / 1000 if numeric(wh) else None
        value = (data or {}).get(self.key)
        if self.key == "evse_state":
            return EVSE.get(value) if numeric(value) else None
        if self.key == "vin":
            return vehicle_label(data or {})
        if self.native_unit_of_measurement:
            if not numeric(value):
                return None
            return value / 1000 if self.native_unit_of_measurement in ("kWh", "kW") else value
        return value if isinstance(value, (str, int)) else None

    @property
    def available(self):
        return super().available and self.native_value is not None
