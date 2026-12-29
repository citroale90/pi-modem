"""Cache only content-addressed presentation assets, never dashboard data."""
from hashlib import sha256
from pathlib import Path
import re
from fastapi.responses import HTMLResponse


class Bundle:
    def __init__(self, path):
        self.versions = {}
        root = Path(path)
        doc = (root / "index.html").read_text(encoding="utf-8")

        def rewrite(match):
            name = match[1]
            asset = root / name[1:]
            # features.js is generated at request time, outside the static tree.
            if name == "/features.js" or not asset.is_file():
                return match[0]
            self.versions[name] = sha256(asset.read_bytes()).hexdigest()[:24]
            return self.url(name)

        self.index = re.sub(
            r'(?<=["\'])(/[A-Za-z0-9_-]+\.(?:css|js))(?:\?v=[a-zA-Z0-9_.-]+)?(?=["\'])',
            rewrite, doc
        )

    def url(self, name):
        return name + "?v=" + self.versions[name]

    def policy(self, request, status):
        tag = self.versions.get(request.url.path)
        if (tag and request.method in ("GET", "HEAD") and status in (200, 304)
                and request.url.query == "v=" + tag):
            return "private, max-age=31536000, immutable"
        return "no-store"

    def install(self, app):
        @app.api_route("/", methods=["GET", "HEAD"])
        @app.api_route("/index.html", methods=["GET", "HEAD"])
        async def home():
            return HTMLResponse(self.index)
