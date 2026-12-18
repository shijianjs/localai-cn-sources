#!/usr/bin/env python3
"""Discover and probe GitHub download proxies, then print a ranked YAML list.

Node list sources come from config.yaml (`github.proxy_nodes_urls`, e.g.
https://hubp.tbedu.top/nodes.json). Explicit entries in `github.proxies` are
always included. Each candidate is tested by fetching a small GitHub raw file
through it; working proxies are sorted by latency.

Usage:
    python scripts/probe_proxies.py
    python scripts/probe_proxies.py --top 8 --timeout 8
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import generate as g  # noqa: E402

PROBE_URL = "https://raw.githubusercontent.com/mudler/LocalAI/master/gallery/virtual.yaml"
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]+)?$")


def fetch_node_list(url: str) -> list[str]:
    raw = g.http_fetch(url, timeout=15, retries=1).decode("utf-8", errors="replace").strip()
    hosts: list[str] = []

    def add(item) -> None:
        if isinstance(item, dict):
            item = item.get("url") or item.get("host") or item.get("domain") or item.get("node")
        if not isinstance(item, str):
            return
        item = item.strip()
        if not item:
            return
        if "://" not in item:
            item = "https://" + item
        parsed = urllib.parse.urlparse(item)
        host = parsed.netloc or parsed.path
        if host and HOST_RE.match(host):
            hosts.append(f"https://{host}/")

    try:
        data = json.loads(raw)
        items = data.get("data") if isinstance(data, dict) else data
        if isinstance(items, list):
            for item in items:
                add(item)
            return hosts
    except json.JSONDecodeError:
        pass
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        add(line.split()[0])
    return hosts


def probe(proxy: str, timeout: float) -> tuple[str, float | None, str]:
    url = f"{proxy}{PROBE_URL}"
    start = time.monotonic()
    try:
        data = g.http_fetch(url, timeout=timeout, retries=0)
        elapsed = time.monotonic() - start
        if b"virtual" not in data:
            return proxy, None, "unexpected body"
        return proxy, elapsed, "ok"
    except Exception as exc:
        return proxy, None, str(exc)[:80]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=str(ROOT / "config.yaml"))
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    cfg = g.load_config(Path(args.config))
    candidates: list[str] = []
    for proxy in g.get_proxies(cfg):
        if proxy not in candidates:
            candidates.append(proxy)
    for nodes_url in cfg["github"].get("proxy_nodes_urls") or []:
        try:
            found = fetch_node_list(nodes_url)
            print(f"{nodes_url}: {len(found)} node(s)", file=sys.stderr)
            for proxy in found:
                if proxy not in candidates:
                    candidates.append(proxy)
        except Exception as exc:
            print(f"warn: could not read {nodes_url}: {exc}", file=sys.stderr)

    print(f"Probing {len(candidates)} proxies ...", file=sys.stderr)
    results: list[tuple[str, float, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for proxy, elapsed, status in pool.map(lambda p: probe(p, args.timeout), candidates):
            if elapsed is not None:
                results.append((proxy, elapsed, status))
    results.sort(key=lambda x: x[1])
    for proxy, elapsed, _ in results[: args.top]:
        print(f"  {elapsed:6.2f}s  {proxy}", file=sys.stderr)

    print("github:")
    print("  proxies:")
    for proxy, _elapsed, _status in results[: args.top]:
        print(f"    - {proxy}")
    if not results:
        print("  # no working proxy found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
