# Install pi-modem

[Project](../../README.en.md) · [Android](../../android/README.en.md) · [Italiano](../it/GUIDA.md)

**[RT kernel `7.3.10wifi-rt`](../../hardware/kernel/README.md#english)** · [Full source, image and modules](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt) for Raspberry Pi 5.The demo does not require this kernel.

## 1. Start the dashboard

Use a 64-bit Linux host with Git, Docker and a recent Compose plugin. Check `docker info` and `docker compose version`. The first build needs internet access. You can run this project without installing Python or a helper on the host.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
test -e .env || (umask 077 && cp .env.example .env)
docker compose config -q
docker compose up -d
docker compose ps
```

A fresh installation starts only `modem-ui`. The copy step preserves any existing `.env`. For an upgrade, check the migration section first. Open [the local dashboard](http://127.0.0.1:8900) and check [healthz](http://127.0.0.1:8900/healthz). The demo simulates radio, network and host data.

## Remote access

If SSH forwarding is allowed, replace the example account with your Pi login and leave the command running on your computer.

```sh
ssh -N -L 127.0.0.1:18900:127.0.0.1:8900 user@pi.example.org
```

Open [the forwarded port](http://127.0.0.1:18900). Where forwarding is disabled, use a browser on the Pi or a private HTTPS reverse proxy with access controls. The dashboard has no built-in authentication. Keep it off the public internet.

## 2. Connect the modem

Prepare the drivers, ModemManager, D-Bus, SIM and working mobile connection first. Check `ip link`, `mmcli -L` and `ls /dev/cdc-wdm*`. Edit existing lines in `.env`, uncommenting the paths you need. For live monitoring set `MODEM_UI=1` and `PDM_DBUS`. This example also enables SMS, voice, the local proxy, container management and monitoring.

```dotenv
MODEM_UI=1
PDM_DBUS=/run/dbus/system_bus_socket
PDM_WWAN=wwan0
PDM_QMI=/dev/cdc-wdm0
SMS=1
TELEPHONE=1
CADDY=1
PDM_UI_SOCKET=/var/run/docker.sock
SELF_HEALING=1
PDM_ACTIONS=false
PDM_HEAL_ACTIONS=false
```

For [separate sockets](../../modem-services/ops/README.en.md#socket-filter), omit the direct `PDM_UI_SOCKET` bind and set up the filter before recreating services. Keep the other Compose files already in use.

Engine socket access grants extensive host privileges. With Podman set both `PDM_UI_SOCKET` and `PDM_SOCKET` to the correct socket. For temperature sensors set `PDM_THERMAL=/sys/class/thermal`. To return to the demo, set installed add-ons to `0` and remove optional dashboard paths. Live and demo radio history use separate volumes.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Use [the local proxy](http://127.0.0.1:8899/telefono/) on the Pi or [configure private HTTPS](../../android/README.en.md) for Android and other clients. The dashboard listens on port 8900. The proxy also forwards `/telefono/`. Match `PDM_HOST` to the DNS name configured on the phone.

## Dashboard 3.23.3

This update affects the host. `start_system.sh` checks the configured files, RPS mask and effective USB IRQ affinity. If they match, it skips file writes and service starts. If applying changes fails, the script attempts to restore the previous files.

When upgrading from 3.23.2, keep your `.env` and update `start_system.sh` and `services/self-healing/docker/scripts/lib-rps.sh` together. From `modem-services`, run `bash start_system.sh --check` to inspect the current settings. If Pi Modem manages RPS and IRQ affinity, follow the [host setup instructions](../../modem-services/ops/README.en.md#modem-rps-and-irq) to update the installed copy too.

## Dashboard 3.23.2

Under **Connection → Adaptive band selection**, a recognized local SSH session can let an automatic measurement finish. New tests and band changes still wait for the session to close. A call, simultaneous remote access or stale readings stop the test.

This option is off by default. See [SSH setup and verification](../../modem-services/ops/README.en.md#local-ssh-during-measurements) and compare paths in the [Connection demo](https://citroale90.github.io/pi-modem/?lang=en&view=connection). To upgrade from 3.23.1, keep your private `.env`, merge the two LAN entries in the SQM overlay and update both `self-healing` and `modem-ui` when the line is idle. The dashboard and CAKE may pause briefly. Trial limits and measurement history stay unchanged.

## Dashboard 3.23.1

- **Diagnostics** shows the active USB IRQ and effective CPU alongside RPS when available. Run [host setup](../../modem-services/ops/README.en.md#modem-rps-and-irq) to reapply steering at boot and on USB reconnection.
- **Connection** retains the last interrupted test’s time, profile and reason across band rollback. Comparisons use complete measurements only.

- **Connection** shows the measurements behind band selection and explains holds. Adaptive selection and paired tests are optional. If enabled, the training week allows up to two pairs a day for seven days, then returns to one. Tests use data and may change the IP address.
- **CAKE** shows whether the download controller revised a stale peak after four stable readings with high delay. The upload controller is unchanged.
- **Reliability** combines network events in the history and separates outages from address changes. **Security** separates the CrowdSec overview from upcoming expirations.

To upgrade, save configuration, databases and images, compare local settings with the [release options](../../modem-services/.env.example) and follow the [operations guide](../../modem-services/ops/README.md) when the link is idle. Check events and CAKE operation. Keep backups for rollback. The optional RT kernel is installed separately.

## Dashboard 3.22.0

Open **Connection → Session quality**. With SQM enabled, the supervisor reuses both probes, WAN counters and 5G readings from the dashboard. Monitoring uses the existing local socket and requires no new settings, ports or containers.

- **Collecting samples** means fresh data is missing or the 15-minute window is filling. A new session, call or sampling gap restarts collection.
- **Watch** indicates low 5G quality or a critical window. Each five-minute window needs at least nine samples, including five with traffic below 2 Mbps in both directions and two valid probes. The median of the lower ping must reach both 90 ms and three times the usual value, with median 5G SINR at or below −2 dB.
- **Persistent degradation** requires three consecutive critical windows, at least two reference hours with typical ping at or below 50 ms and an observed download peak of at least 5 Mbps but below 60% of the best hourly P95 for the same profile in the last 24 hours. The indication may persist for three minutes while signal quality stays low. Observed traffic depends on demand. Compare speeds on the same server when the line is quiet.

**Reconnections and performance** compares up to ten IPv4 interruptions. It shows median idle ping, available signal-to-noise readings and peak download traffic. It excludes calls, separates adjacent gaps and requires three idle samples for ping and five samples for signal and peak. A public IP change alone does not establish a reconnection. These comparisons cannot establish causation.

**Cell and frequency history** shows the last twelve intervals with serving cell IDs, PCI, bands, channels and reference frequencies when available. Some modems report the NR channel without PCI or band. Cell data can reveal approximate location. The local reliability database retains it for up to 30 days. Avoid sharing live exports or screenshots. The demo uses fictional values.

The new check is passive. It never initiates speed tests, forces IP renewal or changes CAKE limits. Outage recovery remains separate. Optional latency-based band fallback also requires recent confirmation from the dashboard that the line is free. Back up data and images and [rebuild only the affected enabled services](../../modem-services/ops/README.en.md#selective-rebuilds) while idle, first `self-healing`, then `modem-ui`. Check the signal and first history row. To roll back, restore the previous scripts and images in reverse order. Older versions ignore the added table.

## Dashboard 3.21.0

**Reliability** breaks down loaded latency by download, upload and simultaneous traffic. It counts samples over 100 ms and shows memory use, the last export and a separate restore check. Software recovery and the external witness have independent indicators. **Security** shows the last successful CrowdSec Hub update and the next eligible attempt.

Before upgrading, save Compose, local files, images and persistent data. Compare the resolved configuration with the previous one. When the line is idle, update only affected services that are enabled, one at a time, using [selective rebuilds](../../modem-services/ops/README.en.md#selective-rebuilds). Verify the service list, connectivity, CAKE and the next scheduled supervision cycle. To roll back, restore mounted files, overrides and any previous socket filter along with the saved images before restarting only the changed components. [Backup checks](../../modem-services/ops/README.en.md#checking-a-backup) are optional.

## Dashboard 3.20.0

The **Connection** tab shows phase, live rates, samples and loaded latency. Starting a test requires the Ookla CLI, a live modem and actions enabled. A speed test uses mobile data only when explicitly started. Visible tabs poll an active test every 350 ms. Hiding a tab pauses polling. Closing it does not cancel the running test.

Use `GET /api/history?since=<ts>` with the last timestamp returned by history. Replace local history when `reset: true`. Omitting `since` returns the complete window. `GET /api/self-healing?compact=true` omits logs and returns at most six events. The overview reuses successful reads for three seconds, container lists for less than a second. Actions invalidate these caches. Only fingerprinted scripts and styles use private browser caching. HTML, features and API data use no-store.

### USB reconnects

Keep `PDM_QMI` for a fixed device. The dashboard checks ModemManager's port against `PDM_WWAN`, the `qmi_wwan` driver, sysfs and character device numbers. An ambiguous device clears radio samples and blocks SMS sending. IMS reads pause during calls and when state is stale. After a partial multipart failure, check which segments were sent before retrying.

For Linux hotplug with a changing port number, use the host QMI proxy, `PDM_DBUS` and host networking. Leave `PDM_QMI` unset and put this line in `.env`.

```dotenv
COMPOSE_FILE=docker-compose.yml:compose.qmi.yml
```

This overlay affects `modem-ui` and the optional `sms-service`. It needs device cgroup rules and private tmpfs `/dev`. Startup temporarily uses `MKNOD` and `SETPCAP` to prepare the standard 16 cdc-wdm nodes (major 180, minors 176–191), then drops all capabilities before starting the service. Never mount host `/dev`. If unsupported, remove the overlay, restore the fixed device and recreate the affected services. The hardware recovery policy in self-healing keeps its explicitly selected control port to avoid resetting another device.

### Optional supervision

- With management and D-Bus enabled, set `PDM_CROWDSEC_UNIT` and `PDM_FIREWALL_UNIT` to full `.service` names for read-only `ActiveState` checks. Leave blank for plain Compose.
- With DDNS and self-healing enabled, `PDM_DDNS_STATUS=ddns_data` mounts the updater data volume read-only. Its private configuration remains a separate mount exclusive to the updater. Use `PDM_DDNS_OWNERS=@,gateway` for A records tracking the same address. Exclude CNAMEs. Missing or duplicate records return an unknown state.
- With `ROUTER=1` the local health check verifies dnsmasq, the LAN address, the DHCP UDP port and the DNS UDP port when enabled. `PDM_DHCP_RETRIES` allows 0–3 dnsmasq restarts per container lifetime, default 0. Each retry rechecks the LAN, routes and forwarding. Stopping the container cancels retries.
- For NetBird add `compose.oidc.yml` to wait for the local identity provider on normal `--config` startup. Set `PDM_OIDC_ISSUER` to an HTTPS issuer on the standard port. `PDM_OIDC_WAIT` accepts 0–60 seconds and defaults to 40. The image must supply Bash, timeout, OpenSSL and `/go/bin/netbird-server`. When the wait expires NetBird starts and still performs its own authentication checks. Combine overlays in one `COMPOSE_FILE` entry separated by `:` on Linux.
- On the supported audio platform, the phone service checks internal PCM routes. After a reset, recognized off states trigger one attempt to re-enable and verify them. Unknown output stops the procedure.

### Upgrade and validation

Keep a private copy of the previous revision, configuration and persistent data. Compare `.env.example` with your existing `.env`. Check `docker compose config -q` and `docker compose --dry-run up -d`. On Podman, verify overlay support with your configured Compose provider. Rebuild only affected active services, for example `docker compose up -d --build --no-deps modem-ui`. Schedule changes to the gateway, voice and VPN separately if remote access depends on them.

Check `docker compose ps`, `/healthz`, the connection panel and diagnostic events. To roll back, restore the previous revision, images and options, then recreate the same services without deleting volumes. See the [selective update and rollback procedure](../../modem-services/ops/README.md) for supported services.

## 3. Customize and troubleshoot

Keep `COMPOSE_PROFILES=pdm-managed`. Leave unused [services](../../README.en.md#choose-a-deployment) blank. Set a service to `1` to run it and `0` to stop it. Clearing an existing setting can leave its container running. Use `docker compose up -d` after each change. `docker compose config --services` also lists zero-scale services. `docker compose ps` shows running containers.

Use [catalog settings](../../README.en.md#customize-the-service-list) for names, probes and permissions. Start with `PDM_ACTIONS=false`, `PDM_AUTOHEAL=false` and `PDM_HEAL_ACTIONS=false`. The main Compose file builds Caddy with CrowdSec included. The previous override is redundant. On upgrades run `docker compose build caddy`, review the plan and recreate the proxy during maintenance. See the [CrowdSec guide](../../modem-services/crowdsec/README.en.md) for per-site filtering and recovery.

## Migration

Back up `.env`, `local/` and persistent data privately. Move existing credentials, ports and paths into the new template and select each previously enabled service. Replace the old profile list with `COMPOSE_PROFILES=pdm-managed`. For voice set `TELEPHONE=1`, `CADDY=1` and `PDM_DBUS`. For recovery set `SELF_HEALING=1` and optionally `AUTOHEAL=1`. Move custom names to `PDM_NAME_*`, and set `PDM_SERVICES_FILE` for a custom catalog. To keep a reviewed local override on Linux use `COMPOSE_FILE=docker-compose.yml:local/override.yaml`.

Keep the existing project and volume names. Review the dry run and rebuild local images with `docker compose up -d --build` during maintenance. Review any external boot units. This project installs no host services.

| Symptom | Check |
| --- | --- |
| Build fails | Check engine connectivity and retry `docker compose build modem-ui`. |
| Dashboard unavailable | Inspect `docker compose ps`, `docker compose logs --tail 50 modem-ui`, port and SSH tunnel. |
| Missing tab | Check the service switch and `PDM_UI_SOCKET` for management, security or recovery. |
| Catalog error | Make the non-secret service catalog and `config/catalog.awk` readable to the containers. Increment `PDM_CATALOG_REV` after edits. |
| Phone cannot connect | Verify DNS, VPN, certificates, the app domain and `/telefono/` routing. |

`docker compose down` stops the project and keeps named volumes. Keep your configuration, signing keys and backups private. The full output of `docker compose config` can contain credentials.

## Screenshots

All data is synthetic. The default demo shows three sections. The other views show optional modules with simulated responses. Select an image to open it at full resolution.

[![First launch in demo mode](../assets/demo.png)](../assets/demo.png)

### Web dashboard

[Light mode](../assets/dashboard.png) · [Dark mode](../assets/dashboard-dark.png)

| [Full dashboard](../assets/overview.png) | [Bands and MIMO](../assets/connection.png) |
| :---: | :---: |
| [![Full dashboard](../assets/overview.png)](../assets/overview.png) | [![Bands and MIMO](../assets/connection.png)](../assets/connection.png) |
| [Containers](../assets/docker.png) | [Security](../assets/security.png) |
| [![Containers](../assets/docker.png)](../assets/docker.png) | [![Security](../assets/security.png)](../assets/security.png) |
| [SMS](../assets/sms.png) | [Web phone](../assets/telephone.png) |
| [![SMS](../assets/sms.png)](../assets/sms.png) | [![Web phone](../assets/telephone.png)](../assets/telephone.png) |

[![Network and voice diagnostics](../assets/diagnostics.png)](../assets/diagnostics.png)

### Mobile dashboard and first launch

The web dashboard is shown at 390 px in dark mode. The server dialog was captured in the Android 16 emulator.

| [Mobile dashboard](../assets/mobile.png) | [First launch](../assets/setup.png) |
| :---: | :---: |
| <a href="../assets/mobile.png"><img src="../assets/mobile.png" width="300" alt="Mobile dashboard"></a> | <a href="../assets/setup.png"><img src="../assets/setup.png" width="300" alt="First launch"></a> |

### Radio and bandwidth

[Mobile connection](../assets/connection-mobile.png) · [Mobile CAKE](../assets/quality-mobile.png) · [CPU load](../assets/rx.png)

[![Bandwidth control and delay under load](../assets/quality.png)](../assets/quality.png)

These screenshots use sample data. The demo keeps controls off and does not read the host network.

- **Connection** separates allowed bands and active carriers. Four RX readings indicate signal strength. Valid 5G blocks determine the layer count. Angle comparisons stay in the browser and generate no test traffic.
- **MIMO diagnostics** requires a compatible ARMv7 SDXPRAIRIE module, a live modem, the voice service with its USB bridge already running and the QMI port paired with the active interface. Set `PDM_MIMO=1` only if you already allow `PDM_ACTIONS=true`. Monitoring uses a temporary SHA-256 verified reader. It stops when the tab is hidden and respects calls and reserved windows. Check `PDM_QMI` before recreating the service if the mapped port changes.
- **Reception** displays system-wide CPU use. RPS identifies the cores selected for flow processing. Automatic band selection stays inactive without local qualification and host recovery prerequisites. The repository ships no trial approvals.
- **CAKE** is optional. With live and management access and `SELF_HEALING=1`, set `COMPOSE_FILE=docker-compose.yml:compose.sqm.yml` in `.env` only on a dedicated host with CAKE, IFB, mirred and no competing WWAN queue manager. The extension gives self-healing host networking, NET_ADMIN and NET_RAW. The panel uses a private socket. Check `docker compose config -q` first and keep the same .env file on upgrades.

### WAN status and traffic control

In **Connessione → Interfacce di rete**, a QMI driver can report `UNKNOWN` while the WAN is active. The dashboard shows **Attiva** when it sees `UP`, `LOWER_UP`, a carrier, a global-scope IPv4 address and the first default IPv4 route on the WAN. Private carrier addresses can meet this condition. The check covers the local path. Internet reachability requires an independent check.

| Dashboard label | What to check |
| --- | --- |
| Disattivata / Senza portante | Administrative state and modem link |
| Senza IPv4 / Senza rotta | Data session, assigned address and IPv4 routing table |
| Secondaria | The first default route uses another interface |
| In attesa / Da verificare | Transitional state or incomplete evidence |

`GET /api/network` preserves `state` and adds `flags`, `carrier` and `wan_status` on the live WAN. Drop counters are cumulative. Compare two snapshots to see whether they increase. This card sends no pings.

#### Mobile network profile

Check the CAKE requirements above. Edit existing keys in `modem-services/.env`. Preserve the order of any additional Compose files. The following example uses only the standard project files on Linux.

```dotenv
COMPOSE_PROFILES=pdm-managed
COMPOSE_FILE=docker-compose.yml:compose.sqm.yml
SELF_HEALING=1
SQM_ENABLED=1
SQM_DOWN_MODE=full
SQM_UP_MODE=autorate
SQM_DELAY_MS=25
SQM_HOLD_SECONDS=2
SQM_RETAIN_PCT=94
SQM_CUT_PCT=10
SQM_PRIORITY=1
SQM_SSH_PORT=22
SQM_RELAY_PORT=18084
SQM_DEGRADE=0
WWAN_BAND_POLICY=off
SQM_TRIALS=off
```

[Adaptive band selection](../../modem-services/ops/README.en.md#adaptive-band-selection) compares download, upload and loaded latency. It works independently of the CAKE `adaptive` mode. The [demo](https://citroale90.github.io/pi-modem/?lang=en&view=connection) shows a comparison using simulated data.

Set `SQM_DOWN_MODE=autorate` to shape downloads only when queuing persists. After enabling adaptive selection, choose `SQM_TRIALS=pair` to compare two profiles on the same server. The normal limit is one pair per 24 hours on a quiet line. A pair can use about 700 MB, briefly interrupt service or change the IP. If the score gain does not exceed 15%, the modem restores the previous profile as soon as the line is clear. With `off`, history and manual measurements remain available.

For an optional [training week](../../modem-services/ops/README.en.md#training-week), also set `SQM_LEARN_FROM` to the first local date in `YYYY-MM-DD` format. This allows up to two pairs per 24 hours in the 09:00–10:00 and 21:00–22:00 slots, at least eight hours apart. The normal limit returns automatically on day eight.

- **full** leaves the selected direction uncapped even during calls. Egress CAKE still isolates flows. Download in this mode needs no IFB.
- **autorate** starts uncapped. Each direction requires significant traffic, at least three samples and two consecutive delay readings above target on both probes. Calls and detected interactive sessions lower the target by 10%. The reference uses the peak of the last 20 seconds. During the first 12 seconds it also considers recent hourly observations for the same radio profile when available. The 94% setting applies to the observed reference. Mobile throughput can still fall below this value. Two idle samples or three incomplete measurements under load remove the cap. A reconnect or a return from a raw speed test resets the controller.

  When capacity falls during a shaped download, the old peak may leave the limit above the available rate. Once per intervention, the controller can use a lower peak after four consecutive readings spanning at least three seconds. Both probes must exceed three times the configured extra delay. Upload must be light and download must stay above the minimum and at or below 85% of the current limit. The highest of the four speeds must be within 20% of the lowest. The controller applies the configured margin to that recent peak. Connection shows when this adjustment is in use. No additional speed tests or band changes are required.

- **adaptive** uses `MIN`, `BASE` and `MAX`. **responsive** is download-only. Existing installations with no mode keys keep the Compose defaults of `responsive` download and `full` upload. Set both to `full` to avoid shaping in both directions.
- **Priority**. Small interactive IPv4 and IPv6 packets with no DSCP marking can receive higher priority on egress. Excess traffic continues in the regular class. Check the self-healing logs for missing `flower`, `police` or `skbedit` support or disable filters with `SQM_PRIORITY=0`. Set the SSH and local TCP relay ports to match the deployment. The relay port identifies an open session without treating every HTTPS connection as remote access.
- **Measurements**. The dashboard shows current limits and actual traffic separately. A raw speed test temporarily suspends CAKE and consumes mobile data. Compare throughput and loaded latency on the same server. History lives in the `healing_state` volume.

#### CAKE and rate history

Under load, `autorate` could revert to standard queues when it treated text histogram keys as speeds. The fix weights each speed range by its sample count to estimate the 95th percentile. A single spike cannot set the cap.

Each direction uses hourly buckets for the current radio profile that started less than two hours ago, contain at least 12 samples and are free of the partial-data flag. The dashboard still displays the original peaks. Keep the existing history and settings.

From `modem-services`, replay the failure with synthetic samples and run the regression tests without generating network traffic.

```sh
python3 -B -m unittest discover -s services/self-healing/tests -p 'test_autorate*.py'
```

#### Updating and reverting

Keep `.env`, local overrides, the project name and volumes. Record the current commit before updating. Review the plan before rebuilding affected services during a maintenance window.

```sh
git rev-parse HEAD
git pull --ff-only
docker compose config -q
docker compose build --pull self-healing modem-ui
docker compose up -d --no-deps self-healing modem-ui
docker compose ps
docker compose logs --tail 50 self-healing
```

Check the Connection tab and `tc -s qdisc show dev wwan0` using your actual interface name. To remove the extension, first turn CAKE off in the dashboard with authorized actions, check that its queues are gone, remove `compose.sqm.yml` from `COMPOSE_FILE` and recreate both services. To revert, use a clean checkout of the recorded commit, restore the matching private `.env` and rebuild with the same project name.

#### Hardware-specific options

- The standard profile leaves `WWAN_RPS_MODE` and `WWAN_USB_IRQ_CPU` set to `unmanaged`. After changing either option run `sudo bash start_system.sh` in `modem-services` on the Linux host with systemd and udev. Container permissions stay unchanged. On a four-core Pi with a single QMI queue, `all` distributes flows and `WWAN_USB_IRQ_CPU=2` requests core 2 for the modem’s single xHCI interrupt. Shared controllers and ambiguous vectors are skipped. To return a managed IRQ to its default affinity, select `default` with RPS still on `all`, then use `off` to clear the managed RPS mask.
- From `modem-services`, run `bash start_system.sh --check` for a read-only status check. Setup uses the self-healing RPS library and your `.env` settings. Matching files, mask and effective affinity skip the service start. If the kernel loses these settings, rerun `sudo bash start_system.sh` to reapply them while preserving manual overrides. Only changes to the unit or the udev rule trigger the respective reload.
- For an existing router with a dedicated `br0` and one RTL8156 port `eth1`, `PDM_LAN_RTL8156=1` selects 8 KiB GSO on both devices only when starting from recognized settings. The optional `fq` queue requires 6.18 PREEMPT_RT and compatible original queues. The service expects an existing bridge. Rebuild `eth-server` too if used. Disabling the option prevents reapplication. Kernel settings persist until network restoration or a host reboot.

#### Isolated check

To test all four mode combinations in a disposable container, build the self-healing image first. Run from `modem-services` on Linux with CAKE and IFB available. Keep networking isolated and the source mount read-only. The test creates a dummy WAN and simulates measurements.

```sh
docker run --rm --pull=never --network=none --read-only --cap-add=NET_ADMIN \
  --tmpfs /var/lib/self-healing --tmpfs /run/pi-sqm \
  -v "$PWD/services/self-healing:/review:ro" -e PDM_ISOLATED_TEST=1 \
  --entrypoint python3 localhost/pi-modem-recovery:local -IB /review/tests/isolated-sqm.py
```

### Android app 1.9.2

Version 1.9.2 (code 192) requires Android 12 or later. To distribute it, [build and sign the APK](../../android/README.en.md#build-and-install) with the key from the installed version, set `PDM_APK` and recreate `modem-ui`. GitHub hosts the source code. The app downloads its update from your configured server.

On the phone, open **Avvisi → Controlla aggiornamenti** and confirm installation. If alerts are disabled, use **Rubrica → Aggiornamenti**. Menu labels in the app are in Italian.

**Avvisi → Prova suoneria · 8 secondi** uses the same notification channel and delivery method as incoming calls. The listening service keeps its own silent notification. Android controls volume, vibration and Do Not Disturb. The test respects the Pi’s quiet hours.

With the earpiece selected, bring the phone near your face. If the sensor reports proximity while the display stays on, the app darkens its own window and blocks touches after 350 ms. Move the phone away or long-press the shield to restore controls. The app rechecks the sensor after display configuration changes. The fallback needs proximity events.

**Avvisi → Diagnostica chiamate** shows the last incoming alert, local call and ringtone test. Each summary replaces the previous one of its kind on the device. It excludes contacts, phone numbers and audio. “Notifica inviata” means the app submitted the request to Android. Check actual playback on the phone.

[Motion preview](../assets/android-motion.mp4) · WebView previews rendered in Chrome with sample contacts and messages.

| [Calls](../assets/android.png) | [Contacts](../assets/android-book.png) |
| :---: | :---: |
| <a href="../assets/android.png"><img src="../assets/android.png" width="300" alt="Calls"></a> | <a href="../assets/android-book.png"><img src="../assets/android-book.png" width="300" alt="Contacts"></a> |
| [Android SMS](../assets/android-sms.png) | [Dial pad](../assets/android-keys.png) |
| <a href="../assets/android-sms.png"><img src="../assets/android-sms.png" width="300" alt="Android SMS"></a> | <a href="../assets/android-keys.png"><img src="../assets/android-keys.png" width="300" alt="Dial pad"></a> |

| SMS thread | Dark theme |
| :---: | :---: |
| <a href="../assets/android-thread.png"><img src="../assets/android-thread.png" width="300" alt="SMS thread"></a> | <a href="../assets/android-dark.png"><img src="../assets/android-dark.png" width="300" alt="Dark theme"></a> |

## Security monitoring

See [CrowdSec and self-healing](../../modem-services/crowdsec/README.en.md) for optional automatic recovery, rule updates, alerts and the read-only dashboard in Android 1.9.2 and on the web.

## Reliability

[Local probes, Watchdog Duo, history and selective updates](../../modem-services/ops/README.en.md)

In the [interactive preview](https://citroale90.github.io/pi-modem/?lang=en&view=reliability), expand **Radio and latency**. The 24-hour view has six samples for calls under load, with a median of 37 ms. Switch to seven days to see 42 samples and a p95 of 67 ms. These figures are simulated. A live installation requires active SQM and a verified call state. Older samples still count towards WAN availability.

[Local checks](../../modem-services/ops/README.en.md#local-checks) report scan freshness, publishing permissions and the age of queued deliveries. When upgrading, back up configuration and volumes, rebuild the panel and update the timer if installed. Enable optional features individually.

[Desktop](../assets/reliability-en.png) · [Mobile](../assets/reliability-mobile-en.png)
