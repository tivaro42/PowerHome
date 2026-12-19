"""Translate Tesla energy site settings into PowerHome controls."""
SERVERS = {r: f"https://fleet-api.prd.{r}.vn.cloud.tesla.com" for r in ("na", "eu")}
GRID = "disallow_charge_from_grid_with_solar_installed"
EXPORT = "customer_preferred_export_rule"
OPTIONS = {
    "export": ["never", "pv_only", "battery_ok"],
    "mode": ["self_consumption", "autonomous", "backup"],
}


def batteries(products):
    return {
        str(p["energy_site_id"]): p.get("site_name") or str(p["energy_site_id"])
        for p in products
        if p.get("resource_type") == "battery" and str(p.get("energy_site_id")).isdigit()
    }


def values(info):
    components = info.get("components") or {}
    blocked = components.get(GRID, False)
    export = components.get(EXPORT)
    if components.get("non_export_configured"):
        export = "never"
    return {
        "grid_charging": not blocked if isinstance(blocked, bool) and components else None,
        "export": export,
        "reserve": info.get("backup_reserve_percent"),
        "mode": info.get("default_real_mode"),
        "storm_watch": (info.get("user_settings") or {}).get("storm_mode_enabled"),
    }


def command(key, value):
    if key in OPTIONS and value not in OPTIONS[key]:
        raise ValueError("Unknown Tesla setting")
    if key == "reserve":
        if type(value) not in (int, float) or not 0 <= value <= 100 or int(value) != value:
            raise ValueError("Expected a whole percentage")
        return "backup", {"backup_reserve_percent": int(value)}
    if key == "mode":
        return "operation", {"default_real_mode": value}
    if key == "export":
        return "grid_import_export", {EXPORT: value}
    if type(value) is bool:
        if key == "grid_charging":
            return "grid_import_export", {GRID: not value}
        if key == "storm_watch":
            return "storm_mode", {"enabled": value}
    raise ValueError("Invalid switch setting")
