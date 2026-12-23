#!/usr/bin/env python3
"""Package the LocalAI CN Sources add-on into the zip LocalAI installs.

Expected build products:
  addons/cn-sources/dist/cn-sources        Linux/amd64 executable
  addons/cn-sources/dist/ui/cn-sources.js  browser ES module
  addons/cn-sources/manifest.json

Output:
  release/cn-sources-<version>-linux-amd64.zip
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addons" / "cn-sources"
OUT_DIR = ROOT / "release"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", default=str(OUT_DIR), help="output directory (default: %(default)s)")
    args = parser.parse_args(argv)

    manifest_path = ADDON / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    addon_id = manifest["id"]
    version = manifest["version"]
    exe_name = manifest["executable"]

    exe = ADDON / "dist" / exe_name
    if not exe.is_file():
        print(f"ERROR: executable not found: {exe} (run the Docker build first)", file=sys.stderr)
        return 1

    ui = manifest["capabilities"]["ui"]
    ui_dist = ADDON / "ui" / "dist"
    assets = [ui["entry"], *ui.get("css", [])]
    for rel in assets:
        path = ui_dist / rel
        if not path.is_file():
            print(f"ERROR: UI asset not found: {path} (run the UI build first)", file=sys.stderr)
            return 1

    # LocalAI requires the declared executable to carry the owner execute bit.
    os.chmod(exe, 0o755)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{addon_id}-{version}-{manifest['os']}-{manifest['arch']}.zip"

    entries = [
        ("manifest.json", manifest_path, 0o644),
        (exe_name, exe, 0o755),
        *[(rel, ui_dist / rel, 0o644) for rel in assets],
    ]
    entries.sort(key=lambda e: e[0])

    files = []
    for arcname, path, _mode in entries:
        data = path.read_bytes()
        files.append({
            "path": arcname,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        })
    zip_manifest = {
        "schema": 1,
        "id": addon_id,
        "version": version,
        "os": manifest["os"],
        "arch": manifest["arch"],
        "executable": exe_name,
        "files": files,
    }

    def write_entry(zf: zipfile.ZipFile, arcname: str, data: bytes, mode: int) -> None:
        info = zipfile.ZipInfo(arcname)
        info.date_time = (1980, 1, 1, 0, 0, 0)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (stat.S_IFREG | mode) << 16
        zf.writestr(info, data)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        # LocalAI's zipformat writes the digest manifest first; the installer
        # reads it to check every file and refuses a zip without it.
        write_entry(
            zf,
            "zip-manifest.json",
            (json.dumps(zip_manifest, indent=2) + "\n").encode("utf-8"),
            0o644,
        )
        for arcname, path, mode in entries:
            write_entry(zf, arcname, path.read_bytes(), mode)

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    print(f"wrote {zip_path}")
    print(f"size: {zip_path.stat().st_size} bytes")
    print(f"sha256: {digest}")
    print("contents:")
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            print(f"  {oct((info.external_attr >> 16) & 0o777)} {info.file_size:>9}  {info.filename}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
