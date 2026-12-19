"""Powerwall controls exposed by Home Assistant Tesla Fleet."""

FIELDS = {
    "grid_charging": ("switch", "components_disallow_charge_from_grid_with_solar_installed", "Allow charging from grid"),
    "export": ("select", "components_customer_preferred_export_rule", "Allow export"),
    "reserve": ("number", "backup_reserve_percent", "Backup reserve"),
    "mode": ("select", "default_real_mode", "Operation mode"),
    "storm_watch": ("switch", "user_settings_storm_mode_enabled", "Storm Watch"),
}


def discover(entries):
    result = {}
    for entry in entries:
        if entry.platform not in ("tesla_fleet", "powerhome") or entry.disabled_by is not None:
            continue
        for field, (domain, key, _) in FIELDS.items():
            if entry.domain == domain and entry.translation_key == key:
                if field in result:
                    raise ValueError(f"Multiple entities for {field}")
                result[field] = entry.entity_id
    return result


def card(entities):
    lines = ["type: entities", "title: PowerHome", "show_header_toggle: false", "entities:"]
    for field, (_, _, label) in FIELDS.items():
        if field in entities:
            lines.extend([f"  - entity: {entities[field]}", f"    name: {label}"])
    return "\n".join(lines)


def plan(entities, settings, read):
    """Validate the whole request before issuing the first command."""
    if not settings:
        raise ValueError("Select at least one setting")
    commands = []
    for field, value in settings.items():
        entity = entities.get(field)
        state = read(entity) if entity else None
        if not state or state.state in ("unknown", "unavailable"):
            raise ValueError(f"{field} unavailable")
        domain = FIELDS[field][0]
        data = {"entity_id": entity}
        if domain == "switch":
            if type(value) is not bool:
                raise ValueError(f"{field} requires true or false")
            desired = "on" if value else "off"
            action = "turn_" + desired
        elif domain == "number":
            attrs = state.attributes
            if (type(value) not in (float, int) or not 0 <= value <= 100
                    or not float(value).is_integer()
                    or not attrs.get("min", 0) <= value <= attrs.get("max", 100)):
                raise ValueError("Reserve must be a whole percentage within site limits")
            desired = value
            action = "set_value"
            data["value"] = value
        else:
            options = state.attributes.get("options", [])
            if value not in options:
                raise ValueError(f"{field} must be one of {options}")
            desired = value
            action = "select_option"
            data["option"] = value
        current = float(state.state) if domain == "number" else state.state
        if current != desired:
            commands.append((domain, action, data))
    return commands
