import tempfile
import unittest
from pathlib import Path

from dataset.convert_voc_yolo import convert_xml_annotation
from vision import (
    CardDetector,
    FrameStabilizer,
    deduplicate_card_detections,
    generate_demo_table_scene,
    map_cards_to_table,
)


class TestVisionPipeline(unittest.TestCase):
    def test_dual_corner_deduplication_and_zone_mapping(self):
        # Two opposite corners of '3d' in upper board zone + two corners of 'As' and 'Ks' in lower pocket zone
        raw = [
            {"label": "3d", "confidence": 0.92, "bbox": [0.40, 0.20, 0.44, 0.26]},
            {"label": "3d", "confidence": 0.88, "bbox": [0.50, 0.34, 0.54, 0.40]},
            {"label": "As", "confidence": 0.95, "bbox": [0.35, 0.70, 0.38, 0.76]},
            {"label": "As", "confidence": 0.91, "bbox": [0.43, 0.82, 0.46, 0.88]},
            {"label": "Ks", "confidence": 0.90, "bbox": [0.55, 0.72, 0.58, 0.78]},
        ]
        physical = deduplicate_card_detections(raw)
        self.assertEqual(len(physical), 3)
        card_3d = next(c for c in physical if c.code == "3d")
        self.assertEqual(len(card_3d.corner_boxes), 2)

        mapped = map_cards_to_table(physical, split_y=0.58)
        self.assertEqual(mapped["hole_cards"], ["As", "Ks"])
        self.assertEqual(mapped["board_cards"], ["3d"])

    def test_frame_stabilizer_filters_single_frame_noise(self):
        stab = FrameStabilizer(window_size=4, min_hits=3)
        base = deduplicate_card_detections(
            [{"label": "Ah", "confidence": 0.9, "bbox": [0.4, 0.7, 0.45, 0.78]}]
        )
        noisy = deduplicate_card_detections(
            [
                {"label": "Ah", "confidence": 0.9, "bbox": [0.4, 0.7, 0.45, 0.78]},
                {"label": "2c", "confidence": 0.4, "bbox": [0.1, 0.2, 0.14, 0.26]},
            ]
        )
        stab.update(base)
        stab.update(base)
        out = stab.update(noisy)
        codes = [c.code for c in out]
        self.assertIn("Ah", codes)
        self.assertNotIn("2c", codes)

    def test_classical_cv_detects_real_repo_sample_and_demo_scene(self):
        det = CardDetector()
        det.reload_models("classical_cv")
        sample_path = Path(__file__).resolve().parent.parent / "assets" / "samples" / "scene_2c.png"
        out_real = det.detect_image_bytes(sample_path.read_bytes())
        phys_real = deduplicate_card_detections(out_real["raw_detections"])
        self.assertEqual([c.code for c in phys_real], ["2c"])

        demo = generate_demo_table_scene(
            "flop", hole_cards=["Ah", "Kd"], board_cards=["Qs", "10d", "4c"], seed=11
        )
        out_demo = det.detect_image_bytes(demo["image_bytes"])
        mapped = map_cards_to_table(deduplicate_card_detections(out_demo["raw_detections"]), split_y=0.55)
        self.assertEqual(mapped["hole_cards"], ["Ah", "Kd"])
        self.assertEqual(mapped["board_cards"], ["Qs", "10d", "4c"])

    def test_installed_yolo_models_load_and_detect_real_photo(self):
        det = CardDetector()
        if not det.status()["yolo_active"]:
            self.skipTest("Ultralytics / .pt weights not active in this Python interpreter")
        sample_path = Path(__file__).resolve().parent.parent / "assets" / "samples" / "scene_2c.png"
        img_bytes = sample_path.read_bytes()
        for weight_path in det.available_weight_files():
            st = det.reload_models(weight_path)
            self.assertEqual(st["backend"], "ultralytics_yolo", f"Failed loading {weight_path}: {st['last_error']}")
            out = det.detect_image_bytes(img_bytes)
            codes = [c.code for c in deduplicate_card_detections(out["raw_detections"])]
            self.assertIn("2c", codes, f"{weight_path} missed 2c on scene_2c.png")

    def test_voc_xml_to_yolo_conversion(self):
        xml_content = """<annotation>
            <size><width>400</width><height>200</height></size>
            <object>
                <name>Ah</name>
                <difficult>0</difficult>
                <bndbox><xmin>100</xmin><ymin>50</ymin><xmax>140</xmax><ymax>90</ymax></bndbox>
            </object>
        </annotation>"""
        with tempfile.TemporaryDirectory() as tmp:
            xml_p = Path(tmp) / "sample.xml"
            xml_p.write_text(xml_content)
            lines = convert_xml_annotation(xml_p, ["Ah", "Kh"])
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith("0 0.300000 0.350000 0.100000 0.200000"))


if __name__ == "__main__":
    unittest.main()
