"""Verify the published tables the way Power BI will read them: over HTTPS.

Runs after the push. Fetches every file listed in the manifest from the public
URL the report uses, and compares its sha256 with the one the run recorded. If
the raw endpoint is still serving the previous commit, it retries for a couple of
minutes before failing: a cache is not a drift, but a file that never matches is.

    python pipeline/verify_published.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "build" / "published" / "manifest.json"
BASE = "https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main"


def fetch(url: str, attempts: int = 8, wait: int = 15) -> bytes:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            last = exc
            time.sleep(wait)
    raise RuntimeError(f"could not fetch {url}: {last}")


def run(base: str = BASE, attempts: int = 8) -> int:

    if not MANIFEST.exists():
        print(f"FAILED: {MANIFEST} is missing; the publish step did not run")
        return 1
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    failures: list[str] = []
    for name, info in manifest["tables"].items():
        url = f"{base}/{name}.csv"
        expected = info["sha256"]
        for attempt in range(attempts):
            body = fetch(url, attempts=1)
            digest = hashlib.sha256(body).hexdigest()
            if digest == expected:
                print(f"  [ok] {name:<32} {len(body):>9,} bytes  {digest[:12]}")
                break
            time.sleep(15)
        else:
            print(f"  [FAIL] {name}: served {digest[:12]}, run published {expected[:12]}")
            failures.append(name)

    manifest_url = f"{base}/manifest.json"
    body = fetch(manifest_url, attempts=1)
    print(f"  [ok] manifest.json {len(body):,} bytes")

    if failures:
        print(f"\nFAILED: {len(failures)} published file(s) do not match: {', '.join(failures)}")
        return 1
    print(f"\nOK: {len(manifest['tables'])} tables published and served at {base}/")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--attempts", type=int, default=8)
    args = parser.parse_args()
    return run(base=args.base, attempts=args.attempts)


if __name__ == "__main__":
    sys.exit(main())
