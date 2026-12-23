"""Resolve profiles and optional UI mounts from a single Compose manifest."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

FILE = Path("docker-compose.yml")
ENV = Path(".env")
ROOT = Path(__file__).resolve().parents[1]


def fail(message):
    raise SystemExit(message)


def profile_table(text):
    """The first profile in each inline list is the stable service catalog role."""
    rows = {}
    section = False
    service = None
    for line in text.splitlines():
        if line and not line.startswith((" ", "#")):
            section = line == "services:"
        if not section:
            continue
        header = re.fullmatch(r"  ([a-z0-9-]+):\s*", line)
        if header:
            service = header[1]
            rows[service] = []
        match = re.fullmatch(r"    profiles:\s*\[([a-z0-9, -]+)\]\s*", line)
        if match and service:
            rows[service] = [p.strip() for p in match[1].split(",")]
    if not rows or not all(rows.values()) or len({v[0] for v in rows.values()}) != len(rows):
        fail("Ogni servizio deve dichiarare profiles: [ruolo, ...] su una riga.")
    return rows


def selection(table, args, default="demo"):
    if args:
        labels = list(args)
    else:
        text = ENV.read_text() if ENV.exists() else ""
        for key in ("COMPOSE_PROFILES","PDM_PROFILES"):
            values = re.findall(r"(?m)^[ \t]*(?:export[ \t]+)?"+key+r"[ \t]*=([^\n]*)", text)
            if len(values)>1:
                fail(key+" è presente più volte.")
            if key in os.environ or values:
                raw = os.environ.get(key, values[0] if values else "").split("#",1)[0].strip()
                default = raw.strip("'\"") or default
                break
        labels = default.split(",")
    invalid = set(labels) - set().union(*table.values())
    if invalid:
        fail("Profilo non riconosciuto. Verifica COMPOSE_PROFILES e usa virgole senza spazi.")
    if "demo" in labels and len(set(labels))>1:
        fail("Usa demo da sola. Per aggiungere servizi usa modem-ui o modem.")
    return list(dict.fromkeys(labels))


def roles_for(table, labels):
    return {key: values[0] for key,values in table.items() if set(labels).intersection(values)}


def capabilities(labels, roles):
    features = set(labels)-{"demo","full"}
    if "modem-ui" not in roles:
        return set()
    for service,feature in [("sms-service","sms"),("telephone-service","voice"),
                            ("self-healing","recovery"),("crowdsec","security"),
                            ("crowdsec-firewall-bouncer","firewall")]:
        if service in roles:
            features.add(feature)
    if "sms" in features:
        features.add("qmi")
    if features.intersection({"qmi","voice"}) or "full" in labels:
        features.add("modem")
    if features.intersection({"security","recovery"}) or ("full" in labels):
        features.add("management")
    return features


def stage(name, source):
    directory = Path(".runtime")
    if directory.is_symlink():
        fail("Directory .runtime non valida.")
    directory.mkdir(mode=0o700,exist_ok=True)
    directory.chmod(0o700)
    path = directory/name
    with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
        f.write(source.read_bytes())
        os.fchmod(f.fileno(),0o644)
    os.replace(f.name,path)
    return "./"+str(path)


def registry(roles, command):
    awk = Path("config/catalog.awk")
    catalog = Path("local/services.env")
    if not catalog.is_file():
        catalog = Path("config/services.env")
    os.environ["PDM_MODULES"] = ",".join(sorted(roles.values()))
    data = sp.check_output(["awk","-f",awk,catalog],text=True)
    if command=="catalog":
        print(data,end="")
        return
    for line in data.splitlines():
        role,physical,*_ = line.split("|")
        os.environ["PDM_NAME_"+role.upper().replace("-","_")] = physical
    os.environ["PDM_CATALOG_REV"] = hashlib.sha256(awk.read_bytes()+catalog.read_bytes()).hexdigest()[:16]
    for key,name,source in [("PDM_AWK_FILE","catalog.awk",awk),("PDM_SERVICES_FILE","services.env",catalog)]:
        path = "./"+str(source)
        if command in ("up","apply"):
            path = stage(name,source)
        os.environ[key] = path


class Compose:
    def __init__(self, labels):
        engine = os.getenv("PDM_ENGINE","docker")
        if engine not in ("docker","podman"):
            fail("PDM_ENGINE deve essere docker o podman.")
        self.engine = engine
        self.argv = [engine,"compose","-f",str(FILE)]
        self.overlay = None
        os.environ["COMPOSE_PROFILES"] = ",".join(labels)

    def call(self,*args,read=False):
        result = sp.run([*self.argv,*args],text=True,check=True,input=self.overlay,
                        stdout=sp.PIPE if read else None)
        return result.stdout

    def model(self):
        return json.loads(self.call("config","--format","json",read=True))

    def dashboard(self, features):
        # Only the selected parts of x-pdm-ui are merged. Never mount host
        # devices, engine socket or the Android package in the default demo.
        extra = {}
        if features.intersection({"modem","qmi","management","sms","apk"}):
            sections = self.model()["x-pdm-ui"]
            ui = {}
            for name in sorted(features.intersection(sections)):
                for key, value in sections[name].items():
                    if isinstance(value,list):
                        ui.setdefault(key,[]).extend(value)
                    else:
                        ui.setdefault(key,{}).update(value)
            extra["services"] = {"modem-ui":ui}
            if "modem" in features:
                extra["volumes"] = {"dashboard":{"name":"pi-modem_live_dashboard"}}
            self.argv.extend(["-f","-"])
            self.overlay = json.dumps(extra).replace("$","$$")


def validate(services):
    # Compose interpolates inactive profiles too. Require only active credentials.
    required = {
        "postgresql":{"POSTGRES_PASSWORD":"PDM_PG_PASSWORD"},
        "server":{"AUTHENTIK_SECRET_KEY":"PDM_AUTHENTIK_SECRET"},
        "worker":{"AUTHENTIK_SECRET_KEY":"PDM_AUTHENTIK_SECRET"},
        "crowdsec-firewall-bouncer":{"CROWDSEC_API_KEY":"PDM_BOUNCER_KEY"},
        "netbird-dashboard":{"NETBIRD_MGMT_API_ENDPOINT":"PDM_VPN_HOST",
                             "AUTH_AUTHORITY":"PDM_OIDC_ISSUER","AUTH_CLIENT_ID":"PDM_OIDC_CLIENT"},
        "netbird-relay":{"NB_EXPOSED_ADDRESS":"PDM_RELAY_HOST","NB_AUTH_SECRET":"PDM_RELAY_SECRET"},
        "netbird-proxy":{"NB_PROXY_DOMAIN":"PDM_SHARING_DOMAIN","NB_PROXY_TOKEN":"PDM_PROXY_TOKEN",
                         "NB_PROXY_MANAGEMENT_ADDRESS":"PDM_VPN_HOST"},
    }
    missing = set()
    for name in services.keys() & required.keys():
        env = services[name]["environment"]
        for key,var in required[name].items():
            if (env.get(key) or "").strip() in ("","https://","rels://:443"):
                missing.add(var)
    if missing:
        fail("Valori richiesti dai profili selezionati: "+", ".join(sorted(missing)))


def tracked(engine, project, table):
    """Inspect project labels only. Never remove unrelated containers or volumes."""
    fmt = '{{.ID}} {{.Label "com.docker.compose.service"}} {{.State}}'
    if engine=="podman":
        fmt = '{{.ID}} {{index .Labels "com.docker.compose.service"}} {{.State}}'
    lines = sp.check_output([engine,"ps","-a","--filter","label=com.docker.compose.project="+project,
                             "--format",fmt],text=True)
    return {row[1]: (row[0], row[2]) for line in lines.splitlines()
            if len(row:=line.split())==3 and row[1] in table}


def reconcile(cli, model, table, apply):
    states = tracked(cli.engine,model["name"],table)
    enabled = set(model["services"])
    running = {s for s,(_,state) in states.items() if state in ("running","restarting","paused")}
    stop = sorted(running-enabled)
    print("Da avviare:",", ".join(sorted(enabled-running)) or "—")
    print("Da fermare:",", ".join(stop) or "—",flush=True)
    if apply:
        cli.call("up","-d","--build")
        if stop:
            sp.run([cli.engine,"stop",*[states[s][0] for s in stop]],check=True)


def main():
    os.chdir(ROOT)
    command, *args = sys.argv[1:]
    table = profile_table(FILE.read_text())
    if command=="apply" and (args or not ENV.is_file() or "COMPOSE_PROFILES" in os.environ or "PDM_PROFILES" in os.environ):
        fail("apply richiede la selezione del file .env. Usa plan per simulare altre selezioni.")
    labels = selection(table,args,default="" if command=="apply" else "demo")
    roles = roles_for(table,labels)
    features = capabilities(labels,roles)
    registry(roles,command)
    if command=="catalog":
        return
    os.environ["PDM_SELECTED"] = ",".join(sorted(features))
    os.environ["PDM_VOICE_TARGET"] = "127.0.0.1:5000" if "telephone-service" in roles else "127.0.0.1:1"
    cli = Compose(labels)
    cli.dashboard(features)
    if labels!=["demo"] and Path("local/override.yaml").is_file():
        cli.argv.extend(["-f","local/override.yaml"])
    if command in ("down","ps","logs","build","list"):
        cli.call(*{"down":["down"],"ps":["ps"],"logs":["logs","--tail=80"],
                   "build":["build"],"list":["config","--services"]}[command])
        return
    model = cli.model()
    services = model["services"]
    if (services.keys() & table.keys()) != roles.keys():
        fail("I profili risolti da Compose non corrispondono alla selezione.")
    validate(services)
    if command=="doctor":
        from doctor import problems
        issues = list(problems(services))
        if issues:
            fail("\n".join(issues))
        print(f"Configurazione verificata per {len(services)} servizi.")
    if command=="up":
        cli.call("up","-d","--build")
    if command in ("plan","apply"):
        reconcile(cli,model,table,command=="apply")


if __name__=="__main__":
    try:
        main()
    except sp.CalledProcessError as e:
        sys.exit(e.returncode)
    except (OSError,ValueError,KeyError) as e:
        fail("Verifica il motore Compose, i profili e i file locali: "+type(e).__name__)
