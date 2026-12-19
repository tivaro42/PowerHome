"""Read-only time-of-use calendars from the Tesla site tariff."""
from datetime import timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt

from .readings import tariff_events


async def async_setup_entry(hass, entry, async_add_entities):
    site = entry.runtime_data
    async_add_entities([Tariff(site, side) for side in ("buy", "sell")])


class Tariff(CoordinatorEntity, CalendarEntity):
    _attr_has_entity_name = True

    def __init__(self, site, side):
        super().__init__(site)
        self.side = side
        self._attr_name = side.capitalize() + " tariff"
        self._attr_unique_id = f"{site.site}_{side}_tariff"
        self._attr_device_info = {"identifiers": {("powerhome", site.site)}}

    @property
    def tariff(self):
        content = self.coordinator.info.get("tariff_content_v2") or {}
        return content if self.side == "buy" else content.get("sell_tariff") or {}

    @property
    def available(self):
        return super().available and bool(self.tariff.get("seasons"))

    def events(self, start, end):
        zone = self.coordinator.zone
        periods = tariff_events(self.tariff, start.astimezone(zone), end.astimezone(zone))
        return [CalendarEvent(start=a, end=b, summary=name.replace("_", " ").title(),
                              description=f"Rate per kWh — {price}" if price is not None else None)
                for a, b, name, price in sorted(periods, key=lambda p: p[0])]

    @property
    def event(self):
        now = dt.now(self.coordinator.zone)
        return next(iter(self.events(now, now + timedelta(days=2))), None)

    async def async_get_events(self, hass, start_date, end_date):
        return self.events(start_date, end_date)
