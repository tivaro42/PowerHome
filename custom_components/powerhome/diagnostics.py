"""Field availability only. No account data, VINs, tokens or raw readings."""


async def async_get_config_entry_diagnostics(hass, entry):
    if "energy_site" not in entry.data:
        return {"connection": "legacy"}
    site = entry.runtime_data
    live = site.live.data or {}
    return {
        "connection": "direct",
        "gateway": site.local_status.get("gateway", "cloud"),
        "chargers": [site.local_status.get(d, "cloud") for d in sorted(site.dins)],
        "battery_sources": live.get("sources", {}),
        "connector_count": len(site.dins),
        "charge_history": site.history_status,
        "history_shape": getattr(site, "history_shape", {}),
    }
