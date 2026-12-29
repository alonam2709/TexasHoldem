"""Multi-threaded zero-dependency HTTP & JSON API server for Texas Hold'em Vision + Probability Dashboard.

Runs out-of-the-box on standard Python 3.10+ (`numpy`, `scipy`, `pillow`), and automatically
activates Ultralytics YOLOv8/YOLO11 or OpenCV DNN whenever weights are placed in `models/`.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import random
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import parse_qs, urlparse

from poker import ALL_CARDS, HandHistoryStore, analyze_hand, parse_cards
from vision import (
    CardDetector,
    FrameStabilizer,
    deduplicate_card_detections,
    generate_demo_table_scene,
    map_cards_to_table,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
ASSETS_DIR = PROJECT_ROOT / "assets"


def _decode_data_url(data_str: str) -> bytes:
    if "," in data_str and data_str.lstrip().startswith("data:"):
        _, b64_part = data_str.split(",", 1)
    else:
        b64_part = data_str
    return base64.b64decode(b64_part)


def _encode_data_url(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    return f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"


class PokerVisionApp:
    """Application controller holding the card detector, frame stabilizer, and hand history store."""

    def __init__(
        self,
        db_path: str | Path = PROJECT_ROOT / "data" / "hand_history.db",
        models_dir: str | Path = PROJECT_ROOT / "models",
        names_path: str | Path = PROJECT_ROOT / "dataset" / "cards.names",
    ) -> None:
        self.history = HandHistoryStore(db_path=db_path)
        self.detector = CardDetector(models_dir=models_dir, names_path=names_path)
        self.stabilizer = FrameStabilizer(window_size=5, min_hits=3)
        self._lock = threading.Lock()

    def get_status(self) -> Dict[str, Any]:
        samples = []
        samples_dir = ASSETS_DIR / "samples"
        if samples_dir.is_dir():
            for p in sorted(samples_dir.iterdir()):
                if p.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    samples.append({"name": p.name, "url": f"/assets/samples/{p.name}"})
        return {
            "ok": True,
            "detector": self.detector.status(),
            "cards": [c.to_dict() for c in ALL_CARDS],
            "samples": samples,
        }

    def handle_analyze(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        hole = payload.get("hole_cards") or []
        board = payload.get("board_cards") or []
        num_opponents = int(payload.get("num_opponents", 1))
        mc_samples = int(payload.get("mc_samples", 4000))
        equity_samples = int(payload.get("equity_samples", 3000))
        return analyze_hand(
            hole_cards=hole,
            board_cards=board,
            num_opponents=num_opponents,
            mc_samples=mc_samples,
            equity_samples=equity_samples,
        )

    def handle_deal_random(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        hole = [c.code for c in parse_cards(payload.get("hole_cards") or [])]
        board = [c.code for c in parse_cards(payload.get("board_cards") or [])]
        mode = str(payload.get("mode", "card")).lower()
        num_opponents = int(payload.get("num_opponents", 1))

        used = set(hole) | set(board)
        available = [c.code for c in ALL_CARDS if c.code not in used]

        if mode == "street":
            if len(hole) < 2:
                need = 2 - len(hole)
                drawn = random.sample(available, need)
                hole.extend(drawn)
            elif len(board) < 3:
                need = 3 - len(board)
                drawn = random.sample(available, need)
                board.extend(drawn)
            elif len(board) < 5:
                board.append(random.choice(available))
        else:
            # Deal 1 single next card (just like 'Deal random' in CardsButtons.java)
            if len(hole) < 2 and available:
                hole.append(random.choice(available))
            elif len(board) < 5 and available:
                board.append(random.choice(available))

        return analyze_hand(hole, board, num_opponents=num_opponents)

    def handle_vision_detect(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        img_b64 = payload.get("image_base64")
        if not img_b64:
            raise ValueError("Missing 'image_base64' in request payload")

        img_bytes = _decode_data_url(str(img_b64))
        conf_threshold = float(payload.get("conf_threshold", 0.25))
        split_y = float(payload.get("split_y", 0.58))
        stabilize = bool(payload.get("stabilize", False))
        include_analysis = bool(payload.get("include_analysis", True))
        num_opponents = int(payload.get("num_opponents", 1))

        with self._lock:
            det_out = self.detector.detect_image_bytes(img_bytes, conf_threshold=conf_threshold)
            physical = deduplicate_card_detections(
                det_out["raw_detections"], min_confidence=conf_threshold
            )
            if stabilize:
                physical = self.stabilizer.update(physical)
            mapped = map_cards_to_table(physical, split_y=split_y)

        result: Dict[str, Any] = {
            "backend": det_out["backend"],
            "model_name": det_out["model_name"],
            "image_width": det_out["image_width"],
            "image_height": det_out["image_height"],
            "raw_corner_count": len(det_out["raw_detections"]),
            "stabilized": stabilize,
            **mapped,
        }
        if include_analysis and (mapped["hole_cards"] or mapped["board_cards"]):
            result["analysis"] = analyze_hand(
                mapped["hole_cards"], mapped["board_cards"], num_opponents=num_opponents
            )
        return result

    def handle_demo_scene(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        street = str(payload.get("street", "flop"))
        split_y = float(payload.get("split_y", 0.56))
        num_opponents = int(payload.get("num_opponents", 1))

        scene = generate_demo_table_scene(street=street)
        img_bytes = scene["image_bytes"]

        # Synthetic PIL cartoon scenes have non-photographic card fonts, so use exact simulated
        # YOLO corner boxes by default when a real-photo YOLO model is loaded (or classical CV otherwise).
        use_sim_yolo = payload.get("use_simulated_yolo")
        if use_sim_yolo is None:
            use_sim_yolo = self.detector.backend != "classical_cv_fallback"

        if bool(use_sim_yolo):
            raw_dets = scene["simulated_yolo_corners"]
            backend = "simulated_yolo_corners"
            model_name = "synthetic_corner_gt"
        else:
            det_out = self.detector.detect_image_bytes(img_bytes)
            raw_dets = det_out["raw_detections"]
            backend = det_out["backend"]
            model_name = det_out["model_name"]

        physical = deduplicate_card_detections(raw_dets)
        mapped = map_cards_to_table(physical, split_y=split_y)
        analysis = analyze_hand(
            mapped["hole_cards"], mapped["board_cards"], num_opponents=num_opponents
        )
        return {
            "image_data_url": _encode_data_url(img_bytes, "image/jpeg"),
            "image_width": scene["width"],
            "image_height": scene["height"],
            "backend": backend,
            "model_name": model_name,
            "raw_corner_count": len(raw_dets),
            "ground_truth": {
                "hole_cards": scene["ground_truth_hole"],
                "board_cards": scene["ground_truth_board"],
            },
            **mapped,
            "analysis": analysis,
        }

    def handle_sample_image(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sample_name = Path(str(payload.get("name", "scene_2c.png"))).name
        sample_path = ASSETS_DIR / "samples" / sample_name
        if not sample_path.is_file():
            raise FileNotFoundError(f"Sample image not found: {sample_name}")

        img_bytes = sample_path.read_bytes()
        mime = mimetypes.guess_type(sample_path.name)[0] or "image/png"
        split_y = float(payload.get("split_y", 0.58))

        det_out = self.detector.detect_image_bytes(img_bytes)
        physical = deduplicate_card_detections(det_out["raw_detections"])
        mapped = map_cards_to_table(physical, split_y=split_y)
        return {
            "sample_name": sample_name,
            "image_data_url": _encode_data_url(img_bytes, mime),
            "image_width": det_out["image_width"],
            "image_height": det_out["image_height"],
            "backend": det_out["backend"],
            "model_name": det_out["model_name"],
            "raw_corner_count": len(det_out["raw_detections"]),
            **mapped,
        }


def create_http_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    app: PokerVisionApp | None = None,
) -> Tuple[ThreadingHTTPServer, PokerVisionApp]:
    controller = app or PokerVisionApp()

    class RequestHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep server stdout concise
            return

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, text: str, content_type: str = "text/plain; charset=utf-8", filename: str | None = None) -> None:
            body = text.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _serve_file(self, base_dir: Path, rel_path: str) -> None:
            target = (base_dir / rel_path).resolve()
            if not str(target).startswith(str(base_dir.resolve())) or not target.is_file():
                self._send_json({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)
                return
            mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                if path in ("/", "/index.html"):
                    self._serve_file(STATIC_DIR, "index.html")
                elif path.startswith("/static/"):
                    self._serve_file(STATIC_DIR, path[len("/static/") :])
                elif path.startswith("/assets/"):
                    self._serve_file(ASSETS_DIR, path[len("/assets/") :])
                elif path == "/api/status":
                    self._send_json(controller.get_status())
                elif path == "/api/history":
                    qs = parse_qs(parsed.query)
                    limit = int(qs.get("limit", ["50"])[0])
                    self._send_json({"entries": controller.history.list_entries(limit=limit)})
                elif path == "/api/history/export.txt":
                    self._send_text(
                        controller.history.export_text(limit=200),
                        content_type="text/plain; charset=utf-8",
                        filename="hand_logs.txt",
                    )
                elif path == "/api/history/export.json":
                    entries = controller.history.list_entries(limit=200)
                    self._send_text(
                        json.dumps(entries, indent=2),
                        content_type="application/json; charset=utf-8",
                        filename="hand_logs.json",
                    )
                else:
                    self._send_json({"error": f"Unknown route: {path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                payload = self._read_json_body()
                if path == "/api/poker/analyze":
                    self._send_json(controller.handle_analyze(payload))
                elif path == "/api/poker/deal-random":
                    self._send_json(controller.handle_deal_random(payload))
                elif path == "/api/vision/detect":
                    self._send_json(controller.handle_vision_detect(payload))
                elif path == "/api/vision/demo-scene":
                    self._send_json(controller.handle_demo_scene(payload))
                elif path == "/api/vision/sample":
                    self._send_json(controller.handle_sample_image(payload))
                elif path == "/api/vision/reset-stabilizer":
                    controller.stabilizer.reset()
                    self._send_json({"ok": True})
                elif path == "/api/vision/reload-model":
                    preferred = payload.get("model_path")
                    status = controller.detector.reload_models(preferred_path=preferred)
                    self._send_json({"ok": True, "detector": status})
                elif path == "/api/history":
                    hole = payload.get("hole_cards") or []
                    board = payload.get("board_cards") or []
                    if len(hole) + len(board) < 2:
                        raise ValueError("Deal or detect at least 2 cards before logging a hand.")
                    num_opp = int(payload.get("num_opponents", 1))
                    analysis = analyze_hand(hole, board, num_opponents=num_opp)
                    entry = controller.history.add_entry(
                        analysis=analysis,
                        source=str(payload.get("source", "manual")),
                        notes=str(payload.get("notes", "")),
                    )
                    self._send_json({"ok": True, "entry": entry})
                elif path == "/api/history/clear":
                    controller.history.clear()
                    self._send_json({"ok": True})
                else:
                    self._send_json({"error": f"Unknown route: {path}"}, status=HTTPStatus.NOT_FOUND)
            except (ValueError, KeyError, FileNotFoundError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path.startswith("/api/history/"):
                try:
                    entry_id = int(path.rsplit("/", 1)[-1])
                    deleted = controller.history.delete_entry(entry_id)
                    self._send_json({"ok": deleted})
                except ValueError:
                    self._send_json({"error": "Invalid history entry id"}, status=HTTPStatus.BAD_REQUEST)
            else:
                self._send_json({"error": f"Unknown route: {path}"}, status=HTTPStatus.NOT_FOUND)

    httpd = ThreadingHTTPServer((host, port), RequestHandler)
    return httpd, controller


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    httpd, controller = create_http_server(host=host, port=port)
    actual_host, actual_port = httpd.server_address[:2]
    det = controller.detector.status()
    print(f"Texas Hold'em Vision & Probability Studio running at http://{actual_host}:{actual_port}")
    print(f"Active Vision Backend: {det['backend']} (models dir: {det['models_dir']})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        httpd.server_close()
