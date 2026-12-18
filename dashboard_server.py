"""
Zero-dependency Local Server for the FDE Interactive Value Ledger UI (Track B).

Serves `dashboard/index.html` and provides JSON endpoints powered by
`evaluate_shadow_mode.py`, `matcher.py`, and `runbook_loader.py`:
  - GET  /api/ledger?hourly_rate=120
  - POST /api/predict   {"log": "...", "threshold": 0.85 | null}
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from evaluate_shadow_mode import BLENDED_HOURLY_RATE, build_dashboard_payload
from matcher import SAMPLE_HISTORICAL_INCIDENTS, TfidfLogMatcher
from runbook_loader import load_runbooks

REPO_ROOT = Path(__file__).resolve().parent
DASHBOARD_HTML = REPO_ROOT / "dashboard" / "index.html"


def _init_matcher() -> TfidfLogMatcher:
    contracts = load_runbooks(REPO_ROOT)
    matcher = TfidfLogMatcher(runbook_contracts=contracts)
    matcher.fit(SAMPLE_HISTORICAL_INCIDENTS)
    return matcher


class ValueLedgerHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the Value Ledger UI and live JSON APIs."""

    def _send_json(self, payload: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_bytes: bytes) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            if not DASHBOARD_HTML.is_file():
                self._send_json(
                    {"error": "dashboard/index.html not found"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self._send_html(DASHBOARD_HTML.read_bytes())
            return

        if parsed.path == "/api/ledger":
            qs = parse_qs(parsed.query)
            try:
                rate = float(qs.get("hourly_rate", [BLENDED_HOURLY_RATE])[0])
                if rate < 0:
                    raise ValueError("hourly_rate must be non-negative")
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            payload = build_dashboard_payload(hourly_rate=rate, base_dir=REPO_ROOT)
            self._send_json(payload)
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/predict":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            body = json.loads(raw) if raw else {}
            log_text = str(body.get("log", "")).strip()
            if not log_text:
                raise ValueError("'log' must be a non-empty string")
            raw_thresh = body.get("threshold")
            threshold = float(raw_thresh) if raw_thresh is not None else None
            matcher = _init_matcher()
            result = matcher.predict(log_text, threshold=threshold)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        self._send_json(result)

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy default stderr request logs during tests; concise CLI startup is shown in main().
        return


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    return ThreadingHTTPServer((host, port), ValueLedgerHandler)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the zero-dependency FDE Interactive Value Ledger UI."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port number (default: 8765)")
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    print(f"FDE Value Ledger UI running at http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Value Ledger UI.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
