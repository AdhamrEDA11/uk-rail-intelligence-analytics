"""Fetch every pinned input from the upstream repository and verify its hash.

Run before the pipeline. The repository holds code only: the raw dataset, the
three enrichment outputs and the two notebooks come from the project's own
repository at one pinned commit (config/sources.toml). Nothing is fetched from a
branch, so a run today and a run in six months build the same numbers.

A file whose sha256 does not match stops the run. Silent drift in an input is
worse than a red build.

    python pipeline/fetch_sources.py            # fetch what is missing or wrong
    python pipeline/fetch_sources.py --check    # verify only, download nothing
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.10
    import tomli as _toml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "sources.toml"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_config(path: Path = CONFIG) -> tuple[dict, list[dict]]:
    with open(path, "rb") as fh:
        raw = _toml.load(fh)
    return raw["upstream"], raw["files"]


def url_for(upstream: dict, path: str) -> str:
    return (
        f"https://raw.githubusercontent.com/{upstream['owner']}/{upstream['repo']}"
        f"/{upstream['commit']}/{path}"
    )


def download(url: str, attempts: int = 4) -> bytes:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError) as exc:  # transient
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"could not download {url}: {last}")


def run(check: bool = False) -> int:
    upstream, files = load_config()
    failures: list[str] = []
    for entry in files:
        path, expected = entry["path"], entry["sha256"]
        target = ROOT / path
        if target.exists() and sha256(target.read_bytes()) == expected:
            print(f"  [ok]      {path}")
            continue
        if check:
            print(f"  [missing] {path}")
            failures.append(path)
            continue
        data = download(url_for(upstream, path))
        digest = sha256(data)
        if digest != expected:
            print(f"  [DRIFT]   {path}: expected {expected}, upstream has {digest}")
            failures.append(path)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        print(f"  [fetched] {path}  {len(data):,} bytes  {digest[:12]}")

    if failures:
        print(f"\nFAILED: {len(failures)} input(s): {', '.join(failures)}")
        return 1
    print(f"\nOK: {len(files)} pinned inputs at {upstream['owner']}/{upstream['repo']}@{upstream['commit'][:8]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify only, download nothing")
    args = parser.parse_args()
    return run(check=args.check)


if __name__ == "__main__":
    sys.exit(main())
