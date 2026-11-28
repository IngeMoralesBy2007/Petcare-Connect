"""B3 — Sonda para el HEALTHCHECK de Compose: sale con código 1 si /health/ready falla."""

import sys
import urllib.request


def main(puerto: str) -> int:
    try:
        with urllib.request.urlopen(f"http://localhost:{puerto}/health/ready", timeout=2) as r:
            return 0 if r.status == 200 else 1
    except Exception:  # noqa: BLE001 - cualquier fallo = no saludable
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "8000"))
