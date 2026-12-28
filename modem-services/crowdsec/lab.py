"""Disposable container lab. Uses only synthetic inputs and a private network namespace."""

import json
import re
import secrets
import time
from copy import deepcopy

import yaml
from policy import (
    HERE,
    decisions,
    notification,
    profiles,
    require,
    revoke,
)
from policy import SCENARIO as scenario


def lab(stack):
    from manage import run as command

    engine = stack.engine
    cfg = deepcopy(stack.cfg)
    cfg["supervision"]["smart_notifications"] = False  # isolated native plugin fixture
    cfg["notifications"]["enabled"] = True
    N = cfg["notifications"]
    W = cfg["web"]
    require(W["scenarios"] == [scenario], "lab requires web policy")
    notice = "/etc/crowdsec/notifications/fixture.yaml"

    def pod(*args, **kw):
        return command(engine, *args, **kw).stdout

    prefix = "cs-test-" + secrets.token_hex(4) + "-"
    created = []

    def create(short, original, *opts, cmd="sleep 480", entry="/bin/sh"):
        img = pod("inspect", "-f", "{{.Image}}", stack.names[original]).decode().strip()
        n = prefix + short
        net = "none" if not created else "container:" + created[0]
        pod(
            "run",
            "--name",
            n,
            "--network=" + net,
            "--rm",
            "--pull=never",
            "-d",
            *(["--timeout=480"] if engine == "podman" else []),
            "--entrypoint",
            entry,
            *opts,
            img,
            "-c",
            cmd,
        )
        created.append(n)
        return n

    def exe(n, *args, **kw):
        return pod("exec", "-i", n, *args, **kw)

    def put(n, path, data):
        exe(n, "sh", "-ec", 'umask 077; cat > "$1"', "sh", path, inp=data.encode())

    def start(n, cmd):
        pod("exec", "-d", n, "sh", "-ec", cmd + " >/tmp/test.log 2>&1")

    try:
        cs = create("api", "api")
        exe(
            cs,
            "sh",
            "-ec",
            "mkdir -p /etc/crowdsec /var/lib/crowdsec/data; cp -a /staging/etc/crowdsec/. /etc/crowdsec/; mkdir -p /etc/crowdsec/notifications",
        )
        require(
            set(exe(cs, "ls", "/sys/class/net").split()) == {b"lo"},
            "network isolation failed",
        )
        conf = yaml.safe_load(exe(cs, "cat", "/etc/crowdsec/config.yaml"))
        conf["api"] = {
            "server": {
                "enable": True,
                "listen_uri": "127.0.0.1:8088",
                "profiles_path": "/etc/crowdsec/profiles.yaml",
                "trusted_ips": ["127.0.0.1", "::1"],
            },
            "client": {"credentials_path": "/etc/crowdsec/local_api_credentials.yaml"},
        }
        conf["db_config"] = {
            "type": "sqlite",
            "db_path": "/var/lib/crowdsec/data/crowdsec.db",
        }
        conf["common"]["log_media"] = "stdout"
        put(cs, "/etc/crowdsec/config.yaml", yaml.safe_dump(conf))
        put(
            cs,
            "/etc/crowdsec/profiles.yaml",
            profiles(exe(cs, "cat", "/etc/crowdsec/profiles.yaml").decode(), cfg),
        )
        note = notification(
            {
                "name": N["name"],
                "type": "http",
                "url": "https://" + N["hostname"] + "/test",
                "method": "POST",
                "headers": {"Authorization": "Bearer " + secrets.token_hex(8)},
                "max_retry": 1,
                "timeout": "2s",
                "log_level": "info",
            },
            N,
        )
        note.update(
            url="http://127.0.0.1:19091/notice", group_wait="1s", group_threshold=1
        )
        put(cs, notice, yaml.safe_dump(note))

        def cli(*a):
            return exe(cs, "cscli", *a)

        put(
            cs,
            "/etc/crowdsec/local_api_credentials.yaml",
            "url: http://127.0.0.1:8088/\n",
        )
        r = command(
            engine,
            "exec",
            cs,
            "cscli",
            "machines",
            "add",
            "-a",
            "-u",
            "http://127.0.0.1:8088",
            "--force",
            required=False,
        )
        if r.returncode:
            raise RuntimeError(
                re.sub(r"[a-zA-Z0-9_=-]{22,}", "***", r.stderr.decode())[-400:]
            )

        def key(n):
            return cli("bouncers", "add", n, "-o", "raw").decode().strip()

        ck, fk = key("http-test"), key("fw-test")
        start(cs, "crowdsec -no-cs -no-capi -c /etc/crowdsec/config.yaml")
        py = create(
            "client",
            "client",
            entry="python3",
            cmd="""import http.server as s
class Local(s.BaseHTTPRequestHandler):
 def do_POST(self):
  with open('/tmp/notices','ab') as f:f.write(self.rfile.read(int(self.headers['content-length'])))
  self.send_response(200);self.end_headers()
s.HTTPServer(('127.0.0.1',19091),Local).serve_forever()""",
        )
        web = create("web", "proxy")
        put(web, "/tmp/test.key", 'api_key "' + ck + '"\n')
        put(
            web,
            "/tmp/Caddyfile",
            """{
 admin off
 order crowdsec first
 crowdsec {
  api_url http://127.0.0.1:8088
  import /tmp/test.key
  ticker_interval 1s
 }
}
http://:18081 {
 crowdsec
 respond "ok" 200
}
http://:18082 {
 respond "independent" 200
}
""",
        )
        wall = create("fw", "firewall", "--cap-add=NET_ADMIN", "--cap-add=NET_RAW")
        require(
            set(exe(wall, "ls", "/sys/class/net").split()) == {b"lo"},
            "firewall namespace not isolated",
        )
        data = yaml.safe_load((HERE / "firewall.yaml").read_bytes())
        data.update(
            log_mode="stdout",
            update_frequency="1s",
            iptables_chains=["INPUT", "FORWARD"],
            disable_ipv6=True,
            prometheus={"enabled": False},
        )
        exe(wall, "mkdir", "-p", "/config")
        put(wall, "/config/crowdsec-firewall-bouncer.yaml", yaml.safe_dump(data))
        put(wall, "/tmp/test.key", fk)
        start(web, "caddy run --config /tmp/Caddyfile --adapter caddyfile")
        start(
            wall,
            'export CROWDSEC_API_KEY="$(cat /tmp/test.key)" CROWDSEC_API_URL="http://127.0.0.1:8088/"; exec /entrypoint.sh',
        )
        time.sleep(3)
        print(
            "lab",
            [x["type"] for x in json.loads(cli("bouncers", "list", "-o", "json"))],
        )
        assert {
            x["type"]
            for x in json.loads(cli("bouncers", "list", "-o", "json"))
            if x["last_pull"]
        } == {"caddy-cs-bouncer", "crowdsec-firewall-bouncer"}

        credential = yaml.safe_load(
            exe(cs, "cat", "/etc/crowdsec/local_api_credentials.yaml")
        )

        def client(src, **inputs):
            r = command(
                engine,
                "exec",
                "-i",
                py,
                "python3",
                "-c",
                src,
                inp=json.dumps({**credential, **inputs}).encode(),
                required=False,
            )
            if r.returncode:
                raise RuntimeError("client " + r.stderr.decode().splitlines()[-1][:100])
            return r.stdout.decode().strip()

        def post(candidate, addr="127.0.0.42"):
            client(
                """import sys,json,urllib.request as u,datetime as dt
c=json.load(sys.stdin)
def send(path,obj,headers={}):
 data=json.dumps(obj).encode()
 return u.urlopen(u.Request('http://127.0.0.1:8088/v1/'+path,data,{'Content-Type':'application/json',**headers}),timeout=4).read()
token=json.loads(send('watchers/login',dict(machine_id=c['login'],password=c['password'],scenarios=['crowdsecurity/http-crawl-non_statics'])))['token']
ts=dt.datetime.now(dt.timezone.utc).isoformat()
ip=c["address"]
alert=dict(capacity=40,events=[],events_count=65,leakspeed='0.5s',message='lab',remediation=True,scenario=c["scenario"],scenario_hash='test',scenario_version='1',simulated=False,source=dict(scope='Ip',value=ip,ip=ip),start_at=ts,stop_at=ts)
print(len(send('alerts',[alert],{'Authorization':'Bearer '+token})))""",
                address=addr,
                scenario=candidate,
            )

        def probe():
            return client("""from http.client import HTTPConnection
for port in (18081,18082):
 c=HTTPConnection('127.0.0.1',port,timeout=2,source_address=('127.0.0.42',0));c.request('GET','/');r=c.getresponse();print(r.status, bool(r.getheader('Retry-After')));c.close()""").splitlines()

        def lab_records():
            records = (
                json.loads(cli("decisions", "list", "--limit", "0", "-o", "json")) or []
            )
            return [d for row in records for d in row["decisions"]]

        def blocked(ip):
            sets = exe(wall, "ipset", "list", "-n").decode().split()
            assert sets
            return any(
                command(
                    engine, "exec", wall, "ipset", "test", group, ip, required=False
                ).returncode
                == 0
                for group in sets
                if ":" not in group
            )

        post("crowdsecurity/http-probing", "127.0.0.43")
        time.sleep(3)
        print("set creati", exe(wall, "ipset", "list", "-n"))
        assert probe() == ["200 False", "200 False"]
        post(scenario)
        time.sleep(3)
        print(
            "web",
            probe(),
            [(d["type"], d["duration"]) for d in lab_records()],
            blocked("127.0.0.42"),
        )

        assert probe() == ["429 True", "200 False"] and not blocked("127.0.0.42")
        row = next(d for d in decisions(cli) if d["type"] == "throttle")
        severe = next(d for d in decisions(cli) if d["type"] == "ban")
        try:
            revoke(cli, severe["id"], "127.0.0.43")
        except ValueError as err:
            assert "refusing" in str(err)
        else:
            raise AssertionError("ban rimosso")
        revoke(cli, row["id"], "127.0.0.42")
        time.sleep(3)
        assert probe() == ["200 False", "200 False"]
        for n in range(len(W["durations"]) - 1):
            post(scenario)
            print("recidiva", [(d["type"], d["duration"]) for d in lab_records()])
        post("crowdsecurity/http-probing", "127.0.0.43")
        time.sleep(3)
        print(
            "grave",
            [(d["type"], d["duration"]) for d in lab_records()],
            blocked("127.0.0.43"),
        )
        assert blocked("127.0.0.43") and not blocked("127.0.0.42")
        payload = exe(py, "cat", "/tmp/notices")
        assert b"127.0." not in payload and all(
            ("throttle | " + d + "\n").encode() in payload for d in W["durations"]
        )
        post("crowdsecurity/http-probing")
        time.sleep(3)
        assert blocked("127.0.0.42")
        assert any(
            d["type"] == "ban" and d["value"] == "127.0.0.42" for d in decisions(cli)
        )
        print("Blocco grave sullo stesso indirizzo confermato")
        assert b"throttle" in exe(py, "cat", "/tmp/notices") and b"ban" in exe(
            py, "cat", "/tmp/notices"
        )

    except Exception:
        for c in created:
            raw = exe(c, "tail", "-n", "6", "/tmp/test.log", required=False).decode()
            for line in raw.splitlines():
                if re.search(
                    "error|fatal|failed|invalid|unable|unknown", line, re.IGNORECASE
                ):
                    print(c, re.sub(r"[a-zA-Z0-9_=-]{22,}", "***", line)[:240])
        raise
    finally:
        for c in reversed(created):
            pod("rm", "-f", "-t", "1", c, required=False)
        assert not pod("ps", "-a", "--filter", "name=" + prefix, "-q").strip()
        print("Laboratorio rimosso")
