#!/usr/bin/env python3
"""Local operator CLI. Secrets stay in the mounted volumes and private recovery copies."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess as sp
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml
from policy import (
    HERE,
    avatar,
    decisions,
    local_web,
    notification,
    profiles,
    require,
    revoke,
    validate,
)

BASE = HERE.parent
PROFILES = "/etc/crowdsec/profiles.yaml"
FW = "/tmp/crowdsec/crowdsec-firewall-bouncer.yaml"


def run(*args, inp=b"", required=True, timeout=100):
    p = sp.run(args, input=inp, capture_output=True, timeout=timeout, check=False)
    if required and p.returncode:
        failure = RuntimeError(f"{args[0]} {args[1]} exited {p.returncode}")
        # Classify locally. Never forward raw stderr to a report.
        failure.temporary = any(tag in p.stderr.lower() for tag in (
            b"temporary failure", b"timed out", b"i/o timeout", b"connection reset",
            b"context deadline exceeded", b"too many requests", b"service unavailable",
            b"bad gateway", b"gateway timeout"))
        raise failure
    return p


class Stack:
    def __init__(self, cfg):
        self.cfg = validate(cfg)
        self.names = cfg["containers"]
        self.engine = cfg["engine"]
        self.mail = cfg["mail"]
        self.ntfy = cfg["notifications"]
        self.web = cfg["web"]
        self.avatar_path = (
            "/etc/crowdsec/parsers/s02-enrich/zz-" + self.mail["parser"] + ".yaml"
        )
        self.notice_path = "/etc/crowdsec/notifications/" + self.ntfy["file"]
        self.paths = {
            "profiles": PROFILES,
            "avatar": self.avatar_path,
            "notification": self.notice_path,
        }

    def execute(self, role, *args, **kwargs):
        return run(self.engine, "exec", "-i", self.names[role], *args, **kwargs).stdout

    def sec(self, *args, **kwargs):
        return self.execute("api", *args, **kwargs)

    def cli(self, *args):
        return self.sec("cscli", *args)

    def proxy(self, *args, **kwargs):
        return self.execute("proxy", *args, **kwargs)

    def identities(self):
        return {
            x["name"]: x
            for x in json.loads(self.cli("bouncers", "list", "-o", "json"))
            if not x["revoked"]
        }

    def register(self):
        # Only the name, never the secret, is passed as an argument.
        name, path = self.web["identity"], self.web["key_file"]
        present = self.proxy(
            "sh",
            "-ec",
            'if test -e "$1" || test -L "$1"; then echo yes; fi',
            "sh",
            path,
        )
        if present:
            require(name in self.identities(), "unmatched existing key")
            print("Identity already registered")
            return
        require(name not in self.identities(), "identity exists without key")
        token = self.cli("bouncers", "add", name, "-o", "raw").decode().strip()
        try:
            require(
                re.fullmatch(r"[a-zA-Z0-9_+=/-]{20,200}", token),
                "unsupported key format",
            )
            self.proxy(
                "sh",
                "-ec",
                '''umask 077
dir=$(dirname "$1")
test ! -L "$dir"
mkdir -p "$dir"
chmod 700 "$dir"
set -C
cat > "$1"''',
                "sh",
                path,
                inp=f'api_key "{token}"\n'.encode(),
            )
        except BaseException:
            self.cli("bouncers", "delete", name)
            raise
        print("Web identity registered")

    def guards(self, check_pulls=True):
        cfg = yaml.safe_load(self.execute("firewall", "cat", FW))
        require(
            cfg["supported_decisions_types"] == ["ban"]
            and set(self.cfg["firewall"]["chains"]) <= set(cfg["iptables_chains"]),
            "firewall type or chains mismatch",
        )
        saved = {
            "apps": json.loads(
                self.proxy("wget", "-qO-", "http://127.0.0.1:2019/config/apps/")
            )
        }
        api = saved["apps"]["crowdsec"]["api_key"]
        require(api and cfg["api_key"] and api != cfg["api_key"], "shared or empty key")
        path = self.web["key_file"]
        require(
            self.proxy("cat", path).decode().strip() == f'api_key "{api}"',
            "wrong Caddy identity",
        )
        require(
            self.proxy("stat", "-c", "%a", path).strip() in (b"400", b"600"),
            "unsafe Caddy key permissions",
        )

        from supervisor import coverage

        covered, _ = coverage(saved["apps"]["http"]["servers"], self.web)
        if not check_pulls:
            return
        clients = self.identities()
        for identity, kind in (
            (self.web["identity"], "caddy-cs-bouncer"),
            (self.cfg["firewall"]["identity"], "crowdsec-firewall-bouncer"),
        ):
            item = clients.get(identity, {})
            require(item.get("type") == kind, "unregistered or inactive bouncer")
            last = datetime.fromisoformat(item["last_pull"])
            require(
                abs((datetime.now(UTC) - last).total_seconds()) < 35,
                "stale bouncer",
            )
        print(
            f"OK: {covered} HTTP handlers, distinct identities, recent polling, firewall ban only"
        )

    def current(self):
        items = {"profiles": self.sec("cat", PROFILES)}
        if self.ntfy["enabled"]:
            items["notification"] = self.sec("cat", self.notice_path)
        raw = self.sec(
            "sh", "-ec", 'if test -e "$1"; then cat "$1"; fi', "sh", self.avatar_path
        )
        if raw or self.mail["enabled"]:
            items["avatar"] = raw
        return items

    def render(self, old):
        out = {"profiles": profiles(old["profiles"].decode(), self.cfg).encode()}
        if "notification" in old:
            doc = yaml.safe_load(old["notification"])
            updated = notification(yaml.safe_load(old["notification"]), self.ntfy)
            out["notification"] = (
                old["notification"]
                if updated == doc
                else yaml.safe_dump(updated, sort_keys=False, width=9999).encode()
            )
        if "avatar" in old:
            desired = avatar(self.mail).encode()
            if old["avatar"]:
                previous = yaml.safe_load(old["avatar"])
                template = yaml.safe_load(desired)
                require(
                    all(
                        previous.get(k) == template[k]
                        for k in ("name", "filter", "statics")
                    )
                    and set(previous) == set(template),
                    "custom avatar parser differs, review before replacing",
                )
                desired = old["avatar"]
            out["avatar"] = desired if self.mail["enabled"] else b""
        return out

    def write(self, name, data):
        path = self.paths[name]
        if not data:
            require(name == "avatar", "refusing empty config")
            self.sec("rm", "-f", "--", path)
            return
        self.sec(
            "sh",
            "-ec",
            '''test ! -L "$1"
umask 077
t=$(mktemp "$1.tmp.XXXXXX")
trap 'rm -f "$t"' EXIT
cat > "$t"
chmod "$2" "$t"
mv -f "$t" "$1"''',
            "sh",
            path,
            "600" if name == "notification" else "644",
            inp=data,
        )

    def verify_files(self):
        self.sec("crowdsec", "-t", "-c", "/etc/crowdsec/config.yaml")
        if self.mail["enabled"]:
            from avatar_tests import verify

            verify(self.sec, self.mail)

    def reload(self):
        require(
            self.sec("cat", "/proc/1/comm").strip() == b"crowdsec", "unexpected PID 1"
        )
        self.sec("sh", "-ec", "kill -HUP 1")
        time.sleep(6)
        for _ in range(15):
            if (
                run(
                    self.engine,
                    "exec",
                    self.names["api"],
                    "cscli",
                    "lapi",
                    "status",
                    required=False,
                ).returncode
                == 0
            ):
                return
            time.sleep(2)
        raise RuntimeError("LAPI unavailable after reload")

    def check(self):
        self.guards()
        old = self.current()
        require(old == self.render(old), "pending policy changes")
        self.verify_files()
        self.cli("lapi", "status")
        if self.ntfy["enabled"]:
            require(
                self.ntfy["name"].encode() in self.cli("notifications", "list"),
                "missing notification plugin",
            )
        print("OK: policy, LAPI and enabled integrations")

    def apply(self, old, new, state, rollback=False):
        changed = [n for n in self.paths if old.get(n, b"") != new.get(n, b"")]
        if not changed:
            if not rollback:
                self.check()
            print("No changes")
            return
        dest = state / (time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4))
        dest.mkdir(mode=0o700)
        for n in changed:
            (dest / n).write_bytes(old.get(n, b""))
        hashes = {n: hashlib.sha256(new.get(n, b"")).hexdigest() for n in changed}
        (dest / "manifest.json").write_text(
            json.dumps({"after": hashes, "paths": {n: self.paths[n] for n in changed}})
        )
        print("Recovery ID", dest.name, flush=True)
        require(old == self.current(), "concurrent change")
        written = []
        try:
            # Write dependencies before profiles. No live reload until validated.
            for n in reversed(changed):
                self.write(n, new.get(n, b""))
                written.append(n)
            self.sec("crowdsec", "-t", "-c", "/etc/crowdsec/config.yaml")
            if not rollback:
                self.verify_files()
            self.reload()
            if not rollback:
                self.check()
            actual = self.current()
            require(
                all(actual.get(n, b"") == new.get(n, b"") for n in changed),
                "readback mismatch",
            )
        except BaseException:
            for n in written:
                self.write(n, old.get(n, b""))
            if written:
                self.reload()
            print("Previous configuration restored", file=sys.stderr)
            raise

    def rollback(self, state, ident):
        require(re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}", ident), "invalid ID")
        dest = state / ident
        manifest = json.loads((dest / "manifest.json").read_bytes())
        now = self.current()
        saved = now.copy()
        for n, h in manifest["after"].items():
            require(
                n in self.paths and manifest["paths"][n] == self.paths[n],
                "policy path changed",
            )
            require(
                hashlib.sha256(now.get(n, b"")).hexdigest() == h,
                "files changed since backup",
            )
            saved[n] = (dest / n).read_bytes()
        self.apply(now, saved, state, rollback=True)


def main():
    if sys.flags.optimize:
        sys.exit("Run without -O")
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=BASE / "local/crowdsec.yaml")
    parser.add_argument(
        "action",
        choices=(
            "pin-routes",
            "observe",
            "supervise",
            "update-hub",
            "register",
            "plan",
            "apply",
            "check",
            "lab",
            "list",
            "revoke-web",
            "rollback",
        ),
    )
    parser.add_argument("args", nargs="*")
    a = parser.parse_args()
    require(
        len(a.args) == {"revoke-web": 2, "rollback": 1}.get(a.action, 0),
        "wrong number of arguments",
    )
    stack = Stack(yaml.safe_load(a.config.read_bytes()))
    state = BASE / "local/crowdsec-state"
    state.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(
        not state.is_symlink() and state.stat().st_mode & 0o077 == 0,
        "private state directory required",
    )
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if a.action == "supervise":
                print("Maintenance lock held, retry next cycle")
                return
            raise
        if a.action in ("pin-routes", "observe", "supervise", "update-hub"):
            from supervisor import main as supervise

            supervise(stack, state, a.action)
        elif a.action == "register":
            stack.register()
        elif a.action == "lab":
            from lab import lab

            lab(stack)
        elif a.action == "check":
            stack.check()
        elif a.action == "list":
            for d in decisions(stack.cli):
                if local_web(d):
                    print(d["id"], d["value"], d["duration"])
        elif a.action == "revoke-web":
            revoke(stack.cli, *a.args)
        elif a.action == "rollback":
            stack.rollback(state, *a.args)
        else:
            stack.guards()
            old = stack.current()
            new = stack.render(old)
            for k, v in new.items():
                print(k, "change" if old[k] != v else "unchanged")
            if a.action == "apply":
                stack.apply(old, new, state)


if __name__ == "__main__":
    try:
        main()
    except (yaml.YAMLError, json.JSONDecodeError):
        sys.exit("Invalid YAML or JSON. Check private configuration locally.")
    except (RuntimeError, ValueError, OSError, KeyError, sp.TimeoutExpired) as exc:
        sys.exit(
            str(exc) if type(exc) in (RuntimeError, ValueError) else type(exc).__name__
        )
