#!/usr/bin/env python3
"""Build the two CN model-search add-ons with a pinned Go toolchain.

The add-on links the small LocalAI add-on SDK. LocalAI's v5.x tags do not use a
/v5 module path, so a released version cannot be `require`d; like the upstream
`examples/addon-hello`, the build injects a `replace` to a checked-out LocalAI
source tree before compiling.

Usage:
    python scripts/build_search_addons.py \
        --localai-src S:/workspace/github/mudler/LocalAI
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON_SRC = ROOT / "addons" / "cn-model-search"
OUT = ROOT / "dist" / "addons"
GO_IMAGE = "golang:1.26-alpine"
GOPROXY = "https://goproxy.cn,direct"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--localai-src",
        default=str(ROOT.parent.parent / "mudler" / "LocalAI"),
        help="Path of a checked-out LocalAI source tree (v5.2.0 or newer).",
    )
    p.add_argument("--image", default=GO_IMAGE)
    args = p.parse_args()

    localai = Path(args.localai_src).resolve()
    if not (localai / "go.mod").is_file():
        raise SystemExit(f"not a LocalAI source tree: {localai}")
    OUT.mkdir(parents=True, exist_ok=True)

    script = (
        "go mod edit -replace github.com/mudler/LocalAI=/src/LocalAI && "
        "go mod tidy && "
        "CGO_ENABLED=0 go build -trimpath -o /out/hf-mirror-search . && "
        "cp /out/hf-mirror-search /out/modelscope-search && "
        "ls -lh /out/hf-mirror-search /out/modelscope-search"
    )
    env = os.environ.copy()
    env["MSYS_NO_PATHCONV"] = "1"
    subprocess.run(
        [
            "docker", "run", "--rm",
            "-v", f"{localai}:/src/LocalAI:ro",
            "-v", f"{ADDON_SRC}:/work",
            "-v", f"{OUT}:/out",
            "-w", "/work",
            "-e", f"GOPROXY={GOPROXY}",
            args.image,
            "sh", "-c", script,
        ],
        check=True,
        env=env,
    )
    # The replace is only for the build container; keep the committed module
    # free of machine-specific paths.
    gomod = ADDON_SRC / "go.mod"
    lines = [
        line for line in gomod.read_text(encoding="utf-8").splitlines(keepends=True)
        if not line.startswith("replace github.com/mudler/LocalAI ")
    ]
    gomod.write_text("".join(lines), encoding="utf-8", newline="\n")
    print(f"wrote binaries to {OUT}")


if __name__ == "__main__":
    main()
