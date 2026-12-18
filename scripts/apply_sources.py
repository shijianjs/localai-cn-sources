#!/usr/bin/env python3
"""Point a running LocalAI instance at the mirrored indexes in this repo.

It talks to LocalAI's own library-source API (/api/library/sources):
  1. disables the shipped default model/backend/add-on sources,
  2. adds (or re-enables) the localai-cn-* sources with their mirrors,
  3. prints the resulting source list.

Usage:
    python scripts/apply_sources.py                      # http://localhost:6547
    python scripts/apply_sources.py --url http://localhost:8080
    python scripts/apply_sources.py --dry-run
    python scripts/apply_sources.py --format library     # force library-format sources (master builds)
    python scripts/apply_sources.py --keep-official      # leave the official add-on source enabled

Notes:
  * Works without authentication in the default local-owner mode. If an API
    key is configured, pass --api-key or set LOCALAI_API_KEY.
  * LocalAI captures the model/backend gallery list at startup, so restart
    LocalAI after applying (the add-on catalog refreshes live).
  * LocalAI's API refuses a signature policy on an https:// add-on source, so
    the mirrored add-on source is added without requireSignature. The packages
    are still pinned by the digest in the index. See README for details.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

UA = "localai-cn-sources/1.0"


class APIError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message


class Client:
    def __init__(self, base_url: str, api_key: str = "", timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = None
        headers = {"Accept": "application/json", "User-Agent": UA}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                payload = json.loads(raw.decode("utf-8")) if raw else None
                return resp.status, payload
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            message = raw.decode("utf-8", errors="replace")
            try:
                parsed = json.loads(message)
                if isinstance(parsed, dict):
                    err = parsed.get("error")
                    if isinstance(err, dict) and err.get("message"):
                        message = str(err["message"])
                    elif parsed.get("message"):
                        message = str(parsed["message"])
            except Exception:
                pass
            raise APIError(exc.code, message) from exc
        except urllib.error.URLError as exc:
            raise APIError(0, f"cannot reach {self.base_url}: {exc.reason}") from exc


def load_metadata(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"metadata file not found: {path} (run scripts/generate.py first)")
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def choose_sources(meta: dict[str, Any], fmt: str, keep_official: bool) -> list[dict[str, Any]]:
    sources = meta.get("sources") or {}
    # LocalAI only exposes a user-added backend source to the backend gallery
    # when it is in gallery format; library-format backends are read by the
    # add-on catalog instead. So the backend source is always gallery format.
    keys = ["modelsLibrary" if fmt == "library" else "models", "backends", "addons"]
    out: list[dict[str, Any]] = []
    for key in keys:
        src = sources.get(key)
        if not src:
            continue
        if keep_official and src.get("kind") == "addon":
            # Still mirror add-ons only when the official source is being disabled.
            continue
        out.append(src)
    return out


def detect_format(existing: dict[str, Any], requested: str) -> str:
    """auto: a build that defaults to the model library has official-models on.

    A previous run of this script leaves all shipped defaults off, so also
    remember which localai-cn model source is enabled.
    """
    if requested in ("gallery", "library"):
        return requested
    lib_default = bool(
        (existing.get("official-models") or {}).get("enabled")
        or (existing.get("official-backends") or {}).get("enabled")
        or (existing.get("localai-cn-models-library") or {}).get("enabled")
    )
    return "library" if lib_default else "gallery"


def desired_payload(src: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "kind": src["kind"],
        "id": src["id"],
        "name": src.get("name") or src["id"],
        "url": src["url"],
    }
    if src.get("kind") in ("model", "backend"):
        payload["format"] = src.get("format") or "gallery"
        if src.get("mirrors"):
            payload["mirrors"] = src["mirrors"]
    return payload


def apply_plugin_marketplace(
    client: Client,
    meta: dict[str, Any],
    keep_official: bool,
    dry_run: bool,
) -> None:
    """Point the Claude-Code-format plugin marketplace at the mirrored index."""
    pm = meta.get("pluginMarketplace") or {}
    url = pm.get("url")
    if not url:
        return
    mid = pm.get("id") or "localai-cn"
    try:
        _, listing = client.call("GET", "/api/plugins/marketplaces")
    except APIError as exc:
        print(f"warn: plugin marketplace API unavailable ({exc}); skipped", file=sys.stderr)
        return
    mps = {m.get("id"): m for m in (listing or {}).get("marketplaces", []) if isinstance(m, dict)}
    if dry_run:
        if not keep_official and "localai" in mps and mps["localai"].get("enabled"):
            print("[dry-run] disable plugin marketplace: localai")
        cur = mps.get(mid)
        if cur is None:
            print(f"[dry-run] add plugin marketplace: {mid} -> {url}")
        elif cur.get("location") != url:
            print(f"[dry-run] replace plugin marketplace: {mid} -> {url}")
        else:
            print(f"[dry-run] refresh/enable plugin marketplace: {mid}")
        return

    if not keep_official and "localai" in mps and mps["localai"].get("enabled"):
        try:
            client.call("PUT", "/api/plugins/marketplaces/localai", {"enabled": False})
            print("disabled plugin marketplace: localai")
        except APIError as exc:
            print(f"warn: could not disable plugin marketplace localai: {exc}", file=sys.stderr)

    cur = mps.get(mid)
    try:
        if cur is not None and cur.get("location") != url:
            client.call("DELETE", f"/api/plugins/marketplaces/{mid}")
            cur = None
        if cur is None:
            client.call("POST", "/api/plugins/marketplaces", {"source": url, "id": mid})
            print(f"added plugin marketplace: {mid}")
        else:
            if not cur.get("enabled"):
                client.call("PUT", f"/api/plugins/marketplaces/{mid}", {"enabled": True})
            client.call("POST", f"/api/plugins/marketplaces/{mid}/refresh")
            print(f"refreshed plugin marketplace: {mid}")
    except APIError as exc:
        print(f"warn: could not configure plugin marketplace {mid}: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--url",
        default=os.environ.get("LOCALAI_URL", "http://localhost:6547"),
        help="LocalAI base URL (default: %(default)s)",
    )
    parser.add_argument(
        "--metadata",
        default="dist/localai-cn-sources.json",
        help="generated metadata path (default: %(default)s)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("LOCALAI_API_KEY", ""),
        help="LocalAI API key, if authentication is enabled",
    )
    parser.add_argument(
        "--format",
        choices=["auto", "gallery", "library"],
        default="auto",
        help="model/backend index format: auto detects the build default (default: auto)",
    )
    parser.add_argument(
        "--library",
        action="store_const",
        const="library",
        dest="format",
        help="alias for --format library (use library-format sources instead of gallery)",
    )
    parser.add_argument(
        "--keep-official",
        action="store_true",
        help="keep the shipped official add-on source enabled (do not add the mirrored add-on source)",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the planned changes only")
    parser.add_argument("--timeout", type=float, default=180.0, help="HTTP timeout in seconds")
    args = parser.parse_args(argv)

    meta = load_metadata(Path(args.metadata))
    client = Client(args.url, args.api_key, timeout=args.timeout)

    try:
        _, listing = client.call("GET", "/api/library/sources")
    except APIError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    existing = {s["id"]: s for s in (listing or {}).get("sources", [])}

    fmt = detect_format(existing, args.format)
    desired = choose_sources(meta, fmt, args.keep_official)
    disable_ids = [
        sid
        for sid in meta.get("defaultSourceIdsToDisable") or []
        if not (args.keep_official and sid == "official")
    ]
    # When switching model formats, turn off the other format's model source
    # (and the library backend source an older run may have added) so the
    # gallery does not list every model twice or leave an empty backend list.
    other_ids = (
        ["localai-cn-models", "localai-cn-backends-library"]
        if fmt == "library"
        else ["localai-cn-models-library", "localai-cn-backends-library"]
    )
    disable_ids.extend(other_ids)
    print(f"format: {fmt} (auto-detected from LocalAI's current default sources)" if args.format == "auto" else f"format: {fmt}")

    actions: list[tuple[str, str]] = []

    if args.dry_run:
        for sid in disable_ids:
            if sid in existing and existing[sid].get("enabled"):
                actions.append(("disable", f"{sid} ({existing[sid].get('kind')})"))
        for src in desired:
            state = "add" if src["id"] not in existing else "update/enable"
            actions.append((state, f"{src['id']} ({src['kind']}) -> {src['url']}"))
        for action, desc in actions:
            print(f"[dry-run] {action}: {desc}")
        apply_plugin_marketplace(client, meta, args.keep_official, dry_run=True)
        return 0

    # 1. Disable shipped defaults (and the other format's localai-cn sources).
    for sid in disable_ids:
        src = existing.get(sid)
        if not src:
            continue
        if src.get("enabled"):
            try:
                client.call("POST", f"/api/library/sources/{sid}/disable")
                print(f"disabled source: {sid}")
            except APIError as exc:
                print(f"warn: could not disable {sid}: {exc}", file=sys.stderr)

    # 2. Add or update our sources.
    for src in desired:
        payload = desired_payload(src)
        sid = src["id"]
        current = existing.get(sid)
        try:
            if current and current.get("url") != src["url"]:
                # A stale source with the same id but another URL: replace it.
                client.call("DELETE", f"/api/library/sources/{sid}")
                current = None
            if current is None:
                client.call("POST", "/api/library/sources", payload)
                print(f"added source: {sid} ({src['kind']})")
            else:
                if src["kind"] in ("model", "backend"):
                    client.call("PUT", f"/api/library/sources/{sid}", {"mirrors": src.get("mirrors") or []})
                if not current.get("enabled"):
                    client.call("POST", f"/api/library/sources/{sid}/enable")
                print(f"updated source: {sid} ({src['kind']})")
        except APIError as exc:
            if exc.status == 409 and current is None:
                # Someone added it concurrently; enable and update mirrors.
                try:
                    if src["kind"] in ("model", "backend"):
                        client.call("PUT", f"/api/library/sources/{sid}", {"mirrors": src.get("mirrors") or []})
                    client.call("POST", f"/api/library/sources/{sid}/enable")
                    print(f"source already exists, updated: {sid}")
                except APIError as exc2:
                    print(f"ERROR adding {sid}: {exc2}", file=sys.stderr)
                    return 1
            else:
                print(f"ERROR adding {sid}: {exc}", file=sys.stderr)
                return 1

    # 3. Plugin marketplace (Claude Code plugin format; separate from add-ons).
    apply_plugin_marketplace(client, meta, args.keep_official, dry_run=False)

    # 4. Show final state.
    try:
        _, listing = client.call("GET", "/api/library/sources")
        print("\nLibrary sources now:")
        for s in (listing or {}).get("sources", []):
            state = "on" if s.get("enabled") and not s.get("suspended") else "off"
            print(f"  [{state:3}] {s.get('kind'):7} {s.get('id'):24} {s.get('url')}")
    except APIError as exc:
        print(f"warn: could not list sources afterwards: {exc}", file=sys.stderr)
    try:
        _, mlist = client.call("GET", "/api/plugins/marketplaces")
        rows = (mlist or {}).get("marketplaces", [])
        if rows:
            print("\nPlugin marketplaces now:")
            for m in rows:
                state = "on" if m.get("active") else "off"
                err = f" lastError={m.get('lastError')}" if m.get("lastError") else ""
                print(f"  [{state:3}] {m.get('id'):24} {m.get('location')}{err}")
    except APIError:
        pass

    print(
        "\nDone. Restart LocalAI so the model/backend gallery list picks up the new sources "
        "(e.g. `docker compose restart localai` or `docker restart <container>`); "
        "the add-on catalog and plugin marketplace refresh live. After the restart check "
        "GET /models/galleries, /models/available, /backends/available and /api/plugins/marketplaces."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
