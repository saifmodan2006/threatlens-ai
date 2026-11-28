"""Exercise an authorized public synthetic demonstration over verified HTTPS."""

import argparse
import json
import ssl
import time
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify(base, http=None, cafile=None):
    origin = urlsplit(base)
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.path not in ("", "/") or origin.query or origin.fragment:
        raise ValueError("Supply the authorized HTTPS origin")
    opener = build_opener(HTTPSHandler(context=ssl.create_default_context(cafile=cafile)), HTTPCookieProcessor(CookieJar()), NoRedirect())
    base = base.rstrip("/")

    def call(path, body=None, expected=200):
        request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type": "application/json", "Origin": base})
        try:
            response = opener.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise RuntimeError(f"{path} returned {response.status}, expected {expected}")
            return response.read(), response.headers

    if http:
        try:
            with opener.open(http.rstrip("/") + "/", timeout=10):
                raise RuntimeError("HTTP did not redirect to HTTPS")
        except HTTPError as redirect:
            with redirect:
                if redirect.code not in (301, 302, 307, 308) or redirect.headers.get("Location") != base + "/":
                    raise RuntimeError("HTTP did not redirect to the expected HTTPS origin") from redirect
    page, headers = call("/")
    if b"ThreatLens AI" not in page or "max-age=" not in headers.get("Strict-Transport-Security", ""):
        raise RuntimeError("The expected ThreatLens homepage or HSTS header is missing")
    call("/ready")
    call("/docs", expected=404)
    call("/api/v1/events?limit=1", expected=401)
    _, headers = call("/api/v1/auth/demo", {}, 201)
    cookie = headers.get("Set-Cookie", "")
    if not all(attribute in cookie for attribute in ("Secure", "HttpOnly", "Max-Age=3600")):
        raise RuntimeError("The demo did not issue the expected secure cookie")
    for _ in range(15):
        stored = json.loads(call("/api/v1/events?mode=synthetic&limit=1")[0])
        if stored["total"] == 720:
            break
        time.sleep(1)
    else:
        raise RuntimeError(f"Expected 720 synthetic events, got {stored['total']}")
    alerts = json.loads(call("/api/v1/alerts?severity=critical")[0])
    evidence = json.loads(call(f"/api/v1/alerts/{alerts[0]['id']}")[0])
    if not evidence["evidence"]["event_ids"]:
        raise RuntimeError("Expected linked alert evidence")
    report = json.loads(call("/api/v1/reports", {}, 201)[0])
    pdf, _ = call(f"/api/v1/reports/{report['id']}/download")
    if not pdf.startswith(b"%PDF"):
        raise RuntimeError("Expected a PDF report")
    for path in ("auth/register", "auth/login", "events/batch", "sources/upload", "replay/start"):
        call(f"/api/v1/{path}", {}, 403)
    call("/api/v1/auth/logout", {}, 204)
    call("/api/v1/events?limit=1", expected=401)
    print("Verified TLS, synthetic sign-in, 720 events, linked evidence, PDF download, blocked writes and session revocation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--http", help="Optional HTTP origin to test redirects")
    parser.add_argument("--ca-file", help="Optional trusted CA file for a local test instance")
    args = parser.parse_args()
    verify(args.origin, args.http, args.ca_file)
