from __future__ import annotations

import argparse
import csv
import json
import math
import mimetypes
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from flood_system.pipeline import build_config, run_pipeline

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "web_dashboard"
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "demo"
SCENARIOS = {"moderate", "heavy", "extreme", "typhoon"}
CSV_ENDPOINTS = {
    "/api/risk-zones": "risk_zones.csv",
    "/api/facilities": "facility_status.csv",
    "/api/depots": "depot_status.csv",
    "/api/allocations": "resource_allocations.csv",
    "/api/unmet-demand": "unmet_demand.csv",
    "/api/shelters": "shelter_plan.csv",
    "/api/dispatch-orders": "dispatch_orders.csv",
    "/api/dispatch-routes": "dispatch_route_segments.csv",
    "/api/dispatch-timeline": "dispatch_timeline.csv",
    "/api/decision-matrix": "decision_matrix.csv",
    "/api/priority-actions": "priority_actions.csv",
    "/api/decision-triggers": "decision_triggers.csv",
}


class DashboardServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], output_dir: Path):
        super().__init__(server_address, DashboardHandler)
        self.output_dir = output_dir


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/":
                self._send_file(STATIC_DIR / "index.html")
            elif parsed.path == "/api/health":
                self._send_json({"ok": True, "output_dir": str(self.server.output_dir)})
            elif parsed.path == "/api/summary":
                self._send_json(self._read_json("summary.json"))
            elif parsed.path == "/api/decision-summary":
                self._send_json(self._read_json("decision_summary.json"))
            elif parsed.path == "/api/decision-brief":
                self._send_text(self._read_text("decision_brief.md"), "text/markdown; charset=utf-8")
            elif parsed.path == "/api/grid":
                self._send_json(self._grid_payload(query))
            elif parsed.path == "/api/scenario-map":
                self._send_file(self.server.output_dir / "scenario_maps.png", root=self.server.output_dir)
            elif parsed.path in CSV_ENDPOINTS:
                self._send_json(self._read_csv(CSV_ENDPOINTS[parsed.path]))
            elif parsed.path.startswith("/assets/"):
                self._send_file(STATIC_DIR / parsed.path.lstrip("/"))
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
        except FileNotFoundError as exc:
            self._send_json({"error": str(exc), "hint": "Run python run_demo.py or POST /api/run-scenario first."}, HTTPStatus.NOT_FOUND)
        except Exception as exc:  # noqa: BLE001 - keep the local dev server debuggable.
            traceback.print_exc()
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/run-scenario":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            scenario = str(payload.get("scenario", "extreme"))
            if scenario not in SCENARIOS:
                raise ValueError(f"Unknown scenario: {scenario}")
            rows = _clamp_int(payload.get("rows", 90), 40, 140)
            cols = _clamp_int(payload.get("cols", 90), 40, 140)
            duration_h = _clamp_float(payload.get("duration_h", 6.0), 1.0, 24.0)
            seed = _clamp_int(payload.get("seed", 42), 0, 999999)
            rainfall_seed = _clamp_int(payload.get("rainfall_seed", 2026), 0, 999999)
            config = build_config(
                scenario=scenario,
                seed=seed,
                rainfall_seed=rainfall_seed,
                rows=rows,
                cols=cols,
                duration_h=duration_h,
                output_dir=self.server.output_dir,
                write_png=True,
                write_npz=True,
            )
            result = run_pipeline(config)
            self._send_json({"ok": True, "summary": result["decision"].summary, "paths": {k: str(v) for k, v in result["paths"].items()}})
        except Exception as exc:  # noqa: BLE001 - return error details to the local dashboard.
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}")

    def _read_json(self, name: str) -> object:
        path = self.server.output_dir / name
        return json.loads(path.read_text(encoding="utf-8"))

    def _read_text(self, name: str) -> str:
        return (self.server.output_dir / name).read_text(encoding="utf-8")

    def _read_csv(self, name: str) -> list[dict[str, object]]:
        path = self.server.output_dir / name
        with path.open(newline="", encoding="utf-8") as file:
            return [{key: _coerce(value) for key, value in row.items()} for row in csv.DictReader(file)]

    def _grid_payload(self, query: dict[str, list[str]]) -> dict[str, object]:
        layer = query.get("layer", ["depth_m"])[0]
        sample = _clamp_int(query.get("sample", [1])[0], 1, 8)
        rows = self._read_csv("grid_cells.csv")
        if not rows or layer not in rows[0]:
            raise ValueError(f"Grid layer not found: {layer}")
        filtered = rows[::sample]
        values: list[list[object]] = []
        max_value = 0.0
        min_value = math.inf
        for row in filtered:
            value = _number(row.get(layer))
            max_value = max(max_value, value)
            min_value = min(min_value, value)
            values.append([
                int(_number(row.get("col"))),
                int(_number(row.get("row"))),
                value,
                row.get("land_use"),
                row.get("hazard_class"),
                _number(row.get("affected_people")),
                _number(row.get("estimated_loss_kusd")),
            ])
        return {
            "layer": layer,
            "sample": sample,
            "rows": int(max(_number(row.get("row")) for row in rows)) + 1,
            "cols": int(max(_number(row.get("col")) for row in rows)) + 1,
            "min": 0 if min_value == math.inf else min_value,
            "max": max_value,
            "values": values,
        }

    def _send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, text: str, content_type: str) -> None:
        data = text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: Path, root: Path = STATIC_DIR) -> None:
        if not path.resolve().is_relative_to(root.resolve()):
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return
        data = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix in {".js", ".css", ".html"}:
            content_type += "; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _coerce(value: str | None) -> object:
    if value is None or value == "":
        return None
    lowered = value.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    try:
        if any(mark in value for mark in (".", "e", "E")):
            number = float(value)
            return None if math.isnan(number) else number
        return int(value)
    except ValueError:
        return value


def _number(value: object) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return 0.0


def _clamp_int(value: object, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def _clamp_float(value: object, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, float(value)))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the flood intelligence visualization dashboard.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--generate-if-missing", action="store_true", help="Create demo outputs before serving if summary.json is missing.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    if args.generate_if_missing and not (output_dir / "summary.json").exists():
        run_pipeline(build_config(output_dir=output_dir))
    server = DashboardServer((args.host, args.port), output_dir)
    print(f"Dashboard: http://{args.host}:{args.port}")
    print(f"Output directory: {output_dir}")
    server.serve_forever()


if __name__ == "__main__":
    main()
