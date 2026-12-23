#!/usr/bin/env python3
"""Upload and enable the LocalAI CN Sources add-on on a running LocalAI.

This uses LocalAI's local-file add-on install route, the same flow as the
web UI's "Install from file":

  POST /api/addons/files                     (multipart zip)
  POST /api/addons/host-grants/preview
  POST /api/addons/host-grants/install
  POST /api/addons/apps/cn-sources/start

Usage:
    python scripts/install_addon.py --url http://localhost:6547
    python scripts/install_addon.py --zip release/cn-sources-0.1.1-linux-amd64.zip

With sign-in off, LocalAI may lock browser-side add-on grants. If the install
is refused with no_auth, temporarily start LocalAI with
LOCALAI_ADDON_HOST_UI_GRANTS_WITHOUT_AUTH=true, run this script, then restart
without the flag. This add-on requests no host operations, so an unmodified
instance normally accepts it.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON_ID = "cn-sources"
HEADERS = {
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
}


class Client:
    def __init__(self, base: str, api_key: str = "") -> None:
        self.base = base.rstrip("/")
        self.api_key = api_key

    def call(self, method: str, path: str, body=None, headers=None):
        data = None
        h = dict(HEADERS)
        if headers:
            h.update(headers)
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path}: HTTP {exc.code}: {detail[:800]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{method} {path}: {exc.reason}") from exc

    def upload(self, path: Path):
        boundary = "----cnsrc" + uuid.uuid4().hex
        chunks = [
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
                "Content-Type: application/zip\r\n\r\n"
            ).encode("utf-8"),
            path.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode("ascii"),
        ]
        h = dict(HEADERS)
        h["X-LocalAI-Confirm"] = "inspect-file"
        h["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            self.base + "/api/addons/files",
            data=b"".join(chunks),
            headers=h,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"upload: HTTP {exc.code}: {detail[:800]}") from exc


def find_zip(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise SystemExit(f"zip not found: {path}")
        return path
    zips = sorted((ROOT / "release").glob(f"{ADDON_ID}-*.zip"))
    if not zips:
        raise SystemExit("no add-on zip; run scripts/package_addon.py first")
    return zips[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:6547", help="LocalAI base URL (default: %(default)s)")
    parser.add_argument("--api-key", default="", help="LocalAI API key, if authentication is enabled")
    parser.add_argument("--zip", default=None, help="add-on zip path (default: newest in release/)")
    args = parser.parse_args(argv)

    client = Client(args.url, args.api_key)
    zip_path = find_zip(args.zip)

    try:
        apps = (client.call("GET", "/api/addons/apps") or {}).get("apps", [])
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    current = next((a for a in apps if a.get("id") == ADDON_ID), None)
    if current:
        client.call("POST", "/api/addons/dispatch", {
            "addonId": ADDON_ID,
            "operationId": f"uninstall-{ADDON_ID}-{uuid.uuid4().hex[:8]}",
            "generation": current["generation"],
            "action": "uninstall",
            "arguments": {},
        })
        print(f"[-] uninstalled previous {ADDON_ID} (generation {current['generation']})")

    view = client.upload(zip_path)
    file_id = view["fileId"]
    digest = "sha256:" + view["sha256"]
    preview = client.call("POST", "/api/addons/host-grants/preview", {
        "sourceId": "local-file",
        "addonId": ADDON_ID,
        "version": file_id,
    })
    result = client.call("POST", "/api/addons/host-grants/install", {
        "operationId": f"install-{ADDON_ID}-{uuid.uuid4().hex[:8]}",
        "action": "install",
        "sourceId": "local-file",
        "addonId": ADDON_ID,
        "version": file_id,
        "approve": {
            "digest": digest,
            "ops": [],
            "revision": preview["revision"],
            "nonce": preview["nonce"],
        },
    }, {"X-LocalAI-Confirm": f"{ADDON_ID}@{digest}"})
    generation = result.get("Generation", result.get("generation"))
    if generation is None:
        raise RuntimeError(f"install returned no generation: {result}")
    client.call("POST", f"/api/addons/apps/{ADDON_ID}/start", {
        "operationId": f"enable-{ADDON_ID}-{uuid.uuid4().hex[:8]}",
        "generation": generation,
    })
    print(f"[+] installed and enabled {zip_path.name} (generation {generation})")
    print(f"    open http://localhost:6547/app/addons/{ADDON_ID}/setup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
