#!/bin/bash
# Isolated test launcher. Does not mount the production socket, state or secrets.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
case "${1:-}" in
  ""|--isolated|--auto|--full|--quick) ;;
  --help|-h) echo 'Esegue solo le prove isolate del self-healing. Per la diagnostica in lettura usare --check-only.';exit 0;;
  --check-only) exec podman --remote exec "${PDM_NAME_SELF_HEALING:-pdm-self-healing}" bash /self-healing/scripts/healing-orchestrator.sh --check-only;;
  *) echo 'Opzione non valida per i test isolati. Nessun servizio è stato modificato.' >&2;exit 2;;
esac
image="$(podman --remote image inspect -f '{{.Id}}' localhost/pi-modem-recovery:local)"
[[ "$image" =~ ^(sha256:)?[0-9a-f]{64}$ ]] || exit 1
# Python is part of modem-ui. Reuse its exact image without devices or live mounts.
python_image="$(podman --remote image inspect -f '{{.Id}}' localhost/pi-modem-ui:local)"
[[ "$python_image" =~ ^(sha256:)?[0-9a-f]{64}$ ]] || exit 1
scratch="$(mktemp -d /tmp/pi-modem-tests.XXXXXXXX)"
trap 'rm -rf -- "$scratch"' EXIT
cd "$root"
mkdir -p "$scratch"/docker/{config,scripts/tests-wwan} "$scratch/tests"
cp docker/scripts/{lib-common,lib-policy,lib-checks,lib-incidents,lib-remediation,lib-continuity,lib-wwan,lib-wwan-host,lib-rps,lib-quality,lib-hierarchy,lib-bands,healing-orchestrator,healthcheck,check-wan-policy}.sh "$scratch/docker/scripts/"
cp docker/scripts/tests-wwan/{test-wwan,test-wwan-host,test-bands,test-hierarchy}.sh "$scratch/docker/scripts/tests-wwan/"
cp docker/scripts/band-{qualified,qmi}.py "$scratch/docker/scripts/"
cp docker/scripts/tests-wwan/test-band-data.py "$scratch/docker/scripts/tests-wwan/"
cp docker/config/{checks,safety}.conf "$scratch/docker/config/"
grep -E '^(STATE_DIR|LOG_DIR|LOG_FILE|LEVEL[123]_|SUMMARY_DEBOUNCE|RECOVERY_DEBOUNCE|RESTART_COOLDOWN|HEARTBEAT_HOUR|CHECK_TIMEOUT)' docker/config/settings.conf >"$scratch/docker/config/settings.conf"
cp tests/{automatic-recovery,continuity,policy-test,rps-irq-test,identity-test}.sh "$scratch/tests/"
podman --remote run --rm --pull=never --network=none --read-only --cap-drop=ALL \
    --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m \
    -v "$scratch:/review:ro" --entrypoint /bin/bash "$image" -euo pipefail -c '
    cd /review
    for script in docker/scripts/*.sh tests/*.sh; do bash -n "$script";done
    bash tests/policy-test.sh /review/docker
    bash tests/rps-irq-test.sh /review/docker
    bash tests/identity-test.sh /review/docker
    bash tests/automatic-recovery.sh /review/docker
    bash tests/continuity.sh /review/docker
    bash docker/scripts/tests-wwan/test-wwan.sh /review/docker
    bash docker/scripts/tests-wwan/test-wwan-host.sh /review/docker
    bash docker/scripts/tests-wwan/test-bands.sh /review/docker
    bash docker/scripts/tests-wwan/test-hierarchy.sh /review/docker
'
podman --remote run --rm --pull=never --network=none --read-only --cap-drop=ALL \
    --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m \
    -v "$scratch:/review:ro" --entrypoint /usr/local/bin/python3 "$python_image" \
    -I -B /review/docker/scripts/tests-wwan/test-band-data.py
