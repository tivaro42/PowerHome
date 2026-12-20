<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/powerhome/brand/dark_logo.png">
  <img alt="PowerHome" src="custom_components/powerhome/brand/logo.png" width="410">
</picture>

# PowerHome · Personal Powerwall controls

PowerHome 2 signs in with Tesla directly through Home Assistant's application credentials. It uses Tesla's Fleet API without requiring the Tesla Fleet integration, a Tesla car, a subscription to PowerHome or a separate PowerHome server. Tesla developer terms and fees may apply. This is a personal integration in testing.

## Optional local network connections · 2.4 beta

PowerHome keeps the existing Tesla sign-in, entities and cloud controls. Local links are opt-in per site. **Cloud access is required for initial setup and startup.** History, tariffs, Storm Watch and unsupported settings continue to use Tesla. Local monitoring targets a 10-second interval alongside the one-minute Fleet poll. Slow responses can delay refreshes. A failed local device backs off for a minute while other devices keep updating.

### Before pairing

Use a trusted private network. Reserve each device’s IPv4 address in your router. PowerHome accepts private IPv4 addresses on 10/8, 172.16/12 or 192.168/16. Do not forward ports. The connector uses HTTP and the gateway library accepts self-signed HTTPS without certificate verification. Confirm the addresses yourself before entering credentials. A wrong gateway address can receive the device password before the identity check. Store Home Assistant backups securely. The local key and device password are in private Home Assistant storage, which is not an encrypted vault.

In HACS update PowerHome from main and restart Home Assistant. Go to **Settings → Devices & services → PowerHome → Configure** for the existing direct site.

### Wall Connector

1. Choose **Add or edit Wall Connector**. Enter the charger IP. Enable three-phase only for three-phase service. Leave it off for single or split phase.
2. Submit. The serial from the local version endpoint must match a connector on this Tesla site. If it fails, check that the device appears in PowerHome and is reachable from Home Assistant. Repeat for each charger.
3. Compare Vehicle connected (Cable connected), Contactor closed, Connector status, Session energy, Lifetime energy, current, frequency and voltage with the car and Tesla app. Temperatures and individual phase readings start disabled. Power is estimated from voltage and current. Daily energy and session energy cover different periods.

Gen 3 Wi-Fi devices with the local version, vitals and lifetime endpoints are the target. Universal models need compatible endpoints and a matching serial. No local charging commands are sent. **Remove local Wall Connector link** returns that charger to cloud monitoring.

### Powerwall 2 and 3

