"""Synthetic poker-table scene generator for instant end-to-end Vision + Poker testing.

Renders realistic playing cards onto a green felt poker table (with corner indices, center pips,
and known ground-truth YOLO corner boxes) so you can test spatial Hole-vs-Board detection,
corner clustering, and live equity calculation directly in the browser with 1 click — even
without a physical webcam or trained `.pt` weights!
"""

from __future__ import annotations

import io
import random
from typing import Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from poker.cards import ALL_CARDS, RANK_CHARS, SUIT_CHARS, Card, Suit, parse_cards


def _draw_pip_shape(draw: ImageDraw.ImageDraw, suit: Suit, cx: int, cy: int, size: int, color: Tuple[int, int, int]) -> None:
    s = size
    if suit == Suit.DIAMONDS:
        draw.polygon([(cx, cy - s), (cx + int(s * 0.78), cy), (cx, cy + s), (cx - int(s * 0.78), cy)], fill=color)
    elif suit == Suit.HEARTS:
        r = max(2, int(s * 0.48))
        draw.ellipse([cx - int(s * 0.82), cy - int(s * 0.82), cx - int(s * 0.82) + 2 * r, cy - int(s * 0.82) + 2 * r], fill=color)
        draw.ellipse([cx + int(s * 0.82) - 2 * r, cy - int(s * 0.82), cx + int(s * 0.82), cy - int(s * 0.82) + 2 * r], fill=color)
        draw.polygon([(cx - int(s * 0.86), cy - int(s * 0.22)), (cx + int(s * 0.86), cy - int(s * 0.22)), (cx, cy + s)], fill=color)
    elif suit == Suit.CLUBS:
        r = max(2, int(s * 0.42))
        draw.ellipse([cx - r, cy - int(s * 0.95), cx + r, cy - int(s * 0.95) + 2 * r], fill=color)
        draw.ellipse([cx - int(s * 0.88), cy - int(s * 0.22), cx - int(s * 0.88) + 2 * r, cy - int(s * 0.22) + 2 * r], fill=color)
        draw.ellipse([cx + int(s * 0.88) - 2 * r, cy - int(s * 0.22), cx + int(s * 0.88), cy - int(s * 0.22) + 2 * r], fill=color)
        draw.polygon([(cx, cy), (cx - int(s * 0.32), cy + s), (cx + int(s * 0.32), cy + s)], fill=color)
    else:  # SPADES
        r = max(2, int(s * 0.42))
        draw.polygon([(cx, cy - s), (cx - int(s * 0.88), cy + int(s * 0.12)), (cx + int(s * 0.88), cy + int(s * 0.12))], fill=color)
        draw.ellipse([cx - int(s * 0.85), cy - int(s * 0.15), cx - int(s * 0.85) + 2 * r, cy - int(s * 0.15) + 2 * r], fill=color)
        draw.ellipse([cx + int(s * 0.85) - 2 * r, cy - int(s * 0.15), cx + int(s * 0.85), cy - int(s * 0.15) + 2 * r], fill=color)
        draw.polygon([(cx, cy + int(s * 0.1)), (cx - int(s * 0.32), cy + s), (cx + int(s * 0.32), cy + s)], fill=color)


_PIP_LAYOUTS = {
    1: [(0.5, 0.5)],
    2: [(0.5, 0.24), (0.5, 0.76)],
    3: [(0.5, 0.22), (0.5, 0.50), (0.5, 0.78)],
    4: [(0.34, 0.24), (0.66, 0.24), (0.34, 0.76), (0.66, 0.76)],
    5: [(0.34, 0.24), (0.66, 0.24), (0.5, 0.50), (0.34, 0.76), (0.66, 0.76)],
    6: [(0.34, 0.22), (0.66, 0.22), (0.34, 0.50), (0.66, 0.50), (0.34, 0.78), (0.66, 0.78)],
    7: [(0.34, 0.22), (0.66, 0.22), (0.5, 0.36), (0.34, 0.50), (0.66, 0.50), (0.34, 0.78), (0.66, 0.78)],
    8: [(0.34, 0.20), (0.66, 0.20), (0.34, 0.40), (0.66, 0.40), (0.34, 0.60), (0.66, 0.60), (0.34, 0.80), (0.66, 0.80)],
    9: [(0.34, 0.20), (0.66, 0.20), (0.34, 0.40), (0.66, 0.40), (0.5, 0.50), (0.34, 0.60), (0.66, 0.60), (0.34, 0.80), (0.66, 0.80)],
    10: [(0.34, 0.19), (0.66, 0.19), (0.5, 0.31), (0.34, 0.42), (0.66, 0.42), (0.34, 0.58), (0.66, 0.58), (0.5, 0.69), (0.34, 0.81), (0.66, 0.81)],
}


