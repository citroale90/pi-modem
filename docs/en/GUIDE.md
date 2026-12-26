# Install pi-modem

[Project](../../README.en.md) · [Android](../../android/README.md) · [Italiano](../it/GUIDA.md)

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

Engine socket access grants extensive host privileges. With Podman set both `PDM_UI_SOCKET` and `PDM_SOCKET` to the correct socket. For temperature sensors set `PDM_THERMAL=/sys/class/thermal`. To return to the demo, set installed add-ons to `0` and remove optional dashboard paths. Live and demo radio history use separate volumes.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Use [the local proxy](http://127.0.0.1:8899/telefono/) on the Pi or [configure private HTTPS](../../android/README.md) for Android and other clients. The dashboard listens on port 8900. The proxy also forwards `/telefono/`. Match `PDM_HOST` to the DNS name configured on the phone.

## 3. Customize and troubleshoot

Keep `COMPOSE_PROFILES=pdm-managed`. Leave unused [services](../../README.en.md#choose-a-deployment) blank. Set a service to `1` to run it and `0` to stop it. Clearing an existing setting can leave its container running. Use `docker compose up -d` after each change. `docker compose config --services` also lists zero-scale services. `docker compose ps` shows running containers.

Use [catalog settings](../../README.en.md#customize-the-service-list) for names, probes and permissions. Start with `PDM_ACTIONS=false`, `PDM_AUTOHEAL=false` and `PDM_HEAL_ACTIONS=false`. For an optional custom Caddy build use [the build override](../../modem-services/examples/override.caddy-build.yaml). Standard deployments including private TLS use the single main Compose file.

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
- **Upload** stays uncapped with `SQM_UP_MODE=full` even during calls. `SQM_DOWN_MODE=responsive` adjusts download when latency rises. A raw speed test temporarily suspends CAKE and uses mobile data. Turn CAKE off in the dashboard before removing the extension. History persists in the `healing_state` volume.

### Android app 1.7.0

[Motion preview](../assets/android-motion.mp4) · WebView previews rendered in Chrome with sample contacts and messages.

| [Calls](../assets/android.png) | [Contacts](../assets/android-book.png) |
| :---: | :---: |
| <a href="../assets/android.png"><img src="../assets/android.png" width="300" alt="Calls"></a> | <a href="../assets/android-book.png"><img src="../assets/android-book.png" width="300" alt="Contacts"></a> |
| [Android SMS](../assets/android-sms.png) | [Dial pad](../assets/android-keys.png) |
| <a href="../assets/android-sms.png"><img src="../assets/android-sms.png" width="300" alt="Android SMS"></a> | <a href="../assets/android-keys.png"><img src="../assets/android-keys.png" width="300" alt="Dial pad"></a> |

| SMS thread | Dark theme |
| :---: | :---: |
| <a href="../assets/android-thread.png"><img src="../assets/android-thread.png" width="300" alt="SMS thread"></a> | <a href="../assets/android-dark.png"><img src="../assets/android-dark.png" width="300" alt="Dark theme"></a> |
