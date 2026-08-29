"""
trigger_komga_scan.py — Trigger a Komga library rescan.

Usage:
    python3 scripts/trigger_komga_scan.py
"""

import json
import sys
import urllib.request
import urllib.error
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def trigger_scan() -> bool:
    """
    POST to Komga's scan endpoint.
    Returns True on success, False on failure.
    """
    url = f"{config.KOMGA_BASE_URL}/api/v1/libraries/{config.KOMGA_LIBRARY_ID}/scan"
    req = urllib.request.Request(url, method="POST")
    req.add_header("X-Auth-Token", config.KOMGA_API_KEY)
    req.add_header("Content-Length", "0")

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = resp.status
            if status in (200, 202, 204):
                print(f"OK: Komga scan triggered (HTTP {status})")
                return True
            print(f"AVISO: Komga retornou HTTP {status}", file=sys.stderr)
            return False
    except urllib.error.HTTPError as e:
        print(f"ERRO: Komga HTTP {e.code}: {e.reason}", file=sys.stderr)
        return False
    except urllib.error.URLError as e:
        print(f"ERRO: Não foi possível conectar ao Komga: {e.reason}", file=sys.stderr)
        return False
    except Exception as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return False


def main():
    ok = trigger_scan()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
