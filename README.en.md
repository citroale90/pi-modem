# pi-modem

[Italian guide and service reference](README.md) · [Android](android/README.en.md) · [GPL v3](LICENSE)

A container-based Raspberry Pi dashboard for the **SIMCom SIM8200 M44A**. It combines LTE/5G measurements, radio history, SMS, WebRTC calls, optional service monitoring and an Android client. Voice relies on the modem’s USB layout, firmware, QMI, ADB and audio interfaces. Changing the APN or device path does not add support for another voice modem.

**[RT kernel `7.3.10wifi-rt`](hardware/kernel/README.md#english)** · [Full source, image and modules](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt) for Raspberry Pi 5.

**[Open the interactive demo](https://citroale90.github.io/pi-modem/)** · [Run locally](#try-it)

The browser demo opens in English. Use **EN / IT** beside the theme switch to change language. Explore all eight tabs, try a simulated speed test, inspect a CrowdSec source, stop a sample container or answer a simulated call. Actions and sample messages stay in this tab. The demo has no access to the modem, mobile network or microphone. Reload to reset the simulation. The language, theme and simulated antenna measurements stay in the browser.

[Open Reliability](https://citroale90.github.io/pi-modem/?lang=en&view=reliability) to compare latency during calls with idle latency. In **Radio and latency**, switch from 24 hours to 7 days to see the p95 appear as the sample count grows. **Watchdog Duo and services** also shows ClamAV and ntfy permission checks.

Compare B7, B3 and multiband with n78 in the [adaptive selection demo](https://citroale90.github.io/pi-modem/?lang=en&view=connection). The [band selection guide](modem-services/ops/README.en.md#adaptive-band-selection) explains how rates and latency are weighted and when the supervisor rolls back.

Open [Reliability](https://citroale90.github.io/pi-modem/?lang=en&view=reliability) to compare the four receivers under load and follow a disconnection through recovery. The demo uses simulated data.

<a href="docs/assets/overview.png">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dashboard-dark.png">
    <img src="docs/assets/dashboard.png" alt="Pi Modem with LTE and 5G signal, speed and security">
  </picture>
</a>

[Installation guide](docs/en/GUIDE.md) · [Screenshots](docs/en/GUIDE.md#screenshots) · [Web phone](docs/assets/telephone.png) · [Mobile](docs/assets/mobile.png) · [Android](docs/assets/android.png)

[Reliability and Watchdog Duo](modem-services/ops/README.en.md) · [Desktop](docs/assets/reliability-en.png) · [Mobile](docs/assets/reliability-mobile-en.png)

**Android 1.9.2** · [Ringtone, proximity and diagnostics](docs/en/GUIDE.md#android-app-192) · [Motion preview](docs/assets/android-motion.mp4) · [Dark theme](docs/assets/android-dark.png) · [Messages](docs/assets/android-thread.png)

**Dashboard 3.23.3** · [Changes and upgrade](docs/en/GUIDE.md#dashboard-3233) · [Release 3.23.3](https://github.com/citroale90/pi-modem/releases/tag/v3.23.3) · [Bands and MIMO](docs/assets/connection.png) · [CAKE and latency](docs/assets/quality.png) · [CPU load](docs/assets/rx.png). Advanced controls require explicit activation as described in the [guide](docs/en/GUIDE.md#radio-and-bandwidth).

Compare [local SSH and VPN in the demo](https://citroale90.github.io/pi-modem/?lang=en&view=connection). With [optional LAN detection](modem-services/ops/README.en.md#local-ssh-during-measurements), local SSH can let a measurement in progress finish. New tests and band changes still wait.

**Connection** shows 5G session quality, serving cell history and a comparison of the five minutes on each side of an observed IPv4 interruption.

[WAN status and traffic control](docs/en/GUIDE.md#wan-status-and-traffic-control) · The example uses CAKE to adjust upload only. The [autorate fix](docs/en/GUIDE.md#cake-and-rate-history) keeps shaping active as the rate history grows.

## Hardware setup

In this build, the Raspberry Pi 5 sits at the base of the stack. Brass standoffs separate the boards and coaxial cables connect the modem to the antennas on the top plate.

<p align="center">
  <a href="docs/assets/pi-modem-setup.webp"><img src="docs/assets/pi-modem-setup.webp" width="48%" alt="Pi Modem assembly with adjustable antennas"></a>
  <a href="docs/assets/pi-modem-detail.webp"><img src="docs/assets/pi-modem-detail.webp" width="48%" alt="Front view of the boards, standoffs and coaxial cables"></a>
</p>

**[3D files and assembly guide](hardware/3d/README.en.md)** · [4 antennas with ANT0–ANT3 labels](hardware/3d/plates/placca_5g_ant0_ant3.stl) · [5 antennas without labels](hardware/3d/plates/placca_antenne_5g.stl)

The collection includes the Raspberry Pi 5 base, coaxial cable clips and R3.1 adjustable shelf with an [illustrated guide and A4 template](hardware/3d/shelf-r3.1/Assembly-R3.1.pdf).

## Try it

To run the demo locally, follow these steps.

Use Linux, Git and Docker with a recent Compose plugin. The local demo ([screenshot](docs/assets/demo.png)) builds inside a container and needs internet access on first use. Tested with Compose 5.8.1 on ARM64 using Podman’s compatible API.

Use Compose **5.8.1** to match CI. In testing, version 2.38.2 required credentials even for disabled services. Upgrade the plugin before configuring additional modules if this happens.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
test -e .env || (umask 077 && cp .env.example .env)
docker compose config -q
docker compose up -d
docker compose ps
```

Open [the dashboard](http://127.0.0.1:8900) or [forward the port over SSH](docs/en/GUIDE.md#remote-access). Radio, host and network data are simulated. The demo has its own volume and no access to the modem, real SMS or engine socket. An existing `.env` keeps its settings.

## Choose a deployment

[One Compose file](modem-services/docker-compose.yml) contains all 20 services. Edit the existing lines in [.env](modem-services/.env.example) and run **`docker compose up -d`**. Keep `COMPOSE_PROFILES=pdm-managed` unchanged.

| Setting | Meaning |
| --- | --- |
| `TERMIX=` | Unused. Skips image downloads and builds. |
| `TERMIX=1` | Run this service. |
| `TERMIX=0` | Stop and remove the container while retaining its persistent volumes. |

Use **`0` to stop an existing service**. Clearing its value leaves a running container unmanaged. Keep credentials and dependencies for configured modules at zero, as Compose can still validate their settings and resolve images. `MODEM_UI` defaults to 1. To preview changes and apply them, run the following commands.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Changing the selection can recreate the dashboard and supervisor so they read the same active catalog. Check the plan carefully before stopping networking or any service your access depends on. Back up files held only inside containers.

| Switches | Requirements |
| --- | --- |
| `MODEM_UI` | Demo by default. Set `PDM_DBUS` to the system bus for live monitoring. |
| `SMS`, `TELEPHONE`, `CADDY` | QMI device, voice-ready modem and a proxy for `/telefono/`. Included proxy defaults to loopback. |
| `SELF_HEALING`, `AUTOHEAL` | Set `PDM_SOCKET` for the engine. Recovery actions and Autoheal labels are separate opt-ins. |
| `CROWDSEC`, `FIREWALL` | [Web and firewall protection](modem-services/crowdsec/README.en.md) with separate identities. Caddy includes the module by default. Filtering is enabled per site. |
| `ROUTER`, `DDNS` | DHCP and NAT need a dedicated LAN, IPv4 forwarding, configured gateway and explicit confirmation. DDNS uses `local/ddns.json`. |
| `AUTHENTIK`, `AUTHENTIK_DATABASE`, `AUTHENTIK_WORKER` | The database and worker follow Authentik by default. Set distinct database and application secrets. |
| `NETBIRD`, `NETBIRD_DASHBOARD` | The dashboard follows the server. Provide `local/netbird.yaml`, OIDC and DNS. |
| `NETBIRD_RELAY`, `NETBIRD_PROXY` | Configure addresses, credentials and `cert.pem` and `key.pem` under `local/relay` and `local/sharing`. Review UDP port exposure. |
| `VAULTWARDEN`, `TERMIX`, `MOONLIGHT` | Independent applications. Review authentication and port bindings. |

The dashboard has no built-in authentication. Restrict it to a trusted LAN or VPN. The voice container needs USB device access. The engine socket grants administrative control of the host. Review all mounts before enabling services.

## Customize the service list

To limit engine access, enable the optional [per-service socket filter](modem-services/ops/README.en.md#socket-filter). It uses the existing registry and separate Unix sockets. The base configuration stays unchanged. The following direct connection grants extensive privileges.

[Caddy init](modem-services/ops/README.en.md#caddy-and-init) · [Podman syslog filter](modem-services/ops/README.en.md#podman-and-syslog)

Set `PDM_UI_SOCKET` to enable the container view. Rename managed containers in `.env`, for example `PDM_NAME_TERMIX=terminal`. The dashboard and supervisor share the names defined in `x-catalog`. To customize probes, permissions or labels, copy [the catalog](modem-services/config/services.env) to `local/services.env`, set `PDM_SERVICES_FILE=./local/services.env` and increment `PDM_CATALOG_REV` after edits. Keep the file readable and free of secrets. To observe an external service add a row like this one.

```dotenv
SVC_MEDIA=media-server|view,external,diag|healthy|media|Media|home
```

Fields are container name, permissions, probe, check ID, title and group. Use `running` for a process check, `healthy` for a native health check or `off` to disable the probe. For a managed service the name from Compose takes precedence. A protocol change may require an adapter change.

Recovery, manual commands, Autoheal and SMS removal each have their own opt-in. The portable deployment leaves host reboot and radio recovery disabled. The network monitor uses configurable external IP services. Keep credentials, keys, DNS, access rules, OIDC, certificates and persistent data outside Git. See [examples](modem-services/examples) for templates and [the installation guide](docs/en/GUIDE.md) for migration.

## Android and tests

Use a private HTTPS hostname with a trusted certificate on port 443. Set `PDM_HOST` to the bare lowercase DNS name and set `TELEPHONE=1` and `SMS=1`. Set the local dialing prefix with `PDM_PREFIX`. The optional STUN service uses the same hostname and `PDM_STUN_PORT`. From the repository root run `./android/build.sh` with JDK 17, Android SDK 36, Build Tools 35.0.0, OpenSSL and zip. Store the generated signing key and password securely. From version 1.4.0, use **Impostazioni → Dominio del server** to change the DNS name on the phone. Build with `PDM_HOST=localhost ./android/build.sh` to prompt at first launch. Changing servers requires opting in again to notifications and contact sync.

With Python 3.11+, PyYAML and awk, run the following from `modem-services`. Use `python3 -B -m unittest discover -s tests` for offline configuration tests. Hardware voice, provider integration and private routing require checks on your installation.

To test both interfaces with simulated data, install Playwright and Chrome and run `node android/tests/matrix.cjs` and `node modem-services/tests/dashboard.cjs` with Node.js. The dashboard check covers demo, full and partial configurations.

## Security monitoring

See [CrowdSec and self-healing](modem-services/crowdsec/README.en.md) for optional automatic recovery, rule updates, alerts and the read-only dashboard in Android 1.9.2 and on the web.

[Local checks, scheduled scans and delivery monitoring](modem-services/ops/README.en.md#local-checks) are optional. Keep permissions and destinations in the private `local/` directory.
