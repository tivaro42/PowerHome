"""Normalize Fleet site telemetry without substituting zero for missing data."""
from datetime import datetime, timedelta
from math import isfinite

DAILY = {
    "total_battery_charge": ("Battery charged", "battery_energy_imported_from_"),
    "total_battery_discharge": ("Battery discharged", "battery_energy_exported"),
    "total_grid_energy_exported": ("Grid exported", "grid_energy_exported_from_"),
    "grid_energy_imported": ("Grid imported", "grid_energy_imported"),
    "total_home_usage": ("Home usage", "consumer_energy_imported_from_"),
    "total_solar_generation": ("Solar generated", "solar_energy_exported"),
}


# Raw daily flows are separate from the six summary readings.
DETAILS = {
    "battery_energy_exported": "Battery exported",
    "generator_energy_exported": "Generator exported",
    "grid_services_energy_exported": "Grid services exported",
    "grid_services_energy_imported": "Grid services imported",
    "solar_energy_exported": "Solar exported",
}
for target, direction, sources in (
    ("battery", "imported", ("generator", "grid", "solar")),
    ("consumer", "imported", ("battery", "generator", "grid", "solar")),
    ("grid", "exported", ("battery", "generator", "solar")),
):
    for source in sources:
        DETAILS[f"{target}_energy_{direction}_from_{source}"] = (
            f"{target.capitalize()} {direction} from {source}"
        )


def numeric(v):
    return type(v) in (int, float) and isfinite(v)


def connectors(data):
    return {str(c["din"]): c for c in data.get("wall_connectors") or []
            if isinstance(c, dict) and c.get("din")}


def today(data, now):
    for row in data.get("time_series") or []:
        if not isinstance(row, dict):
            continue
        if stamp := row.get("timestamp"):
            try:
                when = datetime.fromisoformat(stamp)
            except (TypeError, ValueError):
                continue
            if when.tzinfo:
                when = when.astimezone(now.tzinfo)
            if when.date() != now.date():
                continue
        yield row


def energy(data, now):
    totals = {}
    for row in today(data, now):
        for key in DETAILS:
            if numeric(row.get(key)):
                totals[key] = totals.get(key, 0) + row[key]
        for key, (_, fallback) in DAILY.items():
            value = row.get(key)
            if not numeric(value):
                parts = [v for k, v in row.items() if numeric(v) and
                         (k.startswith(fallback) if fallback.endswith("_") else k == fallback)]
                if not parts:
                    continue
                value = sum(parts)
            totals[key] = totals.get(key, 0) + value
    return totals


def delivered(data, now, dins):
    """Only attribute a site-wide charge reading when there is a single DIN."""
    totals = {}
    for row in today(data, now):
        for item in row.get("wall_connectors") or [row]:
            if not isinstance(item, dict):
                continue
            din = item.get("din") or item.get("wall_connector_din")
            if not din and len(dins) == 1:
                din = next(iter(dins))
            value = next((item[k] for k in ("wall_connector_energy", "energy_delivered",
                         "charge_energy", "energy_wh", "energy") if numeric(item.get(k))), None)
            if din in dins and value is not None:
                totals[din] = totals.get(din, 0) + value
    return totals


def tariff_events(tariff, start, end):
    """Expand Tesla time-of-use schedules in the installation time zone."""
    day = start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    while day < end:
        date = (day.month, day.day)
        for season, spec in (tariff.get("seasons") or {}).items():
            if not spec:
                continue
            first = (spec.get("fromMonth", 1), spec.get("fromDay", 1))
            last = (spec.get("toMonth", 12), spec.get("toDay", 31))
            active = first <= date <= last if first <= last else date >= first or date <= last
            if not active:
                continue
            charges = tariff.get("energy_charges") or {}
            rates = (charges.get(season) or charges.get("ALL") or {}).get("rates", {})
            for label, group in (spec.get("tou_periods") or {}).items():
                for period in group.get("periods") or []:
                    a = period.get("fromDayOfWeek", 0)
                    b = period.get("toDayOfWeek", 0)
                    if (day.weekday() - a) % 7 > (b - a) % 7:
                        continue
                    begin, finish = [
                        day + timedelta(hours=period.get(prefix + "Hour", 0),
                                        minutes=period.get(prefix + "Minute", 0))
                        for prefix in ("from", "to")
                    ]
                    if finish <= begin:
                        finish += timedelta(days=1)
                    if finish > start and begin < end:
                        yield begin, finish, label, rates.get(label, rates.get("ALL"))
        day += timedelta(days=1)


