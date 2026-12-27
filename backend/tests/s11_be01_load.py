"""Manual load check: simultaneous GET /home and POST /auth/login against a running server.

Usage (from backend/):
    python -m tests.s11_be01_load --base-url http://127.0.0.1:8011

The account comes from LOAD_IDENTIFIER and LOAD_PASSWORD and must have a selected level.
Every request opens its own connection, like many separate phones. The password and the
token are never printed. Exit code 0 means every request returned 200, otherwise 1.
"""
import argparse
import asyncio
import os
import sys
import time
from collections import Counter

import httpx

HOME = "/api/v1/home"
LOGIN = "/api/v1/auth/login"
STEPS = (("home", 60), ("home", 100), ("login", 60))


async def timed(client: httpx.AsyncClient, method: str, path: str, **options) -> tuple[str, float]:
    """Send one request; return its status code or transport error name, and its duration."""
    started = time.perf_counter()
    try:
        outcome = str((await client.request(method, path, **options)).status_code)
    except httpx.HTTPError as error:
        outcome = type(error).__name__
    return outcome, time.perf_counter() - started


async def run_step(client: httpx.AsyncClient, label: str, count: int, method: str, path: str, **options) -> bool:
    """Send `count` requests at once, print one summary line, return True when all are 200."""
    started = time.perf_counter()
    results = await asyncio.gather(*(timed(client, method, path, **options) for _ in range(count)))
    total = time.perf_counter() - started
    outcomes = Counter(outcome for outcome, _ in results)
    summary = ", ".join(f"{outcome} x{amount}" for outcome, amount in sorted(outcomes.items()))
    slowest = max(duration for _, duration in results)
    print(f"{count:>3} {label:<22} {summary:<30} total {total:6.1f}s  slowest {slowest:6.1f}s", flush=True)
    return outcomes == {"200": count}


async def run(base_url: str, identifier: str, password: str, *, insecure: bool = False) -> bool:
    credentials = {"identifier": identifier, "password": password}
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=0)
    async with httpx.AsyncClient(base_url=base_url, timeout=120, limits=limits, verify=not insecure) as client:
        try:
            response = await client.post(LOGIN, json=credentials)
        except httpx.HTTPError as error:
            print(f"First login failed: {type(error).__name__}", file=sys.stderr)
            return False
        if response.status_code != 200:
            print(f"First login failed: HTTP {response.status_code}", file=sys.stderr)
            return False
        headers = {"Authorization": f"Bearer {response.json()['data']['accessToken']}"}

        passed = True
        for kind, count in STEPS:
            if kind == "home":
                step = run_step(client, "GET /home", count, "GET", HOME, headers=headers)
            else:
                step = run_step(client, "POST /auth/login", count, "POST", LOGIN, json=credentials)
            # Run every step even after a failure: the full picture is the point.
            passed = await step and passed
        return passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Simultaneous request check for a running backend")
    parser.add_argument("--base-url", required=True, help="for example http://127.0.0.1:8011")
    parser.add_argument("--insecure", action="store_true",
                        help="skip TLS certificate checks; only for a local server with a self-signed certificate")
    args = parser.parse_args()
    identifier = os.environ.get("LOAD_IDENTIFIER", "")
    password = os.environ.get("LOAD_PASSWORD", "")
    if not identifier or not password:
        print("Set LOAD_IDENTIFIER and LOAD_PASSWORD first", file=sys.stderr)
        return 1
    return 0 if asyncio.run(run(args.base_url, identifier, password, insecure=args.insecure)) else 1


if __name__ == "__main__":
    sys.exit(main())
