"""Run a bounded, read-only HTTP load test against the local CRM."""

import argparse
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

PUBLIC = ("/health", "/ready")
AUTHENTICATED = (
    "/api/v1/users/me", "/api/v1/hcps?limit=15",
    "/api/v1/interactions?limit=15", "/api/v1/followups?limit=15",
)
ADMIN = ("/api/v1/users?limit=15", "/api/v1/audit?limit=15")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def worker(origin, paths, token, deadline, pause, start_at):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    results = defaultdict(list)
    index = start_at
    while time.monotonic() < deadline:
        path = paths[index % len(paths)]
        request = Request(origin + path)
        if token and path.startswith("/api/v1/"):
            request.add_header("Authorization", "Bearer " + token)
        started = time.monotonic()
        try:
            with opener.open(request, timeout=5) as response:
                response.read()
                status = str(response.status)
        except HTTPError as error:
            status = str(error.code)
            error.close()
        except (URLError, OSError):
            status = "network/timeout"
        results[path].append((status, (time.monotonic() - started) * 1000))
        index += 1
        time.sleep(min(pause, max(0, deadline - time.monotonic())))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, choices=range(1, 65536), metavar="PORT")
    parser.add_argument("--workers", type=int, default=5, choices=range(1, 51), metavar="1..50")
    parser.add_argument("--seconds", type=int, default=30, choices=range(1, 301), metavar="1..300")
    parser.add_argument("--admin", action="store_true", help="Include admin reads using an admin token")
    args = parser.parse_args()
    token = os.environ.get("CRM_TEST_ACCESS_TOKEN", "").strip()
    if args.admin and not token:
        parser.error("--admin requires CRM_TEST_ACCESS_TOKEN")
    paths = PUBLIC + (AUTHENTICATED if token else ()) + (ADMIN if args.admin else ())
    origin = f"http://127.0.0.1:{args.port}"
    print(f"Testing {origin} | {args.workers} workers | {args.seconds}s | {len(paths)} routes")
    combined = defaultdict(list)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(worker, origin, paths, token, started + args.seconds, 0.1, index)
            for index in range(args.workers)
        ]
        for future in futures:
            for path, samples in future.result().items():
                combined[path].extend(samples)
    elapsed = time.monotonic() - started
    print(f"{sum(map(len, combined.values())) / elapsed:.1f} requests/sec overall")
    failed = False
    for path in paths:
        samples = combined[path]
        if not samples:
            continue
        statuses = Counter(status for status, _ in samples)
        durations = sorted(duration for _, duration in samples)
        p95 = durations[ceil(len(durations) * 0.95) - 1]
        failed |= any(not status.startswith("2") for status in statuses)
        print(f"{path:38} {len(samples):5} requests | p95 {p95:7.1f} ms | {dict(statuses)}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

"""
$env:CRM_TEST_ACCESS_TOKEN = Read-Host "Paste test admin access token"
python backend/tests/load_crm.py --workers 10 --seconds 60 --admin
Remove-Item Env:CRM_TEST_ACCESS_TOKEN

"""
"""
python backend/tests/load_crm.py --workers 5 --seconds 30

"""