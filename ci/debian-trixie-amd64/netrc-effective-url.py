#!/usr/bin/env python3
"""Installed check for the fixed CURLINFO_EFFECTIVE_URL behavior.

Uses synthetic .netrc credentials and one loopback HTTP relative redirect.
The effective URL must be the credential-free redirect target.
"""
import base64
import http.server
import os
import pathlib
import subprocess
import tempfile


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        self.server.seen.append((path, self.headers.get("Authorization")))
        if path == "/start":
            code = 301
            location = "landed"
        elif path == "/landed":
            code = 200
            location = None
        else:
            code = 404
            location = None
        self.send_response(code)
        if location is not None:
            self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def log_message(self, *_args):
        return


def load_netrc(path):
    line = path.read_text(encoding="utf-8")
    if line.count("\n") != 1 or not line.endswith("\n"):
        raise SystemExit("netrc fixture must be one loopback machine entry")
    parts = line[:-1].split(" ")
    if (len(parts) != 6 or parts[:3] != ["machine", "127.0.0.1", "login"]
            or parts[4] != "password"):
        raise SystemExit("netrc fixture must name only 127.0.0.1")
    user, password = parts[3], parts[5]
    if not user or not password or any(mark in user + password for mark in (":", "@", "/", " ")):
        raise SystemExit("synthetic netrc login is not usable")
    return user, password


def main():
    root = pathlib.Path(__file__).resolve().parents[2]
    user, password = load_netrc(root / "tests/fixtures/netrc-loopback")
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.seen = []
    if server.server_address[0] != "127.0.0.1":
        server.server_close()
        raise SystemExit("listener is not loopback")
    port = server.server_address[1]
    serving = False
    try:
        import threading
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        serving = True
        with tempfile.TemporaryDirectory(prefix="netrc-effective-url-") as work:
            netrc_path = pathlib.Path(work) / "netrc"
            netrc_path.write_text(
                f"machine 127.0.0.1 login {user} password {password}\n",
                encoding="utf-8",
            )
            netrc_path.chmod(0o600)
            url = f"http://127.0.0.1:{port}/start"
            env = os.environ.copy()
            env["HOME"] = work
            env["CURL_HOME"] = work
            proc = subprocess.run(
                [
                    "curl", "--silent", "--show-error", "--fail",
                    "--max-time", "10", "--max-redirs", "1",
                    "--proto", "=http", "--proto-redir", "=http",
                    "--netrc-optional", "--netrc-file", str(netrc_path),
                    "-L", "-o", "/dev/null", "-w", "%{url_effective}", url,
                ],
                text=True, capture_output=True, timeout=15, env=env, check=False,
            )
        if proc.returncode != 0:
            raise SystemExit(f"installed curl transfer failed: {proc.returncode}")
        expected_auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        if [item[0] for item in server.seen] != ["/start", "/landed"]:
            raise SystemExit("loopback relative redirect was not followed")
        if any(item[1] != expected_auth for item in server.seen):
            raise SystemExit("synthetic netrc credentials were not applied on loopback")
        effective = proc.stdout.strip()
        expected = f"http://127.0.0.1:{port}/landed"
        host = effective.split("://", 1)[-1].split("/", 1)[0]
        if (user in effective or password in effective or "@" in host
                or not effective.startswith("http://127.0.0.1:")):
            raise SystemExit("effective URL contains userinfo")
        if effective != expected:
            raise SystemExit(f"effective URL is not the credential-free redirect target: {effective}")
        print(f"PASS installed CVE-2026-94266 effective-url omits userinfo {effective}")
    finally:
        if serving:
            server.shutdown()
            thread.join(timeout=2)
        server.server_close()


if __name__ == "__main__":
    main()
