"""Vision package: YOLO / Classical CV playing-card detection, corner clustering, and spatial table mapping."""

from .demo_scenes import generate_demo_table_scene
from .detector import CardDetector, RawDetection
from .table_mapper import FrameStabilizer, PhysicalCardDetection, deduplicate_card_detections, map_cards_to_table

__all__ = [
    "CardDetector",
    "RawDetection",
    "PhysicalCardDetection",
    "FrameStabilizer",
    "deduplicate_card_detections",
    "map_cards_to_table",
    "generate_demo_table_scene",
]
