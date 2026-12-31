"""Transactional Hub refresh. Snapshot rule trees separately from the live database."""

import time

from policy import require
from supervisor import live, load, sample, save

# Preserve symlinks. Never copy or replace the LAPI database or credentials.
BACKUP = """umask 077
cd /etc/crowdsec
mkdir .pdm-hub-next
for d in hub parsers scenarios collections postoverflows appsec-configs appsec-rules contexts patterns; do
  test ! -L "$d"
  if test -d "$d"; then cp -a "$d" .pdm-hub-next/; fi
done
mkdir .pdm-hub-next/data .pdm-hub-next/staged
for f in /var/lib/crowdsec/data/*; do
  case "$f" in *.txt|*.yaml|*.regex|*.mmdb|*.json)
    if test -L "$f"; then
      test "$(readlink "$f")" = "/staging$f"
      test -f "/staging$f" && test ! -L "/staging$f" || exit 1
      cp -p "/staging$f" .pdm-hub-next/staged/
    fi
    cp -a "$f" .pdm-hub-next/data/;;
  esac
done
touch .pdm-hub-next/ready"""
RESTORE = """cd /etc/crowdsec
test -f .pdm-hub-next/ready
for d in hub parsers scenarios collections postoverflows appsec-configs appsec-rules contexts patterns; do
  test ! -L "$d"
  if test -d ".pdm-hub-next/$d"; then
    rm -rf "$d"
    cp -a ".pdm-hub-next/$d" .
  fi
done
for f in .pdm-hub-next/staged/*; do
  test -f "$f" || continue
  dst="/staging/var/lib/crowdsec/data/${f##*/}"
  test ! -L "$dst"
  if ! cmp -s "$f" "$dst"; then cp -p "$f" "$dst"; fi
done
for f in .pdm-hub-next/data/*; do
  test -f "$f" || test -L "$f" || continue
  dst="/var/lib/crowdsec/data/${f##*/}"
  cp -a "$f" "$dst.pdm-restore"
  mv -f "$dst.pdm-restore" "$dst"
done"""
FINISH = """cd /etc/crowdsec
test -f .pdm-hub-next/ready
rm -rf .pdm-hub-previous
mv .pdm-hub-next .pdm-hub-previous"""


def check(stack, state):
    stack.check()
    require(live(stack)[1] == load(state / "routes.json")["key"], "route drift")
    report, _ = sample(stack, state, {}, int(time.time()))
    require(all(report["checks"].values()), "degraded after update")


def upgrade(stack, state):
    stage, restore = "preflight", "untouched"
    reload_needed = False
    try:
        check(stack, state)
        stage, restore = "snapshot", "unknown"
        stack.sec("sh", "-ec", BACKUP)
        try:
            stage = "index"
            stack.cli("hub", "update")
            stage = "preview"
            stack.cli("hub", "upgrade", "--dry-run")
            before = stack.cli("hub", "list", "-o", "json")
            stage = "upgrade"
            stack.cli("hub", "upgrade")
            reload_needed = before != stack.cli("hub", "list", "-o", "json")
            stage = "validate"
            stack.verify_files()
            if reload_needed:
                stage = "reload"
                stack.reload()
                time.sleep(15)
            stage = "verify"
            check(stack, state)
        except Exception as cause:
            try:
                stack.sec("sh", "-ec", RESTORE)
                if reload_needed:
                    stack.reload()
                    time.sleep(15)
                check(stack, state)
                stack.sec("sh", "-ec", FINISH)
                restore = "verified"
            except Exception:
                restore = "failed"
                raise cause from None
            raise
        stage = "commit"
        stack.sec("sh", "-ec", FINISH)
        save(state / "hub.json", {"at": int(time.time()), "changed": reload_needed})
        print("Hub OK", "reloaded" if reload_needed else "unchanged")
    except Exception as exc:
        exc.hub_stage = stage
        exc.hub_restore = restore
        raise
