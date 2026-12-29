"""Corner-detection clustering, spatial Hole-vs-Community zone splitter, and multi-frame stabilizer.

Why corner clustering matters:
In the `playing-card-detection` YOLO dataset, each visible corner of a playing card is labeled
separately (e.g., two `3d` boxes on opposite corners of the 3 of Diamonds). Moreover, a standard
52-card Texas Hold'em deck has at most one physical copy of each card.
`deduplicate_card_detections` merges multiple corner detections of the same card into one
physical card with an accurate center `(cx, cy)` and preserves individual corner boxes for UI overlay.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Sequence

from poker.cards import parse_card


@dataclass(slots=True)
class PhysicalCardDetection:
    code: str
    confidence: float
    cx: float  # Normalized [0..1] horizontal center
    cy: float  # Normalized [0..1] vertical center
    bbox: List[float]  # Normalized [x1, y1, x2, y2] union bounding box
    corner_boxes: List[List[float]] = field(default_factory=list)
    zone: str = "board"  # 'hole' or 'board'

    def to_dict(self) -> Dict:
        card = parse_card(self.code)
        return {
            "code": card.code,
            "pretty": card.pretty,
            "card": card.to_dict(),
            "confidence": round(self.confidence, 4),
            "cx": round(self.cx, 4),
            "cy": round(self.cy, 4),
            "bbox": [round(v, 4) for v in self.bbox],
            "corner_boxes": [[round(v, 4) for v in b] for b in self.corner_boxes],
            "num_corners": len(self.corner_boxes),
            "zone": self.zone,
        }


def deduplicate_card_detections(
    raw_detections: Sequence[Dict],
    min_confidence: float = 0.25,
) -> List[PhysicalCardDetection]:
    """Group raw YOLO corner/card detections into unique physical cards from a 52-card deck."""
    grouped: Dict[str, List[Dict]] = {}
    for det in raw_detections:
        conf = float(det.get("confidence", 0.0))
        if conf < min_confidence:
            continue
        try:
            card = parse_card(str(det["label"]))
        except ValueError:
            continue
        bbox = [max(0.0, min(1.0, float(v))) for v in det["bbox"]]
        grouped.setdefault(card.code, []).append({"confidence": conf, "bbox": bbox})

    merged: List[PhysicalCardDetection] = []
    for code, items in grouped.items():
        items.sort(key=lambda x: x["confidence"], reverse=True)
        # Keep high-confidence detections; if two opposite corners of the same card are detected
        # (typically within ~0.48 normalized image diagonal), merge them to find the card center.
        anchor = items[0]
        ax = 0.5 * (anchor["bbox"][0] + anchor["bbox"][2])
        ay = 0.5 * (anchor["bbox"][1] + anchor["bbox"][3])

        cluster = [anchor]
        for other in items[1:]:
            ox = 0.5 * (other["bbox"][0] + other["bbox"][2])
            oy = 0.5 * (other["bbox"][1] + other["bbox"][3])
            dist = ((ax - ox) ** 2 + (ay - oy) ** 2) ** 0.5
            if dist <= 0.55:
                cluster.append(other)

        corner_boxes = [c["bbox"] for c in cluster]
        x1 = min(b[0] for b in corner_boxes)
        y1 = min(b[1] for b in corner_boxes)
        x2 = max(b[2] for b in corner_boxes)
        y2 = max(b[3] for b in corner_boxes)
        cx = sum(0.5 * (b[0] + b[2]) for b in corner_boxes) / len(corner_boxes)
        cy = sum(0.5 * (b[1] + b[3]) for b in corner_boxes) / len(corner_boxes)

        # Confirming 2 corners slightly boosts confidence while staying <= 0.99
        base_conf = cluster[0]["confidence"]
        bonus = 0.04 if len(cluster) >= 2 else 0.0
        merged.append(
            PhysicalCardDetection(
                code=code,
                confidence=min(0.99, base_conf + bonus) if base_conf < 0.99 else base_conf,
                cx=cx,
                cy=cy,
                bbox=[x1, y1, x2, y2],
                corner_boxes=corner_boxes,
            )
        )

    merged.sort(key=lambda c: c.confidence, reverse=True)
    return merged


def map_cards_to_table(
    cards: Sequence[PhysicalCardDetection],
    split_y: float = 0.58,
) -> Dict:
    """Assign physical cards to Pocket (bottom zone: `cy >= split_y`) and Community Board (`cy < split_y`).

    Within each zone, cards are ordered left-to-right (`cx`) matching natural dealing order.
    If more than 2 cards fall below `split_y`, the 2 lowest (`highest cy`, closest to player)
    are assigned to Pocket and remaining upper ones overflow to Community Board.
    """
    split_y = max(0.15, min(0.85, float(split_y)))
    lower = [c for c in cards if c.cy >= split_y]
    upper = [c for c in cards if c.cy < split_y]

    if len(lower) > 2:
        # Closest 2 cards to the bottom edge belong to the player's pocket
        lower.sort(key=lambda c: c.cy, reverse=True)
        overflow = lower[2:]
        lower = lower[:2]
        upper.extend(overflow)

    lower.sort(key=lambda c: c.cx)
    upper.sort(key=lambda c: c.cx)

    board = upper[:5]
    extra = upper[5:]

    for c in lower:
        c.zone = "hole"
    for c in board:
        c.zone = "board"
    for c in extra:
        c.zone = "extra"

    return {
        "split_y": round(split_y, 3),
        "hole_cards": [c.code for c in lower],
        "board_cards": [c.code for c in board],
        "extra_cards": [c.code for c in extra],
        "detections": [c.to_dict() for c in [*lower, *board, *extra]],
    }


class FrameStabilizer:
    """Temporal rolling-window filter so live webcam flicker doesn't corrupt table state."""

    def __init__(self, window_size: int = 5, min_hits: int = 3) -> None:
        self.window_size = max(1, int(window_size))
        self.min_hits = max(1, min(self.window_size, int(min_hits)))
        self._history: Deque[Dict[str, PhysicalCardDetection]] = deque(maxlen=self.window_size)

    def reset(self) -> None:
        self._history.clear()

    def update(self, detections: Sequence[PhysicalCardDetection]) -> List[PhysicalCardDetection]:
        frame_map = {d.code: d for d in detections}
        self._history.append(frame_map)

        # Before buffer warms up, scale effective threshold to available frames
        effective_hits = min(self.min_hits, len(self._history))
        counts: Counter[str] = Counter()
        for fmap in self._history:
            counts.update(fmap.keys())

        stable: List[PhysicalCardDetection] = []
        for code, hits in counts.items():
            if hits < effective_hits:
                continue
            # Average recent positions and take most recent boxes
            recent = [fmap[code] for fmap in self._history if code in fmap]
            latest = recent[-1]
            avg_cx = sum(d.cx for d in recent) / len(recent)
            avg_cy = sum(d.cy for d in recent) / len(recent)
            avg_conf = sum(d.confidence for d in recent) / len(recent)
            stable.append(
                PhysicalCardDetection(
                    code=code,
                    confidence=avg_conf,
                    cx=avg_cx,
                    cy=avg_cy,
                    bbox=latest.bbox,
                    corner_boxes=latest.corner_boxes,
                    zone=latest.zone,
                )
            )
        return stable
