"""Smoke-test script for the OFAC Screening API."""

import argparse
import json

import requests


def _post(base: str, key: str, name: str, threshold: float = 0.80):
    r = requests.post(
        f"{base}/screen",
        json={"name": name, "threshold": threshold},
        headers={"X-API-Key": key, "Content-Type": "application/json"},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def main():
    parser = argparse.ArgumentParser(description="Test the OFAC Screening API")
    parser.add_argument("--url", default="http://localhost:8080", help="API base URL")
    parser.add_argument("--key", default="changeme", help="API key")
    args = parser.parse_args()

    base = args.url.rstrip("/")
    key = args.key

    # 1. Health check
    print("=== Health Check ===")
    r = requests.get(f"{base}/health", timeout=10)
    print(json.dumps(r.json(), indent=2))
    print()

    # 2. Test queries — mix of expected matches and non-matches
    test_cases = [
        ("BANCO NACIONAL DE CUBA", "Known SDN entity"),
        ("Kave Coffee", "Known SDN entity (company)"),
        ("SAFAROV, Azamat", "Known SDN individual"),
        ("EVIL CORP", "Known SDN entity"),
        ("John Smith", "Common name — likely no match"),
        ("Acme Corporation", "Generic name — likely no match"),
    ]

    for name, note in test_cases:
        print(f"=== Screening: {name} ({note}) ===")
        data = _post(base, key, name)
        print(json.dumps(data, indent=2))
        print()


if __name__ == "__main__":
    main()
