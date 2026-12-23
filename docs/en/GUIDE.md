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

All data is synthetic. Extended views use simulated API responses for optional modules. The Android calls preview is the WebView rendered in Chrome. The first-launch dialog was captured in the Android 16 emulator.

[![Demo](../assets/demo.png)](../assets/demo.png)

| [Radio history](../assets/connection.png) | [Dashboard and recovery](../assets/overview.png) |
| --- | --- |
| ![LTE and 5G](../assets/connection.png) | ![Monitoring overview](../assets/overview.png) |
| [Web phone](../assets/telephone.png) | [Containers](../assets/docker.png) |
| ![Web phone](../assets/telephone.png) | ![Containers](../assets/docker.png) |

| Android calls | First launch |
| --- | --- |
| <img src="../assets/android.png" width="300" alt="WebView call list"> | <img src="../assets/setup.png" width="300" alt="Server domain"> |
