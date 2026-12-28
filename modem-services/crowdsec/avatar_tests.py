"""Synthetic Caddy requests. cscli explain only, no network requests."""

import json
import time


def verify(sec, mail):
    def log(uri, status=499, method="GET", host=None):
        return json.dumps(
            {
                "ts": time.time(),
                "level": "info",
                "logger": "http.log.access",
                "msg": "handled request",
                "request": {
                    "remote_ip": "192.0.2.65",
                    "client_ip": "192.0.2.65",
                    "remote_port": "11301",
                    "proto": "HTTP/2.0",
                    "method": method,
                    "host": host or mail["hostname"],
                    "uri": uri,
                    "headers": {"User-Agent": ["Mozilla/5.0 (Android)"]},
                },
                "status": status,
                "size": 0,
                "duration": 0.1,
            }
        )

    base = "/apps/mail/api/avatars/url/"
    valid = base + "demo-test.7%40example.com"

    def cases():
        yield log(valid), True, True, False
        yield log(base + "codice_1%40example.org", 200), True, True, False
        yield log(base + "abc%40sub.example.org", 304), True, True, False
        yield log(valid, 404), False, True, True
        yield log(valid, 403), False, True, True
        yield log(valid, 401), False, True, False
        yield log(valid, 400), False, True, True
        yield log(valid, 500), False, True, False
        yield log(valid, 200, "HEAD"), False, True, False
        yield log(valid, 200, "POST"), False, False, False
        yield (
            log(
                valid,
                200,
                host="negative.invalid"
                if mail["hostname"] != "negative.invalid"
                else "other.invalid",
            ),
            False,
            True,
            False,
        )
        yield log(valid + "?size=64", 200), False, True, False
        yield log(base + "demo", 200), False, True, False
        yield log("/apps/mail/api/messages/654", 200), False, True, False
        yield (
            log("/apps/mail/api/avatars/url/abc%40example.com/other", 200),
            False,
            True,
            False,
        )
        yield (
            log("/apps/mail/api/avatars/altro/abc%40example.com", 200),
            False,
            True,
            False,
        )
        yield log(valid, 204), True, True, False
        yield log(valid + "?size=64", 204), False, True, False
        yield log(valid, 204, "POST"), False, False, False
        yield (
            log(
                valid,
                204,
                host="negative.invalid"
                if mail["hostname"] != "negative.invalid"
                else "other.invalid",
            ),
            False,
            True,
            False,
        )
        yield (
            log("/remote.php/dav/files/demo/documento", 207, "PROPFIND"),
            False,
            False,
            False,
        )
        yield (
            log("/remote.php/dav/files/demo/documento", 401, "PROPFIND"),
            False,
            False,
            False,
        )
        yield log("/core/preview?fileId=123", 200), False, True, False
        yield log("/login", 401, "POST"), False, False, False
        yield log("/login", 403, "POST"), False, False, True
        # No exemption is granted to normal app routes, including DAV.
        for path in (
            "/remote.php/dav/files/demo/",
            "/core/preview",
            "/apps/mail/api/messages/77",
            "/api/assets/42",
            "/api/states/light.demo",
            "/api/peers",
            "/api/sync",
            "/jmap/mail",
        ):
            yield log(path, 200), False, True, False
            yield log(path, 403), False, True, True
        for n in range(33):
            yield (
                log(base + "nocontent" + str(n) + "%40example.org", 204),
                True,
                True,
                False,
            )
        for n in range(70):
            yield (
                log(
                    base + "contact" + str(n) + "%40example.org", 499 if n % 2 else 200
                ),
                True,
                True,
                False,
            )

    suite = list(cases())

    def check_cases():
        raw = ("\n".join(x[0] for x in suite) + "\n").encode()
        cmd = 'f=$(mktemp); trap \'rm -f "$f"\' EXIT; cat > "$f"; cscli explain --color no --only-successful-parsers -v -t caddy --file "$f"'
        r = sec("sh", "-ec", cmd, inp=raw)
        lines = r.decode().split("line: {")[1:]
        print("eventi", len(lines), flush=True)
        if len(lines) != len(suite):
            raise RuntimeError("formato")
        by_input = {s.splitlines()[0]: s for s in lines}
        lines = [by_input[line[1:]] for line, *_ in suite]
        wrong = []
        for n, (s, (_, match, crawl, probe)) in enumerate(zip(lines, suite)):
            expected = match
            actual = (
                "parser success" in s,
                ("local/" + mail["parser"]) in s,
                "crowdsecurity/http-crawl-non_statics" in s,
                "crowdsecurity/http-probing" in s,
                "false -> true" in s and "static_ressource : false -> true" in s,
            )
            target = (True, expected, crawl and not expected, probe, expected)
            if actual != target:
                wrong.append((n, actual, target))
        print("errori", len(wrong), wrong[:3], flush=True)
        if wrong:
            raise RuntimeError("test non superati")
        print("test OK", len(suite), "avatar riclassificati", sum(x[1] for x in suite))

    check_cases()
