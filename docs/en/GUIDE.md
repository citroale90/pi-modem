# Install pi-modem

[Project](../../README.en.md) · [Android](../../android/README.md) · [Italiano](../it/GUIDA.md)

## 1. Start the dashboard

Use a 64-bit Linux host with Git, Docker with Compose JSON support, POSIX sh, `awk` and Python 3.8 or newer. The first build needs internet access to download images and packages. No modem, SIM, domain or third-party account is required for the demo.

```sh
docker info
docker compose version
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
./stack init
./stack config
./stack list
./stack up
./stack ps
```

On a clean checkout, `list` should show only `modem-ui`. The demo simulates the radio, host and network. Check [healthz](http://127.0.0.1:8900/healthz) for `"ok":true`, then open [the dashboard](http://127.0.0.1:8900). Use the optional `./stack doctor` check before starting containers.

`init` keeps an existing `.env`. To ignore a previous profile selection, append `demo` to each command starting with `config`. Avoid overlapping deployments. All persistent project processes run in containers.

## Remote access

If SSH forwarding is allowed, replace the example account with your Pi login and leave the command running on your computer.

```sh
ssh -N -L 127.0.0.1:18900:127.0.0.1:8900 user@pi.example.org
```

Open [the forwarded port](http://127.0.0.1:18900). Where forwarding is disabled, use a browser on the Pi or a private HTTPS reverse proxy with access controls. The dashboard has no built-in authentication. Keep it off the public internet.

## 2. Connect the modem

Run `./stack down` with the previous profile selection before switching deployments. This keeps named volumes. Prepare the host drivers, ModemManager, D-Bus and working data connection. Check `ip link`, `mmcli -L` and `ls /dev/cdc-wdm*` on the Pi. Set `PDM_WWAN`, `PDM_QMI` and `TZ` in `.env`.

| Goal | `COMPOSE_PROFILES` | Check before starting |
| --- | --- | --- |
| Radio measurements | `modem` | Active modem connection and system bus |
| SMS | `modem,sms` | QMI device |
| Calls and SMS | `voice,sms` | Voice-ready SIM8200 M44A, ADB, audio, private HTTPS |
| Add monitoring | `voice,sms,recovery` | Container socket and service catalog |

```sh
./stack list
./stack catalog
./stack config
./stack doctor
./stack up
```

Use [the local proxy](http://127.0.0.1:8899/telefono/) for voice on the Pi. For Android, use a trusted certificate on port 443 with the same DNS name as `PDM_HOST`. Route `/telefono/*` to loopback port 5000 after removing the prefix and other traffic to loopback port 8900. Preserve the Host header and WebSocket upgrade. See the [Caddyfile](../../modem-services/examples/Caddyfile) and [TLS mounts](../../modem-services/examples/override.tls.yaml).

## 3. Customize and troubleshoot

The [single manifest](../../modem-services/docker-compose.yml) defines all 20 services. Set `COMPOSE_PROFILES` in `.env`. The helper reads the legacy `PDM_PROFILES` if the new key is absent. Use `demo` for the default deployment. For example, set `COMPOSE_PROFILES=modem,sms,voice,recovery,terminal`. Remove `,terminal` to stop Termix. A group can still enable an individual service. Choose `termix` alone to run it without the dashboard.

```sh
docker compose config --services
./stack list
./stack plan
./stack apply
./stack ps
```

Check access before disabling routing, VPN or firewall services. The plan shows changes to the selection. Applying updates may also recreate a container whose settings changed. Hosts using systemd supervision must align boot policies separately. The portable deployment does not install host units.

Launch through `./stack` to pass selected dashboard mounts from `x-pdm-ui` in memory, including D-Bus, QMI, the engine socket, SMS storage and the APK. Python is used for local management. Long-running processes remain containerized.


- Copy the [catalog](../../modem-services/config/services.env) to `local/services.env` to adjust container names, probes and actions. Files in `.runtime/` are regenerated on `up`. For active profiles, merge overrides into `local/override.yaml`. The default demo ignores this file. The proxy uses Caddy Alpine unless you opt into [the custom build](../../modem-services/examples/override.caddy-build.yaml).
- The engine socket gives extensive access to the host. Keep `PDM_ACTIONS`, `PDM_AUTOHEAL` and `PDM_HEAL_ACTIONS` disabled while reviewing the probes. The full stack includes DHCP and firewall services and requires additional site configuration.
- For Docker Compose with a Podman API socket, keep the default command and verify the client context. For a compatible `podman compose` provider, export `PDM_ENGINE=podman` in your shell. Set `PDM_SOCKET` to the host socket before enabling management.
- For download failures, check DNS and network access inside the build environment. For missing pages or modules, check `./stack logs`, `./stack list`, `PDM_HTTP_PORT` and the comma-separated profile selection. Check DNS, TLS and routing before troubleshooting audio.
- Back up `.env`, `local/`, Android signing material and persistent volumes separately. Review logs before sharing them.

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
