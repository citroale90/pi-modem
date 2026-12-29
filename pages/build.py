"""Build the standalone, simulated Pi Modem demo in a fresh directory."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
UI = HERE.parent / "modem-services/services/modem-ui"
STATIC = UI / "static"
sys.path.insert(0, str(UI))
import demo_source as demo

# Only the assets used by the dashboard. Never publish the checkout or a volume.
ASSETS = {
    "styles.css", "radio.css", "console.css", "theme.js", "features.js",
    "modules.js", "app.js", "radio.js", "sqm.js", "insights.js",
    "telephone.js", "console.js",
}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
          "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; "
          "frame-src 'self'; object-src 'none'")


def features():
    # Keep the same operator, interfaces, signals and normalisation as local demo mode.
    now = 86400
    sample = demo.sample(now)
    demo.normalize(sample)
    data = {
        "map": json.loads((STATIC / "world-countries.json").read_text()),
        "sample": sample,
        "points": demo.history(now, 720, 5),
        "day": demo.day(now),
        "system": demo.system(),
        "network": demo.network("wwan0", "eth0"),
    }
    template = (HERE / "preview.js").read_text(encoding="utf-8")
    template = (HERE / "data.js").read_text() + "\n" + template
    return template.replace("__SAMPLES__", json.dumps(data, separators=(",", ":"), allow_nan=False))


def build(target):
    doc = (STATIC / "index.html").read_text(encoding="utf-8")
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit("Choose an empty directory for the demo")
    written = set()

    def resource(name, content):
        (target / name).write_bytes(content)
        return "./" + name + "?v=" + sha256(content).hexdigest()[:16]

    def asset(match):
        name = match[1]
        if name not in ASSETS:
            raise ValueError(f"Unreviewed asset {name}")
        content = features().encode() if name == "features.js" else (STATIC / name).read_bytes()
        written.add(name)
        if name == "telephone.js":
            content = content.replace(b"/panel-phone.css", b"./panel-phone.css")
            content = content.replace(b"'security','diagnostics'", b"'security','reliability','diagnostics'")
        if name.endswith(".js"):
            content = content.replace(b"DisplayNames(['it']", b"DisplayNames([document.documentElement.lang]")
            content = content.replace(b"traffico reale", b"traffico simulato")
            content = content.replace(" La connessione verrà interrotta temporaneamente.".encode(), b"")
            content = content.replace(b"Chiamate perse", b"Demo")
            content = content.replace(b"pi-modem.positions.v1", b"pdm-demo-positions-v1")
            content = content.replace(b"SMS inviato", b"Demo SMS")
            content = content.replace(b"'it-IT'", b"(document.documentElement.lang==='en'?'en-GB':'it-IT')")
        return resource(name, content)

    doc = re.sub(r'(?<=")/([\w.-]+\.(?:css|js))(?:\?[^"]*)?(?=")', asset, doc)
    if written != ASSETS:
        raise ValueError(f"Check dashboard asset list: {ASSETS ^ written}")
    doc = doc.replace('<meta charset="utf-8">', '<meta charset="utf-8">'
                      f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">'
                      '<meta name="referrer" content="no-referrer">'
                      '<link rel="icon" href="data:,">')
    doc = doc.replace("<title>Pi Modem</title>", "<title>Pi Modem · Demo</title>")
    doc = doc.replace('href="/download/pi-modem.apk"', '').replace('allow="microphone; autoplay; speaker-selection"', '')
    doc = doc.replace("La prova usa dati della SIM e può rallentare la linea.", "Simulazione nel browser. Nessun consumo di dati sulla SIM.")
    doc = doc.replace("<h1>Pi Modem</h1>", "<h1>Pi Modem · Demo</h1>")
    doc = doc.replace('Dal modem · Ookla CLI', 'Simulazione nel browser')
    doc = re.sub('Ruota la mensola,.*?in questo browser[.]',
                 'Scegli un angolo per registrare 30 secondi di misure simulate in questo browser.', doc)
    doc = doc.replace('autocomplete="tel"', 'autocomplete="off"')
    phone_dir = UI.parent / "telephone-service/web"
    phone = (phone_dir / "index.html").read_text()
    phone = re.sub(r'<script [^>]+></script>', '', phone)
    phone = phone.replace('<head>', f'<head><meta http-equiv="Content-Security-Policy" content="{POLICY}">')
    phone = phone.replace('href="/"','href="./"').replace('style.css','phone.css')
    phone = re.sub(r'<aside class="audio-sidebar".*?</aside>', (HERE/"audio.html").read_text(), phone, flags=re.S)
    phone = re.sub(r'<audio .*?</footer>', '', phone, flags=re.S)
    phone = re.sub(r'<div class="contact-tools">.*?<div id="contacts"', '<div id="contacts"', phone, flags=re.S)
    phone = re.sub(r'autocomplete="(tel|name)"', 'autocomplete="off"', phone)
    phone = phone.replace('__TELEPHONE_BUILD__', 'demo')
    resource("phone.css",(phone_dir / "style.css").read_bytes())
    resource("panel-phone.css",(STATIC / "panel-phone.css").read_bytes())

    def script(name):
        return '<script src="' + resource(name, (HERE/name).read_bytes()) + '"></script>'

    language = script("language.js")
    pairs = [row.split("=", 1) for row in (HERE/"en.txt").read_text().splitlines() if row]
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Check duplicate English phrases")
    source = (HERE/"english.js").read_text().replace("__ENGLISH__", json.dumps(pairs))
    english = '<script src="' + resource("english.js", source.encode()) + '"></script>'
    phone_js = script("phone.js")
    css = resource("preview.css", (HERE/"preview.css").read_bytes())
    for lang in ("en", "it"):
        translate = english if lang == "en" else ""
        frame = "phone-" + lang + ".html"
        subpage = phone.replace('lang="it"', f'lang="{lang}"').replace('</head>', translate + '</head>')
        resource(frame, subpage.replace('</body>', phone_js + '</body>').encode())
        page = doc.replace('lang="it"', f'lang="{lang}"').replace('/telefono/?embedded=1', "./"+frame)
        page = page.replace('</head>', language + translate + f'<link rel="stylesheet" href="{css}"></head>')
        resource("index.html" if lang == "en" else "it.html", page.encode())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 -IB pages/build.py <empty-output-directory>")
    build(Path(sys.argv[1]))
