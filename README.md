# PowerHome · Powerwall controls for Home Assistant

PowerHome brings five Tesla Fleet controls into a single dashboard card and adds an action for changing multiple settings in automations. No vehicle, vehicle permissions, charger pairing or Teslemetry account is required.

## Setup

1. Configure [Home Assistant Tesla Fleet](https://www.home-assistant.io/integrations/tesla_fleet/) using its developer account and public key setup instructions. Authorize **Energy Product Information** and **Energy Product Settings**. Skip vehicle pairing. Check that your energy site appears under Tesla Fleet and enable the desired entities.
2. In HACS open the three-dot menu → Custom repositories. Add https://github.com/tivaro42/PowerHome as an Integration. Search for PowerHome, download it and restart Home Assistant.

   For manual installation, extract the repository ZIP. Copy the entire powerhome folder from custom_components into /config/custom_components/ so that /config/custom_components/powerhome/manifest.json exists. Restart Home Assistant.
3. Go to Settings → Devices & services → Add integration → PowerHome. Select your Tesla Fleet energy site. Repeat for additional sites.
4. In Developer Tools → Actions choose **PowerHome → Generate dashboard card**, select the same site and run it. Open Home Assistant notifications. Copy the YAML beginning with `type: entities` into Edit dashboard → Add card → Manual. Save. Generating the card makes no changes to your Powerwall.
5. Check the displayed settings against the Tesla app. The card operates Tesla Fleet entities directly. Changes take effect immediately. Regenerate the card after renaming entity IDs or enabling more controls.

| Control | What it does |
| --- | --- |
| Allow charging from grid | Gives Powerwall permission to charge from the grid. Timing depends on Tesla's control logic. |
| Allow export | Choose among available options such as solar only, solar and battery, or no export. Utility rules and virtual power plant enrollment can restrict this. |
| Backup reserve | Set the percentage held for outages. Lowering it can reduce outage protection. |
| Operation mode | Choose a mode offered by the site, such as Self-Powered or Time-Based Control. |
| Storm Watch | Enable or disable automatic preparation for severe weather. The separate Storm Watch active sensor reports an event in progress. |

## Automations

Use the action editor to select the site and include only fields you want to change. This example changes reserve and enables Storm Watch.

```yaml
action: powerhome.apply
data:
  site: "REPLACE_WITH_HOME_ASSISTANT_DEVICE_ID"
  reserve: 35
  storm_watch: true
```

Other optional keys are grid_charging (boolean), export and mode. For the last two, use the exact raw value in Developer Tools → States → corresponding select entity → options. The dashboard offers dropdowns directly. Site is the Home Assistant device ID, not Tesla's numeric energy site ID.

PowerHome's actions require administrator privileges. It checks requested values against current Home Assistant states before sending commands and skips unchanged settings. Commands run sequentially. If Tesla rejects a later command, earlier changes remain. Verify results in the Tesla app. Grid charging and export can affect your electricity bill.

If controls are missing, check Tesla Fleet permissions, enabled entities, site eligibility and Home Assistant version. Discovery uses Tesla Fleet translation keys, which may change across releases. PowerHome does not control the connected car or Wall Connector.

## Verification

Run python -m unittest with PyYAML installed for offline tests. Home Assistant installation and live Powerwall operation still need verification.
