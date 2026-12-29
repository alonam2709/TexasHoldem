"""Unified Playing-Card Detector supporting Ultralytics YOLO, OpenCV DNN, and Classical CV fallback.

Backend priority:
1. Ultralytics YOLOv8 / YOLO11 (`.pt` or `.onnx` in `models/` or `YOLO_MODEL_PATH`).
2. OpenCV DNN (`cv2.dnn`) with `.onnx` or Darknet YOLOv3 (`.weights` + `.cfg`).
3. Built-in NumPy/SciPy/Pillow Classical Card Inspector (zero external ML install needed):
   segments bright playing cards on contrasting backgrounds (such as `test/scene.png` or
   synthetic/webcam card scenes), locates corner index boxes, counts center pips, and classifies
   suit color & geometry so vision detection works out of the box immediately!
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageFont
from scipy import ndimage

from poker.cards import RANK_CHARS, SUIT_CHARS, parse_card


@dataclass(slots=True)
class RawDetection:
    label: str
    confidence: float
    bbox: List[float]  # Normalized [x1, y1, x2, y2]

    def to_dict(self) -> Dict:
        return {
            "label": self.label,
            "confidence": round(self.confidence, 4),
            "bbox": [round(v, 4) for v in self.bbox],
        }


def _load_class_names(names_path: Path) -> List[str]:
    if names_path.exists():
        return [ln.strip() for ln in names_path.read_text().splitlines() if ln.strip()]
    return [f"{r}{s}" for s in ("h", "d", "c", "s") for r in reversed(RANK_CHARS)]


def _build_rank_glyph_templates() -> Dict[str, np.ndarray]:
    """Pre-render normalized 24x24 binary templates for court/number corner rank recognition."""
    templates: Dict[str, np.ndarray] = {}
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    except OSError:
        font = ImageFont.load_default()

    for r_str in RANK_CHARS:
        canvas = Image.new("L", (40, 40), 0)
        from PIL import ImageDraw

        d = ImageDraw.Draw(canvas)
        d.text((4, 4), r_str, fill=255, font=font)
        arr = np.array(canvas) > 90
        ys, xs = np.where(arr)
        if len(xs) == 0:
            continue
        crop = Image.fromarray((arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1] * 255).astype(np.uint8))
        resized = np.array(crop.resize((24, 24), Image.Resampling.BILINEAR)) > 110
        templates[r_str] = resized.astype(np.float32)
    return templates


_RANK_TEMPLATES = _build_rank_glyph_templates()


class CardDetector:
    def __init__(
        self,
        models_dir: str | Path = "models",
        names_path: str | Path = "dataset/cards.names",
    ) -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.names_path = Path(names_path)
        self.class_names = _load_class_names(self.names_path)

        self.backend = "classical_cv_fallback"
        self.model_name: Optional[str] = None
        self.last_error: Optional[str] = None
        self._yolo_model = None
        self._cv2_net = None
        self.reload_models()

    def available_weight_files(self) -> List[str]:
        exts = ("*.pt", "*.onnx", "*.weights")
        found: List[Path] = []
        for pattern in exts:
            found.extend(sorted(self.models_dir.glob(pattern)))
        env_model = os.environ.get("YOLO_MODEL_PATH")
        if env_model and Path(env_model).is_file():
            found.insert(0, Path(env_model))
        return [str(p) for p in found]

    def reload_models(self, preferred_path: str | None = None) -> Dict:
        self._yolo_model = None
        self._cv2_net = None
        self.backend = "classical_cv_fallback"
        self.model_name = None
        self.last_error = None

        if preferred_path == "classical_cv":
            return self.status()

        if preferred_path:
            p = Path(preferred_path)
            if not p.is_file():
                p = self.models_dir / preferred_path
            candidates = [p]
        else:
            candidates = [Path(p) for p in self.available_weight_files()]
        candidates = [p for p in candidates if p.is_file()]

        for path in candidates:
            # 1. Try Ultralytics YOLO (.pt or .onnx)
            if path.suffix.lower() in (".pt", ".onnx"):
                try:
                    from ultralytics import YOLO  # type: ignore

                    self._yolo_model = YOLO(str(path))
                    self.backend = "ultralytics_yolo"
                    self.model_name = path.name
                    self.last_error = None
                    return self.status()
                except Exception as exc:
                    self.last_error = f"{path.name}: {exc}"

            # 2. Try OpenCV DNN (.onnx or .weights + .cfg)
            if path.suffix.lower() in (".onnx", ".weights"):
                try:
                    import cv2  # type: ignore

                    if path.suffix.lower() == ".onnx":
                        self._cv2_net = cv2.dnn.readNetFromONNX(str(path))
                        self.backend = "opencv_dnn_onnx"
                        self.model_name = path.name
                        self.last_error = None
                        return self.status()
                    cfg_path = path.with_suffix(".cfg")
                    if cfg_path.is_file():
                        self._cv2_net = cv2.dnn.readNetFromDarknet(str(cfg_path), str(path))
                        self.backend = "opencv_dnn_darknet"
                        self.model_name = path.name
                        self.last_error = None
                        return self.status()
                except Exception as exc:
                    self.last_error = f"{path.name}: {exc}"

        return self.status()

    def status(self) -> Dict:
        weight_files = self.available_weight_files()
        return {
            "backend": self.backend,
            "model_name": self.model_name,
            "yolo_active": self.backend != "classical_cv_fallback",
            "last_error": self.last_error,
            "available_weights": weight_files,
            "available_models": [
                {"name": Path(w).name, "path": w} for w in weight_files
            ],
            "num_classes": len(self.class_names),
            "models_dir": str(self.models_dir),
        }

    def detect_image_bytes(self, image_bytes: bytes, conf_threshold: float = 0.25) -> Dict:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return self.detect_pil(img, conf_threshold=conf_threshold)

    def detect_pil(self, img: Image.Image, conf_threshold: float = 0.25) -> Dict:
        w, h = img.size
        if self.backend == "ultralytics_yolo" and self._yolo_model is not None:
            raw = self._detect_ultralytics(img, conf_threshold)
        elif self.backend.startswith("opencv_dnn") and self._cv2_net is not None:
            raw = self._detect_opencv_dnn(img, conf_threshold)
        else:
            raw = self._detect_classical_cv(img)

        return {
            "backend": self.backend,
            "model_name": self.model_name,
            "image_width": w,
            "image_height": h,
            "raw_detections": [r.to_dict() for r in raw],
        }

    def _detect_ultralytics(self, img: Image.Image, conf_threshold: float) -> List[RawDetection]:
        w, h = img.size
        results = self._yolo_model.predict(img, conf=conf_threshold, verbose=False)
        detections: List[RawDetection] = []
        for res in results:
            names = res.names or {i: n for i, n in enumerate(self.class_names)}
            for box in res.boxes:
                cls_id = int(box.cls[0].item())
                conf = float(box.conf[0].item())
                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
                raw_label = str(names.get(cls_id, self.class_names[cls_id] if cls_id < len(self.class_names) else ""))
                try:
                    label = parse_card(raw_label).code
                except ValueError:
                    continue
                detections.append(
                    RawDetection(
                        label=label,
                        confidence=conf,
                        bbox=[x1 / w, y1 / h, x2 / w, y2 / h],
                    )
                )
        return detections

    def _detect_opencv_dnn(self, img: Image.Image, conf_threshold: float) -> List[RawDetection]:
        import cv2  # type: ignore

        arr = np.array(img)
        h, w = arr.shape[:2]
        blob = cv2.dnn.blobFromImage(arr, 1 / 255.0, (640, 640), swapRB=False, crop=False)
        self._cv2_net.setInput(blob)
        layer_names = self._cv2_net.getUnconnectedOutLayersNames()
        outputs = self._cv2_net.forward(layer_names)

        boxes_px: List[List[int]] = []
        confs: List[float] = []
        cls_ids: List[int] = []

        for out in outputs:
            pred = np.squeeze(out)
            if pred.ndim == 2 and pred.shape[0] in (56, 57) and pred.shape[1] > 100:
                pred = pred.T  # YOLOv8/11 ONNX shape (84/56, N) -> (N, 56)
            if pred.ndim != 2:
                continue
            for row in pred:
                if len(row) == 52 + 4:
                    scores = row[4:]
                    cid = int(np.argmax(scores))
                    score = float(scores[cid])
                    cx, cy, bw, bh = row[:4]
                    scale_x, scale_y = w / 640.0, h / 640.0
                    x1 = int((cx - bw / 2) * scale_x)
                    y1 = int((cy - bh / 2) * scale_y)
                    pw, ph = int(bw * scale_x), int(bh * scale_y)
                elif len(row) >= 52 + 5:
                    obj = float(row[4])
                    scores = row[5 : 5 + 52]
                    cid = int(np.argmax(scores))
                    score = obj * float(scores[cid])
                    cx, cy, bw, bh = row[:4]
                    x1 = int((cx - bw / 2) * w)
                    y1 = int((cy - bh / 2) * h)
                    pw, ph = int(bw * w), int(bh * h)
                else:
                    continue
                if score >= conf_threshold:
                    boxes_px.append([x1, y1, pw, ph])
                    confs.append(score)
                    cls_ids.append(cid)

        detections: List[RawDetection] = []
        if boxes_px:
            idxs = cv2.dnn.NMSBoxes(boxes_px, confs, conf_threshold, 0.45)
            for idx in np.array(idxs).flatten():
                x1, y1, pw, ph = boxes_px[int(idx)]
                cid = cls_ids[int(idx)]
                if cid >= len(self.class_names):
                    continue
                detections.append(
                    RawDetection(
                        label=parse_card(self.class_names[cid]).code,
                        confidence=confs[int(idx)],
                        bbox=[x1 / w, y1 / h, (x1 + pw) / w, (y1 + ph) / h],
                    )
                )
        return detections

    def _detect_classical_cv(self, img: Image.Image) -> List[RawDetection]:
        """Fallback card-contour + corner-symbol + center-pip recognizer (NumPy + SciPy + PIL).

        Detects white playing cards on contrasting table/binder surfaces (including `test/scene.png`
        and synthetic table renders) and emits corner bounding boxes matching YOLO's format.
        """
        arr = np.asarray(img, dtype=np.int16)
        h, w = arr.shape[:2]
        img_area = float(h * w)

        # 1. Segment bright, low-saturation card bodies against colored felt/desk backgrounds
        min_c = arr.min(axis=2)
        max_c = arr.max(axis=2)
        white_mask = (min_c > 165) & ((max_c - min_c) < 55)
        # Open slightly to sever thin specular highlights touching the card edge, then fill interior pips
        white_mask = ndimage.binary_opening(white_mask, structure=np.ones((3, 3), dtype=bool))
        filled_cards = ndimage.binary_fill_holes(white_mask)

        labeled, num_Conn = ndimage.label(filled_cards)
        if num_Conn == 0:
            return []

        slices = ndimage.find_objects(labeled)
        detections: List[RawDetection] = []

        for comp_idx, sl in enumerate(slices, start=1):
            if sl is None:
                continue
            ys, xs = sl
            cy1, cy2 = ys.start, ys.stop
            cx1, cx2 = xs.start, xs.stop
            cw, ch = cx2 - cx1, cy2 - cy1
            box_area = float(cw * ch)

            if box_area < 0.008 * img_area or box_area > 0.72 * img_area:
                continue
            aspect = min(cw, ch) / max(cw, ch)
            if aspect < 0.48 or aspect > 0.88:
                continue

            comp_mask = labeled[ys, xs] == comp_idx
            fill_ratio = float(comp_mask.sum()) / box_area
            if fill_ratio < 0.72:
                continue

            card_rgb = arr[ys, xs]
            # If card is landscape, rotate crop upright for analysis while mapping boxes back
            is_landscape = cw > ch
            work_rgb = np.rot90(card_rgb, k=1) if is_landscape else card_rgb
            work_mask = np.rot90(comp_mask, k=1) if is_landscape else comp_mask
            wh, ww = work_rgb.shape[:2]

            code, conf, corner_rects = self._classify_upright_card(work_rgb, work_mask)
            if code is None:
                continue

            for rx1, ry1, rx2, ry2 in corner_rects:
                if is_landscape:
                    # Inverse of np.rot90(k=1): (r, c) in rotated -> (c, cw - 1 - r) in original crop
                    ox1, oy1 = ry1, cw - rx2
                    ox2, oy2 = ry2, cw - rx1
                else:
                    ox1, oy1, ox2, oy2 = rx1, ry1, rx2, ry2

                detections.append(
                    RawDetection(
                        label=code,
                        confidence=conf,
                        bbox=[
                            max(0.0, (cx1 + ox1) / w),
                            max(0.0, (cy1 + oy1) / h),
                            min(1.0, (cx1 + ox2) / w),
                            min(1.0, (cy1 + oy2) / h),
                        ],
                    )
                )

        return detections

    def _classify_upright_card(
        self, card_rgb: np.ndarray, card_mask: np.ndarray
    ) -> Tuple[Optional[str], float, List[Tuple[int, int, int, int]]]:
        ch, cw = card_rgb.shape[:2]
        if ch < 40 or cw < 28:
            return None, 0.0, []

        # Shrink mask slightly to avoid edge shadows
        eroded = ndimage.binary_erosion(card_mask, iterations=max(2, min(cw, ch) // 35))
        # Foreground ink (pips & rank characters): noticeably darker than card white OR strongly red
        r, g, b = card_rgb[..., 0], card_rgb[..., 1], card_rgb[..., 2]
        redness = r - np.maximum(g, b)
        brightness = (r + g + b) // 3
        ink = eroded & ((brightness < 175) | (redness > 35))
        if int(ink.sum()) < 15:
            return None, 0.0, []

        # Suit color: Red (Hearts/Diamonds) vs Black (Clubs/Spades)
        ink_redness = redness[ink]
        is_red = float((ink_redness > 32).mean()) > 0.30

        # Extract top-left and bottom-right corner regions for corner bounding boxes & rank template match
        tl_w, tl_h = int(cw * 0.27), int(ch * 0.30)
        tl_ink = ink[:tl_h, :tl_w]
        br_ink = ink[ch - tl_h :, cw - tl_w :]

        corner_rects: List[Tuple[int, int, int, int]] = []
        if tl_ink.any():
            ys, xs = np.where(tl_ink)
            corner_rects.append((max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2), min(cw, int(xs.max()) + 3), min(ch, int(ys.max()) + 3)))
        if br_ink.any():
            ys, xs = np.where(br_ink)
            corner_rects.append(
                (
                    max(0, cw - tl_w + int(xs.min()) - 2),
                    max(0, ch - tl_h + int(ys.min()) - 2),
                    min(cw, cw - tl_w + int(xs.max()) + 3),
                    min(ch, ch - tl_h + int(ys.max()) + 3),
                )
            )
        if not corner_rects:
            corner_rects.append((int(cw * 0.04), int(ch * 0.04), int(cw * 0.26), int(ch * 0.28)))

        # Center zone (excludes corner indices) for pip counting & suit shape analysis
        center = np.zeros_like(ink)
        y_lo, y_hi = int(ch * 0.10), int(ch * 0.90)
        x_lo, x_hi = int(cw * 0.22), int(cw * 0.78)
        center[y_lo:y_hi, x_lo:x_hi] = ink[y_lo:y_hi, x_lo:x_hi]
        # Mask out top-left and bottom-right corner boxes completely so corner indices aren't counted as pips
        center[: int(ch * 0.31), : int(cw * 0.28)] = False
        center[int(ch * 0.69) :, int(cw * 0.72) :] = False

        pip_lbl, num_raw_pips = ndimage.label(center)
        min_pip_area = max(12, int(cw * ch * 0.0035))
        max_pip_area = int(cw * ch * 0.20)
        pip_masks: List[np.ndarray] = []
        for idx, sl in enumerate(ndimage.find_objects(pip_lbl), start=1):
            if sl is None:
                continue
            pm = pip_lbl[sl] == idx
            area = int(pm.sum())
            # Reject hollow court-card border frames (solid suit pips always have bbox fill >= 0.32)
            fill_ratio = float(pm.mean())
            if min_pip_area <= area <= max_pip_area and fill_ratio >= 0.32:
                pip_masks.append(pm)

        # Match top-left rank character against font templates (especially helpful for 10, J, Q, K, A)
        tmpl_rank, tmpl_score = self._match_corner_rank(tl_ink)

        pip_count = len(pip_masks)
        if tmpl_rank in ("J", "Q", "K") and tmpl_score >= 0.58 and pip_count <= 2:
            rank_str = tmpl_rank
            conf = round(min(0.93, 0.48 + 0.45 * tmpl_score), 3)
        elif 1 <= pip_count <= 10 and (tmpl_score < 0.65 or tmpl_rank in ("A", str(pip_count))):
            rank_str = "A" if pip_count == 1 else str(pip_count)
            conf = 0.86
        elif tmpl_rank is not None and tmpl_score >= 0.48:
            rank_str = tmpl_rank
            conf = round(min(0.92, 0.45 + 0.5 * tmpl_score), 3)
        elif 1 <= pip_count <= 10:
            rank_str = "A" if pip_count == 1 else str(pip_count)
            conf = 0.78
        else:
            return None, 0.0, []

        # On court cards, center components ordered top-to-bottom are [Rank Letter, Suit Pip]
        corner_pips = self._extract_corner_pip(tl_ink)
        if rank_str in ("J", "Q", "K"):
            sample_pips = [pip_masks[-1]] if len(pip_masks) >= 2 else corner_pips
        else:
            sample_pips = pip_masks[:3] if pip_masks else corner_pips
        suit_char = self._classify_suit_shape(sample_pips, is_red=is_red)

        return f"{rank_str}{suit_char}", conf, corner_rects

    @staticmethod
    def _extract_corner_pip(tl_ink: np.ndarray) -> List[np.ndarray]:
        lbl, n = ndimage.label(tl_ink)
        if n == 0:
            return []
        # Suit pip in top-left corner is the lower component below the rank glyph
        candidates: List[Tuple[int, np.ndarray]] = []
        for idx, sl in enumerate(ndimage.find_objects(lbl), start=1):
            if sl is None:
                continue
            pm = lbl[sl] == idx
            if pm.sum() >= 8:
                candidates.append((sl[0].start, pm))
        if not candidates:
            return []
        candidates.sort(key=lambda t: t[0], reverse=True)
        return [candidates[0][1]]

    @staticmethod
    def _match_corner_rank(tl_ink: np.ndarray) -> Tuple[Optional[str], float]:
        lbl, n = ndimage.label(tl_ink)
        if n == 0:
            return None, 0.0
        # Top-most glyph(s) in top-left corner represent the rank ('2'..'9', '1'+'0', 'J', 'Q', 'K', 'A')
        comps: List[Tuple[int, int, slice, slice]] = []
        for idx, sl in enumerate(ndimage.find_objects(lbl), start=1):
            if sl is None:
                continue
            pm = lbl[sl] == idx
            if pm.sum() >= 8:
                comps.append((sl[0].start, sl[1].start, sl[0], sl[1]))
        if not comps:
            return None, 0.0

        comps.sort(key=lambda c: c[0])
        top_y = comps[0][0]
        top_h = comps[0][2].stop - comps[0][2].start
        # Include adjacent digit (like '1' and '0' in '10') at roughly the same vertical level
        rank_comps = [c for c in comps if abs(c[0] - top_y) <= max(4, top_h // 2)]
        y1 = min(c[2].start for c in rank_comps)
        y2 = max(c[2].stop for c in rank_comps)
        x1 = min(c[3].start for c in rank_comps)
        x2 = max(c[3].stop for c in rank_comps)

        glyph = tl_ink[y1:y2, x1:x2]
        if len(rank_comps) >= 2 and (x2 - x1) > (y2 - y1) * 0.85:
            return "10", 0.82

        pil_g = Image.fromarray((glyph * 255).astype(np.uint8)).resize((24, 24), Image.Resampling.BILINEAR)
        vec = (np.array(pil_g) > 110).astype(np.float32)
        norm_v = float(np.linalg.norm(vec))
        if norm_v == 0:
            return None, 0.0

        best_rank = None
        best_score = 0.0
        for r_str, tmpl in _RANK_TEMPLATES.items():
            if r_str == "10":
                continue
            denom = norm_v * float(np.linalg.norm(tmpl))
            if denom > 0:
                score = float(np.sum(vec * tmpl)) / denom
                if score > best_score:
                    best_score = score
                    best_rank = r_str
        return best_rank, best_score

    @staticmethod
    def _classify_suit_shape(pip_masks: Sequence[np.ndarray], is_red: bool) -> str:
        if not pip_masks:
            return "h" if is_red else "s"

        # Normalize largest pip mask to 32x32 to inspect geometric profile cleanly
        pm = max(pip_masks, key=lambda m: m.size)
        norm = np.array(
            Image.fromarray((pm * 255).astype(np.uint8)).resize((32, 32), Image.Resampling.NEAREST)
        ) > 127

        row_widths = norm.sum(axis=1).astype(np.float32)
        fill = float(norm.mean())

        if is_red:
            # Diamonds are top-bottom symmetric and taper linearly (row width at 25% height ~ 0.50);
            # Hearts have wide rounded lobes at one end (>0.70) and strong top-vs-bottom asymmetry.
            lobe_top = float(row_widths[4:10].mean()) / 32.0
            lobe_bot = float(row_widths[22:28].mean()) / 32.0
            max_lobe = max(lobe_top, lobe_bot)
            asymmetry = abs(lobe_top - lobe_bot)
            if max_lobe > 0.70 or asymmetry > 0.14 or fill > 0.59:
                return "h"
            return "d"

        # Black suits: Club (trefoil with 3 rounded lobes -> pinched neck between top lobe and side lobes!)
        # vs Spade (smooth pointed leaf tapering monotonically from widest band to tip).
        # Check both orientations in case a pip is inverted (bottom half of real playing cards has inverted pips!).
        def _has_trefoil_pinch(arr: np.ndarray) -> bool:
            rw = arr.sum(axis=1).astype(np.float32)
            # Top lobe around rows 4..9, neck pinch around rows 9..14, wide side lobes around rows 14..22
            top_lobe = float(rw[3:9].max())
            side_lobes = float(rw[13:23].max())
            pinch = float(rw[8:14].min())
            return top_lobe >= 11.0 and side_lobes >= 20.0 and pinch <= top_lobe - 1.5

        if _has_trefoil_pinch(norm) or _has_trefoil_pinch(norm[::-1]):
            return "c"

        # Secondary trefoil check: perimeter-to-area complexity (clubs have higher boundary perimeter than spades)
        eroded = ndimage.binary_erosion(norm)
        perim = float((norm ^ eroded).sum())
        area = max(1.0, float(norm.sum()))
        compactness = (perim * perim) / area
        if compactness > 24.5:
            return "c"
        return "s"