def render_card_sprite(card: Card, card_w: int = 112, card_h: int = 160) -> Tuple[Image.Image, List[Tuple[int, int, int, int]]]:
    """Render a crisp RGBA playing card and return `(image, [top_left_corner_box, bottom_right_corner_box])`."""
    img = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Drop shadow + crisp white card body
    draw.rounded_rectangle([2, 3, card_w - 1, card_h - 1], radius=10, fill=(10, 28, 18, 110))
    draw.rounded_rectangle([0, 0, card_w - 3, card_h - 3], radius=10, fill=(252, 252, 250, 255), outline=(210, 214, 212, 255), width=2)

    is_red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
    color = (212, 38, 46) if is_red else (24, 28, 34)
    rank_str = RANK_CHARS[card.rank]

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 17)
        center_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
        center_font = font

    # Top-left corner index
    draw.text((8, 6), rank_str, fill=color, font=font)
    _draw_pip_shape(draw, card.suit, 15, 34, 7, color)
    tl_box = (5, 5, 29, 44)

    # Bottom-right corner index
    br_x = card_w - (28 if len(rank_str) == 2 else 21)
    draw.text((br_x, card_h - 27), rank_str, fill=color, font=font)
    _draw_pip_shape(draw, card.suit, card_w - 17, card_h - 38, 7, color)
    br_box = (card_w - 32, card_h - 47, card_w - 6, card_h - 6)

    # Center pips or court emblem
    rank_num = int(card.rank) + 2
    if rank_num == 14:
        _draw_pip_shape(draw, card.suit, card_w // 2, card_h // 2, 22, color)
    elif 2 <= rank_num <= 10:
        for px, py in _PIP_LAYOUTS[rank_num]:
            _draw_pip_shape(draw, card.suit, int(px * card_w), int(py * card_h), 10, color)
    else:
        # Face cards: framed court box with rank initial + suit pip
        draw.rounded_rectangle([28, 32, card_w - 30, card_h - 34], radius=6, outline=(*color, 180), width=2)
        draw.text((card_w // 2 - 14, card_h // 2 - 30), rank_str, fill=color, font=center_font)
        _draw_pip_shape(draw, card.suit, card_w // 2, card_h // 2 + 26, 13, color)

    return img, [tl_box, br_box]


def generate_demo_table_scene(
    street: str = "flop",
    hole_cards: Sequence[str] | None = None,
    board_cards: Sequence[str] | None = None,
    width: int = 900,
    height: int = 560,
    seed: int | None = None,
) -> Dict:
    """Create a synthetic poker table JPEG + exact corner detections for testing the vision pipeline."""
    rng = random.Random(seed)
    street_board_counts = {"preflop": 0, "flop": 3, "turn": 4, "river": 5}
    board_target = street_board_counts.get(street.lower(), 3)

    if hole_cards is not None or board_cards is not None:
        chosen_hole = parse_cards(hole_cards or [])
        chosen_board = parse_cards(board_cards or [])
    else:
        sampled = rng.sample(list(ALL_CARDS), 2 + board_target)
        chosen_hole = sampled[:2]
        chosen_board = sampled[2:]

    # Subtle textured emerald casino felt
    yy, xx = np.mgrid[0:height, 0:width]
    vignette = 1.0 - 0.32 * (((xx - width / 2) / (width / 2)) ** 2 + ((yy - height / 2) / (height / 2)) ** 2)
    noise = rng.random() * 0.0 + np.random.default_rng(rng.randint(0, 1_000_000)).normal(0, 4.5, (height, width))
    felt = np.zeros((height, width, 3), dtype=np.uint8)
    felt[..., 0] = np.clip(18 * vignette + noise, 6, 45).astype(np.uint8)
    felt[..., 1] = np.clip(98 * vignette + noise, 35, 135).astype(np.uint8)
    felt[..., 2] = np.clip(58 * vignette + noise, 20, 85).astype(np.uint8)

    canvas = Image.fromarray(felt, mode="RGB").convert("RGBA")
    overlay = ImageDraw.Draw(canvas)
    # Subtle table rail ellipse
    overlay.ellipse([24, 20, width - 24, height - 20], outline=(212, 175, 55, 75), width=3)

    card_w, card_h = 108, 154
    detections: List[Dict] = []

    def _place_card(card: Card, top_x: int, top_y: int) -> None:
        jx = top_x + rng.randint(-6, 6)
        jy = top_y + rng.randint(-5, 5)
        sprite, corners = render_card_sprite(card, card_w=card_w, card_h=card_h)
        canvas.alpha_composite(sprite, (jx, jy))
        for cx1, cy1, cx2, cy2 in corners:
            detections.append(
                {
                    "label": card.code,
                    "confidence": round(rng.uniform(0.91, 0.99), 4),
                    "bbox": [
                        (jx + cx1) / width,
                        (jy + cy1) / height,
                        (jx + cx2) / width,
                        (jy + cy2) / height,
                    ],
                }
            )

    # Place community board cards in upper zone (cy ~ 0.28)
    if chosen_board:
        gap = 22
        total_w = len(chosen_board) * card_w + (len(chosen_board) - 1) * gap
        start_x = (width - total_w) // 2
        board_y = int(height * 0.14)
        for idx, card in enumerate(chosen_board):
            _place_card(card, start_x + idx * (card_w + gap), board_y)

    # Place player pocket cards in lower zone (cy ~ 0.76)
    if chosen_hole:
        gap = 24
        total_w = len(chosen_hole) * card_w + (len(chosen_hole) - 1) * gap
        start_x = (width - total_w) // 2
        hole_y = int(height * 0.64)
        for idx, card in enumerate(chosen_hole):
            _place_card(card, start_x + idx * (card_w + gap), hole_y)

    rgb = canvas.convert("RGB")
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=90)

    return {
        "image_bytes": buf.getvalue(),
        "width": width,
        "height": height,
        "ground_truth_hole": [c.code for c in chosen_hole],
        "ground_truth_board": [c.code for c in chosen_board],
        "simulated_yolo_corners": detections,
    }