1. Choose **Pair or edit Powerwall**. Leave registration checked for a new link. PowerHome uses Home Assistant's version of the Python Tesla Fleet library without requiring a Tesla Fleet account entry. Builds without the Powerwall adapter cannot pair. Update Home Assistant if available. Do not manually replace its Python libraries.
2. Submitting requests a dedicated local access key from Tesla for this site. It is independent of the developer application's public key. Follow Tesla’s physical approval instructions for your equipment during the pairing window. See [Home Assistant's description of the same pairing procedure](https://www.home-assistant.io/integrations/teslemetry/#local-powerwall-control). If unsure or if the system is providing backup power, defer pairing and consult your installer. Do not open electrical equipment or operate breakers for this setup.
3. Enter the IP of the controller serving this site's gateway interface. For Powerwall 3 this may be the primary Powerwall itself. Use the last five characters of the device Wi-Fi password. A legacy Gateway 1 uses its full legacy customer password. Never use your Tesla account password here. PowerHome verifies the gateway identity and a signed read. If the window expires, restart registration.
4. Start with local writes unchecked. Check Percentage charged → source for Local and compare readings. To enable local writes later, edit the gateway with registration unchecked, enter its credentials and enable **Prefer local Powerwall commands**.
5. Backup reserve, operation mode, grid charging and export settings can use the gateway where supported. When no recent local reading is available the normal cloud route is used. An attempted local command that fails is never automatically replayed. Check Tesla's actual setting before retrying. Device and utility restrictions still apply.

One controller represents the site. Multi-Powerwall and expansion sites use aggregate readings. When stable unit IDs and component data are available, extra battery devices report pack energy and raw charge every five minutes. Raw charge includes the battery buffer and may differ from the site display. No fixed capacity or battery count is assumed.

**Remove local Powerwall link** forgets local credentials and restores cloud operation. It does not revoke an already registered public key on the Tesla side. Review authorized clients separately if decommissioning. Diagnostics expose local connection results without IPs, credentials or serials.

### Compatibility and testing

Local setup is experimental. It was exercised using simulated Home Assistant devices, the tesla-fleet-api 1.26.0 adapter and a sample Powerwall 3 with two expansions. The test supplied the adapter separately. Availability in an installed Home Assistant release depends on its packaged requirements. Real gateway pairing, firmware compatibility, Gen 3 and Universal hardware, multiple gateways and live commands still need field testing. Sites without a Powerwall are not yet selectable.

## Wall Connector charging status

**Charging status** uses the connector’s reported power. Home Assistant shows Charging at 100 W or more and Not charging below that threshold to filter out standby consumption. Invalid or missing power makes the sensor unavailable. Polling is once a minute. For automations use the device’s Charging status binary sensor and trigger on `off` → `on` or `on` → `off` to avoid treating lost telemetry as a stop.

**Vehicle** shows the VIN if supplied and Unidentified when the connector reports without one. **Cable connected** appears only if the connector reports an explicit connection flag. Zero power alone cannot distinguish a plugged-in car waiting to charge from an unplugged car.

## Monitoring

**Upgrade note** — Three standalone sensors from 2.1 are retired. Update any custom cards and automations using them. Percentage charged now carries `battery_capacity_kwh` and `energy_remaining_kwh` when available. Island status carries `grid_status`. The original five controls and other retained entity IDs are unchanged.

The site has 15 enabled monitoring entities, including the tariff calendars. The 16 disabled by default are generator power and 15 daily flow breakdowns for battery, consumer, grid, generator, grid services and solar. Each Wall Connector has four enabled readings plus cable status when supported. The first upgrade disables State code and Fault state code once. To enable optional readings, open Settings → Devices & services → Entities, filter by PowerHome and disabled status, and enable the desired entities. Later reloads preserve these choices.

Update PowerHome through HACS and restart Home Assistant. Keep your existing direct Tesla sign-in. Look under Settings → Devices & services → PowerHome → Devices. The generated controls card still contains only controls. Add readings to a dashboard from the device pages.

- **Powerwall** shows percentage charged, battery, load, grid and solar power, island status, and whether Storm Watch is currently active. The Storm Watch switch controls participation. The binary sensor shows an actual event.
- **Daily energy** includes battery charged and discharged, grid imports and exports, solar generation and home usage. Totals reset according to the installation's local day. Power uses kW and energy uses kWh.
- **Buy and sell calendars** show time-of-use periods when Tesla provides a V2 tariff schedule. A missing schedule leaves the corresponding calendar unavailable.
- **Wall Connector** devices appear automatically for connectors Tesla identifies by DIN on the selected site. Each has power, vehicle identifier, energy delivered today and diagnostic state and fault codes. A non-Tesla car may not report a VIN. A connector registered to a different energy site will not appear. Charging energy requires identifiable Wh readings from Tesla's charge history. Unsupported or missing readings appear unavailable.

Live readings refresh every minute. Settings and daily energy refresh every five minutes. Readings can lag behind Tesla's app. These polls use the existing energy permissions. Monitor Tesla API usage in your developer account.

## Set up once

1. Create an app in the [Tesla developer portal](https://developer.tesla.com/dashboard). Use **Authorization Code and Machine-to-Machine**, the HTTPS origin of a domain you control and the redirect URI `https://my.home-assistant.io/redirect/oauth` for a default Home Assistant installation. If My Home Assistant is disabled use your HTTPS Home Assistant URL followed by `/auth/external/callback`. Enable **Energy Product Information** and **Energy Product Settings**. Keep your client ID and secret private.
2. If registering a new app, create a key pair on a trusted computer in a private directory outside your web root and Git repository.

   ```sh
   umask 077
   openssl ecparam -name prime256v1 -genkey -noout -out private.pem
   openssl ec -in private.pem -pubout -out com.tesla.3p.public-key.pem
   ```

   Host **only the public PEM** at `https://YOUR-DOMAIN/.well-known/appspecific/com.tesla.3p.public-key.pem`. Check the URL returns the PEM without authentication. Keep the private key offline. PowerHome does not need it. For an existing registered app keep its existing key. [Tesla registration guide](https://developer.tesla.com/docs/fleet-api/getting-started/what-is-fleet-api).
3. In HACS → Custom repositories add https://github.com/tivaro42/PowerHome as an Integration, download PowerHome and restart Home Assistant.
4. In Settings → Devices & services → ⋮ → Application credentials add **PowerHome** with your client ID and secret. Protect Home Assistant storage and backups. Never paste credentials into issues or chat.
5. In Devices & services → Add integration → PowerHome sign in on Tesla's page and grant both energy permissions. Choose your Tesla account region and enter the hostname hosting the public key, without a path. PowerHome registers the app in that region. Omit the domain if already registered there. Choose the discovered Powerwall. China is unsupported.
6. Open the PowerHome device to check the controls against Tesla's app. PowerHome polls settings every five minutes. To generate a dashboard card run **PowerHome → Generate dashboard card** under Developer Tools → Actions. Copy the YAML from notifications into a Manual dashboard card.

### Upgrading from 1.x

Existing entries continue to use their Tesla Fleet entities. To switch, add a new PowerHome entry using the steps above. Verify controls and update your automations and dashboard to use the new device before removing the old PowerHome entry. Avoid running duplicate automations.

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

If controls are missing, check Tesla Fleet permissions, enabled entities, site eligibility and Home Assistant version. PowerHome does not control the connected car or Wall Connector.

## Verification

Run python -m unittest with PyYAML and aiohttp installed for offline tests. Home Assistant tests used simulated Tesla responses. Verify live readings and commands against the Tesla app.

### Reading sources

In Developer Tools → States, look at the source attributes on Percentage charged and Energy delivered. Live battery data takes priority over rated capacity. If Tesla omits remaining energy, PowerHome multiplies capacity by the charge percentage. Rated capacity can exceed actual usable capacity. If Tesla supplies neither site nor pack ratings, no capacity is assumed.

When the site supplies no recognized charge history for a connector, PowerHome estimates today's delivered energy from consecutive power samples. The first estimate appears after two readings. Monitoring starts with this version and skips gaps over 150 seconds, missing readings and restart gaps. It cannot reconstruct earlier charging that day. At local midnight the counter resets. A Tesla total takes precedence as soon as received and is retained for the day if subsequent history requests fail. The history_status attribute describes the latest site request. Do not use estimated totals for billing. Use Charging status for activity even when Vehicle shows Unidentified.

For troubleshooting, download PowerHome diagnostics from the integration menu. The integration reports battery data sources, connector count and a filtered summary of charging history field types. Review any file before sharing it.
