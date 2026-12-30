# Reliability

[Italian setup guide](README.md) · [Desktop](../../docs/assets/reliability-en.png) · [Mobile](../../docs/assets/reliability-mobile-en.png)

Open Reliability in the management dashboard or in Android 1.9.2 settings. Screenshots use synthetic fixtures. The API accepts a GET request to `/api/reliability?days=1` with 1, 7 or 30 days.

- Each of the 24 bars represents an equal part of the window. Green means every valid sample received at least one reply. Amber means both probes failed in at least one sample. Grey indicates missing measurements.
- Availability is the fraction of valid samples with replies. Coverage estimates how much of the period was observed at a nominal 30-second interval. Two consecutive failures confirm an outage. Mean recovery time includes only completed incidents without missing observations. Samples expire after 30 days. The timeline shows up to 32 recent events.
- The collector reads boot current, CPU frequencies, temperature, firmware flags and optional local power samples. A coincident traffic peak alone cannot establish electrical causation. Radio averages use download traffic above or equal to 10 Mbps. Profiles describe permitted bands. MIMO values are collected only while the existing diagnostic reader is active.

## Optional sources

Enable the existing SQM overlay for WAN observations. Set `PDM_REPORTS=./local/observe` before creating the services to include host readings and the update ledger. Create the directory and install [observe.service](observe.service) as a user service named pi-modem-observe.service. Adjust the project path if needed and check user service startup at boot. The panel has read-only access to the report directory. SSH identities stay outside that directory.

On an existing Duo witness, install duo_status.py under `/usr/local/lib/pi-modem/` and both duo-export units in the system unit directory. Enable the timer. Configure the modem’s `local/duo/config` with an SSH alias called witness, a dedicated private key, IdentitiesOnly, strict host checking and a pinned host key. On the witness, use the public key only with this forced command prefix.

```text
restrict,command="/usr/bin/cat /run/pi-modem-duo.json"
```

Check that requesting any command returns only status and timing fields. Missing or stale confirmations remain unknown. No relay controls or external alerts are implemented here.

For host networking, `PDM_TERMIX_PORT` checks local HTTP and `PDM_RUSTDESK=1` checks the TCP ports and UDP listener. Three consecutive failures confirm a fault. These probes are advisory. Each service should have a single recovery owner. The panel and recovery container opt into Autoheal independently using `PDM_AUTOHEAL` and `PDM_RECOVERY_AUTOHEAL`. Restart attempts reserve the cooldown before invoking the engine.

Put a hostname and expected IPv4 address separated by a space in `local/panel-dns` for the local DNS check. Only on the bundled dedicated DHCP LAN, setting `PDM_PANEL_FQDN` enables DNS on the LAN interface and advertises the gateway as resolver. Check port 53, upstream resolvers and firewall configuration first. Configure the host resolver separately.

Hourly history keeps exact peaks and counts with approximate P50, P95 and P99. The learner excludes partial imports and compares the same local hour on at least two days per profile with 30 usable measurements each. Improvement requires 15% higher speed with no additional delay, or at least 25% and 15 ms lower delay with at most 3% speed loss. Leave `SQM_DEGRADE=0` for advice only. Automatic degradation recovery also requires the existing call, interactive session, stability, connectivity, DDNS and profile checks.

## Selective rebuilds

From modem-services run `python3 -IB ops/update.py modem-ui` to validate an existing installation. Append `--engine podman` when Docker Compose is connected to Podman. Add `--apply` to rebuild one local image after checking for calls. Only modem-ui, self-healing and autoheal are supported. Changed configuration, unhealthy targets, missing devices or mounts, and published port mappings block the update. A failed health check triggers image rollback. Keep your local files and data backed up separately. Restoring an image cannot undo changes to bind-mounted sources or data migrations.

## Radio and latency

In the web dashboard open **Reliability → Radio and latency**. With SQM and telephony enabled, samples with a verified call state contribute to median and 95th percentile WAN latency. The p95 appears at 20 valid samples per group. The panel uses the fastest available probe reply. Samples with no reply still count towards WAN availability.

| Group | Condition |
| --- | --- |
| Idle | No call, download below 5 Mbps and upload below 1 Mbps |
| Under load | No call, at least 20 Mbps down or 5 Mbps up |
| Call | Confirmed call below both load thresholds |
| Call under load | Confirmed call with at least one load threshold reached |

Intermediate traffic outside calls and unknown call states are excluded from these groups. An additional SQLite table stores time, a boolean and RSRQ for 30 days. Older samples still count towards availability. For antenna comparisons, use fresh RSRQ and SINR averages for the same profile at a similar time of day and load. Move one antenna at a time. These measurements leave CAKE and band selection unchanged.

## Local checks

Run commands from `modem-services`. Set `PDM_REPORTS=./local/observe` in `.env` and recreate affected services if the mount changes. The dashboard accepts reports up to seven minutes old. The passive observer stays separate from the engine-enabled check.

```sh
umask 077
mkdir -p local/observe
cp -n ops/assurance.example.json local/assurance.json
```

On Linux check that the panel can read reports and the supervisor can write them. For rootful containers running as UID 0 without remapping and an operator-owned directory with mode 0700, use `setfacl -m u:0:rwx local/observe` if needed. With user namespaces use the mapped host UID. The dashboard mount stays read-only. Keep the parent `local/` and private mapping restricted.

