"""Small measured transfer workload. Use a dedicated simulation database."""

import argparse
import concurrent.futures
import json
import platform
import statistics
import time
from uuid import uuid4
import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8017")
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with httpx.Client(base_url=args.url, timeout=30) as client:
        accounts = []
        for _ in range(2):
            email = str(uuid4()) + "@load.example"
            password = "synthetic-load-password"
            r = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": password, "full_name": "Synthetic Load User"},
            )
            r.raise_for_status()
            wallet = r.json()["wallet_id"]
            r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
            r.raise_for_status()
            headers = {"Authorization": "Bearer " + r.json()["access_token"]}
            r = client.post(
                "/api/v1/transactions/deposit",
                headers={**headers, "Idempotency-Key": str(uuid4())},
                json={"amount": "1000.00"},
            )
            r.raise_for_status()
            accounts.append((wallet, headers))

        def request(i):
            source = accounts[i % 2]
            dest = accounts[(i + 1) % 2]
            started = time.perf_counter()
            response = client.post(
                "/api/v1/transactions/transfer",
                headers={**source[1], "Idempotency-Key": str(uuid4())},
                json={"amount": "1.00", "recipient_wallet_id": dest[0]},
            )
            return (time.perf_counter() - started) * 1000, response.status_code

        start = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            results = list(pool.map(request, range(args.requests)))
        elapsed = time.perf_counter() - start
        times = sorted(r[0] for r in results)
        print(
            json.dumps(
                {
                    "platform": platform.platform(),
                    "python": platform.python_version(),
                    "requests": args.requests,
                    "workers": args.workers,
                    "elapsed_seconds": elapsed,
                    "requests_per_second": args.requests / elapsed,
                    "median_ms": statistics.median(times),
                    "p95_ms": times[max(0, int(len(times) * 0.95) - 1)],
                    "error_rate": sum(status != 201 for _, status in results) / len(results),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