def battery_readings(live, info):
    """Prefer live Wh, then use Tesla's rated site capacity in Wh."""
    result = {}
    sources = {}
    capacity = live.get("total_pack_energy")
    if numeric(capacity) and capacity > 0:
        sources["total_pack_energy"] = "Tesla live"
    else:
        capacity = info.get("nameplate_energy")
        if not numeric(capacity) or capacity <= 0:
            batteries = (info.get("components") or {}).get("batteries") or []
            if (batteries and info.get("battery_count", len(batteries)) == len(batteries)
                    and all(isinstance(b, dict) and numeric(b.get("nameplate_energy"))
                            and b["nameplate_energy"] > 0 for b in batteries)):
                capacity = sum(b["nameplate_energy"] for b in batteries)
            else:
                capacity = None
        if capacity:
            sources["total_pack_energy"] = "Tesla rated capacity"
    result["total_pack_energy"] = capacity
    remaining = live.get("energy_left")
    percent = live.get("percentage_charged")
    if numeric(remaining):
        sources["energy_left"] = "Tesla live"
    elif capacity and numeric(percent) and 0 <= percent <= 100:
        remaining = capacity * percent / 100
        sources["energy_left"] = "Estimated from charge and " + sources["total_pack_energy"]
    else:
        remaining = None
    result["energy_left"] = remaining
    result["sources"] = sources
    return result


def sample_charge(records, units, now):
    """Integrate short intervals between consecutive power samples, in Wh."""
    day = now.date().isoformat()
    for din in list(records):
        if records[din]["day"] != day:
            del records[din]
        elif din not in units:
            records[din].pop("watts", None)
    for din, unit in units.items():
        watts = unit.get("wall_connector_power")
        rec = records.setdefault(din, {"day": day})
        previous = rec.pop("watts", None)
        if not numeric(watts) or watts < 0:
            continue
        elapsed = now.timestamp() - rec.get("time", now.timestamp())
        if previous is not None and 0 < elapsed <= 150:
            rec["wh"] = rec.get("wh", 0) + (previous + watts) * elapsed / 7200
        rec.update(time=now.timestamp(), watts=watts)


def charge_reading(record):
    if "reported" in record:
        return record["reported"], "Tesla charge history"
    if "wh" in record:
        return record["wh"], "Estimated from observed power today"
    return None, "Waiting for power samples"


def history_shape(data):
    """Summarize expected field types and count unknown keys without exposing IDs."""
    allowed = {
        "time_series", "timestamp", "wall_connectors", "wall_connector_din", "din",
        "wall_connector_energy", "energy_delivered", "charge_energy", "energy_wh",
        "energy", "charges", "sessions", "energy_used", "energy_added",
        "charge_energy_added", "wall_connector_power", "power", "value",
        "charge", "energy_imported", "energy_charged", "total_energy", "data",
    }

    def describe(item, depth):
        if depth and isinstance(item, list):
            return {"count": len(item), "first": describe(item[0], depth - 1) if item else None}
        if depth and isinstance(item, dict):
            return {"other_fields": len(item.keys() - allowed),
                    **{k: describe(v, depth - 1) for k, v in item.items() if k in allowed}}
        return type(item).__name__

    return describe(data, 5)


def charging(unit):
    """Ignore standby consumption, preserving unknown power as unavailable."""
    watts = unit.get("wall_connector_power")
    return watts >= 100 if numeric(watts) and watts >= 0 else None


def cable_connected(unit):
    """Only accept an explicit connector-level boolean."""
    for field in ("cable_connected", "vehicle_connected", "plugged_in"):
        if isinstance(value := unit.get(field), bool):
            return value
    return None


def vehicle_label(unit):
    vin = unit.get("vin")
    if isinstance(vin, str) and vin.strip():
        return vin.strip()
    return "Unidentified" if unit else None