Edit the private copy of the [example mapping](assurance.example.json). Omit unused sections. Set `scan` to read ClamAV status and `delivery` to check the [CrowdSec supervisor](../crowdsec/README.en.md) queue. For an external ntfy installation, specify `docker` or `podman`, the container name and the **final** topics after routing for each dedicated account. Keep passwords and tokens out of this file.

Run `python3 -IB ops/check_access.py` as the engine operator. It checks explicit write-only permissions, caches successful checks for 15 minutes and writes only status, timestamps and codes to `local/observe/assurance.json`. Review the mapping before correcting missing permissions. Only `python3 -IB ops/check_access.py --grant-missing` grants missing write-only access for existing accounts on exact topics. Admins, extra rules and wildcard topics require manual review. This command never revokes rights or sends messages.

If using the security timer, rerun `sh services/self-healing/security/install.sh` after updating the files. The optional check runs after supervision. Retire any duplicate overrides for this check. Alternatively schedule the read-only command every two minutes. To disable it, move the mapping away from `local/assurance.json` and stop any separate schedule.

After the first check, verify the enabled services.

```sh
docker compose exec -T modem-ui test -r /run/pdm-report/assurance.json
docker compose exec -T self-healing test -w /run/pdm-report
```

### Optional scan

[ClamAV and Ofelia](antivirus/compose.yaml) run in a separate project. Start with a test directory and a regular Linux user. Retain the three environment variables for subsequent commands. Initial signature updates require Internet access.

```sh
mkdir -p local/antivirus/results local/antivirus/schedule local/scan-example
printf '%s\n' 'ClamAV sample' > local/scan-example/sample.txt
export AV_SCAN_ROOT="$PWD/local/scan-example" AV_UID="$(id -u)" AV_GID="$(id -g)"
docker compose -f ops/antivirus/compose.yaml config -q
docker compose -f ops/antivirus/compose.yaml up -d --build
docker compose -f ops/antivirus/compose.yaml ps
touch local/antivirus/schedule/request
```

Wait for signatures and check `local/antivirus/results/status.json`. Health requires PONG and daily signatures less than seven days old. The first run may already have started during the catch-up window. Attempts are at least six hours apart. Ofelia runs without networking or an engine socket and requests a scan on Mondays at 03:00 UTC. After eight days without success, the next catch-up window runs from 01:00 to 06:00 UTC. Detections require manual review. Scans keep only counts, timestamps and outcomes, run for up to ten hours and use at most one CPU. They never delete detected files.

Select a readable directory without administrative sockets. Change `AV_SCAN_ROOT` and repeat `up -d`. Scans stay on the selected filesystem with a read-only bind. For the Linux root directory, review sensitive mounts first and add `-f ops/antivirus/host-root.yaml` after creating an empty `local/antivirus/empty-run` directory to mask `/run`. Root access exposes private files to the scanner. To pin Ofelia, set `AV_SCHEDULER_IMAGE` to a verified digest. Stop the project with the same files and `down`, retaining the signature volume.

## Socket filter

The [optional overlay](../compose.guard.yml) enables dashboard management and replaces engine binds with separate read-only directories. The host service retains engine privileges. Accessible logs and metadata may contain sensitive information. Restrict panel access. The filter cannot isolate services that already hold host privileges.

1. Use Linux, Compose, awk, Python 3.11+ and Go 1.22 or later. Enable persistent user services. Append `compose.guard.yml` to `COMPOSE_FILE` in `.env`, for example `COMPOSE_FILE=docker-compose.yml:compose.guard.yml`. Retain other required overlays. With a rootful engine set `PDM_GUARD_GID` to the numeric primary group of the operator, preferably a dedicated group. Check ID mappings with user namespaces. The private parent stays 0700, role directories 0710 and sockets 0660.
2. Generate the policy. For external Beszel, append `--beszel` and mount only `local/guard/beszel-agent` read-only, pointing its client to the mounted `engine.sock`. This optional role can read statistics, logs, processes and metadata across all containers.

```sh
umask 077
mkdir -p local/guard
chmod 700 local/guard
docker compose config -q
python3 -IB ops/guard/generate.py
(cd ops/guard && go test ./... && go build -trimpath -o ../../local/guard/broker .)
```

3. Review `policy.next`. The UI inherits visible services, explicitly enabled actions and fixed diagnostic commands. The supervisor can restart eligible services only with repairs enabled. Autoheal gets one restart per grant for an observed unhealthy ID labelled `pdm.autoheal=true`. Grants expire after two minutes. For first installation adjust paths and `PDM_ENGINE_SOCKET` in the [user unit](guard/pdm-guard.service). The template targets rootful Podman. For Docker select the appropriate Unix socket.

```sh
mv local/guard/policy.next local/guard/policy.json
mkdir -p ~/.config/systemd/user
install -m 600 ops/guard/pdm-guard.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pdm-guard.service
systemctl --user status pdm-guard.service
curl -fsS --max-time 4 --unix-socket local/guard/modem-ui/engine.sock http://localhost/_ping
docker compose --dry-run up -d
```

4. Verify the `OK` response and dry run. During maintenance recreate only affected active clients with `docker compose up -d --no-deps` followed by their service names. Check health, filter logs and diagnostics. After changing names, permissions, modules or diagnostic programs, regenerate and compare the policy, retain the previous file and restart the filter after replacement. To revert, restore the previous policy or restore the saved Compose configuration, recreate only the consumers and stop the filter after disconnecting them. Review restored socket permissions.
