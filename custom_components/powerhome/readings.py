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
