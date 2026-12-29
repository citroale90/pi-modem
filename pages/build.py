"""Build the standalone, read-only Pi Modem demo in a fresh directory."""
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
          "frame-src 'none'; object-src 'none'")


def features():
    # Keep the same operator, interfaces, signals and normalisation as local demo mode.
    now = 86400
    sample = demo.sample(now)
    demo.normalize(sample)
    data = {
        "sample": sample,
        "points": demo.history(now, 720, 5),
        "day": demo.day(now),
        "system": demo.system(),
        "network": demo.network("wwan0", "eth0"),
    }
    template = (HERE / "preview.js").read_text(encoding="utf-8")
    return template.replace("__SAMPLES__", json.dumps(data, separators=(",", ":"), allow_nan=False))


def build(target):
    doc = (STATIC / "index.html").read_text(encoding="utf-8")
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit("Choose an empty directory for the demo")
    written = set()

    def asset(match):
        name = match[1]
        if name not in ASSETS:
            raise ValueError(f"Unreviewed asset {name}")
        content = features().encode() if name == "features.js" else (STATIC / name).read_bytes()
        (target / name).write_bytes(content)
        written.add(name)
        return "./" + name + "?v=" + sha256(content).hexdigest()[:16]

    doc = re.sub(r'(?<=")/([\w.-]+\.(?:css|js))(?:\?[^"]*)?(?=")', asset, doc)
    if written != ASSETS:
        raise ValueError(f"Check dashboard asset list: {ASSETS ^ written}")
    doc = doc.replace('<meta charset="utf-8">', '<meta charset="utf-8">'
                      f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">'
                      '<meta name="referrer" content="no-referrer">'
                      '<link rel="icon" href="data:,">')
    doc = doc.replace("<title>Pi Modem</title>", "<title>Pi Modem · Demo</title>")
    doc = doc.replace('href="/download/pi-modem.apk"', '').replace('data-src="/telefono/?embedded=1"', '')
    (target / "index.html").write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 -IB pages/build.py <empty-output-directory>")
    build(Path(sys.argv[1]))
