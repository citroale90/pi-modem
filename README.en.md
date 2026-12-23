# pi-modem

[Italian guide and profile reference](README.md) · [Android](android/README.md) · [GPL v3](LICENSE)

A container-based Raspberry Pi dashboard for the **SIMCom SIM8200 M44A**. It combines LTE/5G measurements, radio history, SMS, WebRTC calls, optional service monitoring and an Android client. Voice relies on the modem’s USB layout, firmware, QMI, ADB and audio interfaces. Changing the APN or device path does not add support for another voice modem.

[![Pi Modem dashboard with optional modules and sample data](docs/assets/dashboard.png)](docs/assets/overview.png)

[Installation guide](docs/en/GUIDE.md) · [Screenshots](docs/en/GUIDE.md#screenshots) · [Web phone](docs/assets/telephone.png) · [Android](docs/assets/android.png)

## Try it

On Linux, install Git, Python 3.8 or newer, `awk` and Docker with Compose JSON support. The [default demo](docs/assets/demo.png) works without a modem. The first build needs internet access to download images and packages.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
./stack init
./stack config
./stack up
```

Open [the dashboard](http://127.0.0.1:8900) on the host or [forward the port over SSH](docs/en/GUIDE.md#remote-access). Radio, host and network data are simulated. The demo has no devices, system bus or engine socket mounted. The application uses host networking and listens on loopback. `./stack init` preserves an existing `.env`. Run `./stack doctor` to check prerequisites before starting. Use `./stack ps` to check status and `./stack down` to stop the selected deployment. Named volumes are preserved. With a compatible Podman Compose provider use `PDM_ENGINE=podman ./stack config`.

## Choose a deployment

Set `COMPOSE_PROFILES=modem,sms,voice,management,recovery` in [your local .env](modem-services/.env.example) or pass a space-separated selection to each command. For example, `./stack list voice sms` lists the dashboard, telephone, proxy and SMS collector. All 20 services live in [docker-compose.yml](modem-services/docker-compose.yml). The first profile of each service is its individual role. Other profiles are groups or dependency selectors. `./stack catalog full` lists the complete 20-service catalog. The optional APK download requires a local Android build.

Use `docker compose config --services` to inspect native selection. **Use `./stack` to launch** so the dashboard has the requested hardware mounts, the registry matches the recovery checks and active credentials are validated. A bare Compose launch selects services but leaves the dashboard in simulation mode. The helper selects mounts from `x-pdm-ui` in memory.

Add or remove `terminal` to toggle Termix. Choose `self-healing` for the supervisor alone or `recovery` for the supervisor and Autoheal. Replace `full` with the explicit list in the example file before excluding individual services.

```sh
./stack plan
./stack apply
```

The plan lists starts and stops. Apply reconciles the saved selection and stops excluded services belonging to this project, preserving volumes. Compose may recreate changed containers. The `up` command leaves excluded services running.

| Selection | Purpose |
| --- | --- |
| demo, modem, qmi | Synthetic data, host ModemManager, optional QMI device |
| sms, voice, apk | Archive and send messages, voice bridge, signed client download |
| management, recovery | Engine statistics, self-healing and autoheal |
| proxy, security, firewall | Caddy, CrowdSec and host firewall bouncer |
| router, ddns | DHCP and NAT on a dedicated LAN, optional DDNS updater |
| identity, vpn, relay, sharing | Authentik with PostgreSQL, NetBird server, dashboard, relay and reverse proxy |
| vault, terminal, stream | Vaultwarden, Termix and Moonlight Web |

Keep the dashboard on a restricted, trusted network. It has no built-in authentication. Engine socket access gives administrative control over the host. The voice profile needs access to USB devices and an already provisioned modem. Review all mounts before enabling a profile. Router and firewall can change host networking. Reserve a dedicated LAN with IPv4 forwarding and a configured gateway before enabling DHCP. The complete profile includes both services.

## Customize the service list

Copy [config/services.env](modem-services/config/services.env) to `local/services.env` under `modem-services`. The local copy takes precedence. Edit one row to change the container name associated with a logical role. Add an external service without recovery permissions using the following example.

```dotenv
SVC_MEDIA=media-server|view,external,diag|healthy|media|Media|home
```

Fields represent container name, flags, probe, check ID, title and group. Use `running` for a process check, `healthy` for a native health check or `off` to disable the probe. The same catalog feeds Compose, the dashboard and the supervisor. For other image, volume or port mappings add `local/override.yaml` for deployments with at least one active profile. Replacing a protocol-specific integration may also require adapting its client.

Review with `./stack catalog` and `./stack config`. Applying with `./stack up` can recreate changed containers. Manual administrative actions, supervisor recovery, autoheal and SMS removal each have their own opt-in. The portable deployment leaves host reboot and radio recovery disabled. The network monitor uses configurable external IP services. Site credentials, keys, DNS, access rules, OIDC, certificates and persistent data stay outside Git. See [examples](modem-services/examples) for templates and [the profile guide](README.md) for individual prerequisites.

## Android and tests

Use a private HTTPS hostname with a trusted certificate on port 443. Set `PDM_HOST` to the bare lowercase DNS name and select voice and SMS. Set the local dialing prefix with `PDM_PREFIX`. The optional STUN service uses the same hostname and `PDM_STUN_PORT`. From the repository root run `./android/build.sh` with JDK 17, Android SDK 36, Build Tools 35.0.0, OpenSSL and zip. Store the generated signing key and password securely. From version 1.4.0, use **Impostazioni → Dominio del server** to change the DNS name on the phone. Build with `PDM_HOST=localhost ./android/build.sh` to prompt at first launch. Changing servers requires opting in again to notifications and contact sync.

From `modem-services`, run `python3 -B -m unittest discover -s tests` for offline configuration tests. Hardware voice, provider integration and private routing require checks on your installation.
