import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from app.server import PokerVisionApp, create_http_server


class TestWebAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        app = PokerVisionApp(db_path=Path(cls._tmp.name) / "test_history.db")
        cls.httpd, cls.app = create_http_server("127.0.0.1", 0, app=app)
        port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._tmp.cleanup()

    def _get(self, path: str):
        with urlopen(f"{self.base_url}{path}") as resp:
            return resp.status, resp.read().decode("utf-8")

    def _post_json(self, path: str, payload: dict):
        req = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_end_to_end_routes(self):
        status, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("Texas Hold'em Studio", html)

        status, raw_status = self._get("/api/status")
        self.assertEqual(status, 200)
        st = json.loads(raw_status)
        self.assertEqual(len(st["cards"]), 52)

        _, analysis = self._post_json(
            "/api/poker/analyze",
            {"hole_cards": ["As", "Ks"], "board_cards": ["Qs", "Js", "2d"], "num_opponents": 2},
        )
        self.assertEqual(analysis["street"], "Flop")
        self.assertGreater(analysis["outs"]["total_outs"], 0)
        self.assertEqual(analysis["preflop_strength"]["canonical"], "AKs")
        self.assertIsNotNone(analysis["preflop_strength"]["sklansky_chubukov"]["max_bb"])
        self.assertIsNotNone(analysis["alberta_ehs"])
        self.assertGreater(analysis["alberta_ehs"]["ppot"], 0.25)

        _, dealt = self._post_json(
            "/api/poker/deal-random",
            {"hole_cards": [], "board_cards": [], "mode": "street", "num_opponents": 1},
        )
        self.assertEqual(len(dealt["hole_cards"]), 2)

        _, demo = self._post_json("/api/vision/demo-scene", {"street": "flop", "split_y": 0.56})
        self.assertEqual(len(demo["hole_cards"]), 2)
        self.assertEqual(len(demo["board_cards"]), 3)

        _, sample = self._post_json("/api/vision/sample", {"name": "scene_2c.png"})
        self.assertEqual(sample["detections"][0]["code"], "2c")

        _, logged = self._post_json(
            "/api/history",
            {"hole_cards": ["As", "Ks"], "board_cards": ["Qs", "Js", "10s"], "source": "vision"},
        )
        self.assertEqual(logged["entry"]["hand_summary"], "Royal Flush")

        _, txt_export = self._get("/api/history/export.txt")
        self.assertIn("Royal Flush", txt_export)


if __name__ == "__main__":
    unittest.main()
