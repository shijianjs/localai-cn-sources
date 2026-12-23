#!/usr/bin/env python3
"""Generate the LocalAI add-on library index for the CN Sources add-on.

LocalAI installs add-ons from a library index (a YAML block list of catalog
releases) pinned by the SHA256 of the zip artifact. Register the resulting
index URL as an `addon` library source, then install "LocalAI 国内源" from the
Add-ons catalog — no local source build required.

Usage:
    python scripts/generate_addon_index.py \
        --zip release/cn-sources-0.1.1-linux-amd64.zip \
        --artifact-url https://github.com/shijianjs/localai-cn-sources/releases/download/v0.1.1/cn-sources-0.1.1-linux-amd64.zip \
        --out release/addons-index.yaml
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addons" / "cn-sources"
REPO_URL = "https://github.com/shijianjs/localai-cn-sources"
PROXY_PREFIX = "https://gh-proxy.com/"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--zip", default=str(ROOT / "release" / "cn-sources-0.1.1-linux-amd64.zip"),
                        help="path to the built add-on zip")
    parser.add_argument("--artifact-url", default="",
                        help="public https URL of the zip (defaults to the latest GitHub release asset)")
    parser.add_argument("--proxy", action="store_true", default=True,
                        help="prefix the artifact URL with gh-proxy.com (default: on)")
    parser.add_argument("--no-proxy", dest="proxy", action="store_false",
                        help="keep the artifact URL direct on GitHub")
    parser.add_argument("--out", default=str(ROOT / "release" / "addons-index.yaml"),
                        help="output index YAML path")
    args = parser.parse_args(argv)

    zip_path = Path(args.zip)
    if not zip_path.is_file():
        print(f"ERROR: zip not found: {zip_path}", file=sys.stderr)
        return 1

    manifest = json.loads((ADDON / "manifest.json").read_text(encoding="utf-8"))
    ui = manifest["capabilities"]["ui"]
    digest = "sha256:" + hashlib.sha256(zip_path.read_bytes()).hexdigest()
    artifact = args.artifact_url or (
        f"{REPO_URL}/releases/latest/download/{zip_path.name}"
    )
    if not artifact.startswith("https://"):
        print(f"ERROR: artifact must be an https URL, got {artifact!r}", file=sys.stderr)
        return 1
    if args.proxy and not artifact.startswith(PROXY_PREFIX):
        artifact = PROXY_PREFIX + artifact

    entry = {
        "id": manifest["id"],
        "name": ui["title"]["zh-CN"],
        "description": ui["description"]["zh-CN"],
        "version": manifest["version"],
        "channel": "latest",
        "artifact": artifact,
        "digest": digest,
        "os": manifest["os"],
        "arch": manifest["arch"],
        "ui": {
            "title": ui["title"]["en"],
            "description": ui["description"]["en"],
            "mainPage": ui["mainPage"],
            "titles": {"zh-CN": ui["title"]["zh-CN"]},
            "descriptions": {"zh-CN": ui["description"]["zh-CN"]},
        },
    }

    import yaml

    body = yaml.safe_dump([entry], allow_unicode=True, sort_keys=False,
                          default_flow_style=False, width=120)
    header = (
        "# 由 scripts/generate_addon_index.py 生成，请勿手改。\n"
        "# 把本文件 URL 注册为 addon library source，即可从附加组件目录一键安装「LocalAI 国内源」。\n"
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + body, encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    print(f"  artifact: {artifact}")
    print(f"  digest:   {digest}")
    print(f"  version:  {manifest['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
