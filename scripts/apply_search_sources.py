#!/usr/bin/env python3
"""Install the two CN model-search add-ons and make them the active sources.

LocalAI's built-in Hugging Face search hardcodes https://huggingface.co/api/models
and ignores HF_ENDPOINT, so it cannot use hf-mirror. This script installs a
hf-mirror search add-on and a ModelScope search add-on from the zips in dist/,
then disables the built-in source in /api/models/search/sources.

With sign-in off, LocalAI locks browser-side add-on grants. Temporarily start
it with LOCALAI_ADDON_HOST_UI_GRANTS_WITHOUT_AUTH=true, run this script, then
restart without the flag; the installed add-ons keep working.

Usage:
    python scripts/apply_search_sources.py --url http://localhost:6547
"""

from __future__ import annotations

import argparse
import json
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDONS = ("hf-mirror-search", "modelscope-search")
SOURCES = ("hf-mirror", "modelscope")
HEADERS = {
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
}


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body=None, headers=None):
        data = None
        h = dict(HEADERS)
        if headers:
            h.update(headers)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(
            self.base + path, data=data, headers=h, method=method
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read())

    def upload(self, path: Path):
        boundary = "----cn" + uuid.uuid4().hex
        chunks = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'.encode(),
            b"Content-Type: application/zip\r\n\r\n",
            path.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        h = dict(HEADERS)
        h["X-LocalAI-Confirm"] = "inspect-file"
        h["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        req = urllib.request.Request(
            self.base + "/api/addons/files",
            data=b"".join(chunks),
            headers=h,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:6547")
    args = ap.parse_args()
    client = Client(args.url)

    installed = client.call("GET", "/api/addons/apps")["apps"]
    for addon in ADDONS:
        current = next((a for a in installed if a["id"] == addon), None)
        if current:
            client.call("POST", "/api/addons/dispatch", {
                "addonId": addon,
                "operationId": f"uninstall-{addon}-{uuid.uuid4().hex[:8]}",
                "generation": current["generation"],
                "action": "uninstall",
                "arguments": {},
            })
            print(f"[-] uninstalled {addon} (generation {current['generation']})")

    for addon in ADDONS:
        zips = sorted((ROOT / "dist" / "addons").glob(f"{addon}-*.zip"))
        if not zips:
            raise SystemExit(f"no add-on zip for {addon}; run the build first")
        zip_path = zips[-1]
        view = client.upload(zip_path)
        digest = "sha256:" + view["sha256"]
        preview = client.call("POST", "/api/addons/host-grants/preview", {
            "sourceId": "local-file", "addonId": addon, "version": view["fileId"],
        })
        result = client.call("POST", "/api/addons/host-grants/install", {
            "operationId": f"install-{addon}-{uuid.uuid4().hex[:8]}",
            "action": "install",
            "sourceId": "local-file",
            "addonId": addon,
            "version": view["fileId"],
            "approve": {
                "digest": digest,
                "ops": [],
                "revision": preview["revision"],
                "nonce": preview["nonce"],
            },
        }, {"X-LocalAI-Confirm": f"{addon}@{digest}"})
        client.call("POST", f"/api/addons/apps/{addon}/start", {
            "operationId": f"enable-{addon}-{uuid.uuid4().hex[:8]}",
            "generation": result["Generation"],
        })
        print(f"[+] installed and enabled {zip_path.name}")

    overview = client.call("PUT", "/api/models/search/sources", {
        "enabled": list(SOURCES),
    })
    print("enabled search sources:", overview["enabled"])
    print("running:", [(s["id"], s["running"]) for s in overview["sources"]])


if __name__ == "__main__":
    main()
