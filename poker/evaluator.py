"""High-speed lookup-table 5/6/7-card Texas Hold'em hand evaluator.

Hand scores pack `(category << 20) | tiebreaker`, so integer comparison (`score_a > score_b`)
strictly orders all 5-card best hands from 2-3-4-5-7 offsuit up to a Royal Flush.
"""

from __future__ import annotations

from enum import IntEnum
from typing import Dict, Sequence

from .cards import RANK_NAMES, Card, parse_card


class HandCategory(IntEnum):
    HIGH_CARD = 0
    ONE_PAIR = 1
    TWO_PAIR = 2
    THREE_OF_A_KIND = 3
    STRAIGHT = 4
    FLUSH = 5
    FULL_HOUSE = 6
    FOUR_OF_A_KIND = 7
    STRAIGHT_FLUSH = 8


HAND_CATEGORY_NAMES: Dict[int, str] = {
    HandCategory.HIGH_CARD: "High Card",
    HandCategory.ONE_PAIR: "One Pair",
    HandCategory.TWO_PAIR: "Two Pair",
    HandCategory.THREE_OF_A_KIND: "Three of a Kind",
    HandCategory.STRAIGHT: "Straight",
    HandCategory.FLUSH: "Flush",
    HandCategory.FULL_HOUSE: "Full House",
    HandCategory.FOUR_OF_A_KIND: "Four of a Kind",
    HandCategory.STRAIGHT_FLUSH: "Straight Flush",
}

# Precomputed per-card bit tables (card_id in 0..51)
# Suit counts sit in 4-bit nibbles: suit 0 -> bits 0..3, suit 1 -> 4..7, suit 2 -> 8..11, suit 3 -> 12..15
CARD_SUIT_COUNT = tuple(1 << ((c & 3) * 4) for c in range(52))
# Suit rank bitmasks sit in 16-bit lanes: suit s -> bits (s*16 .. s*16+12)
CARD_SUIT_MASK = tuple(1 << ((c & 3) * 16 + (c >> 2)) for c in range(52))
# Rank multiplicity increments sit in 3-bit lanes: rank r -> bits (r*3 .. r*3+2)
CARD_MULT_INC = tuple(1 << ((c >> 2) * 3) for c in range(52))


def _build_tables():
    # FLUSH_SHIFT[sc_sum] -> bit shift (0, 16, 32, 48) if any suit nibble >= 5, else -1
    max_sc = 7 * (1 << 12) + 1
    flush_shift = [-1] * max_sc
    for c0 in range(8):
        for c1 in range(8 - c0):
            for c2 in range(8 - c0 - c1):
                for c3 in range(8 - c0 - c1 - c2):
                    key = c0 | (c1 << 4) | (c2 << 8) | (c3 << 12)
                    if c0 >= 5:
                        flush_shift[key] = 0
                    elif c1 >= 5:
                        flush_shift[key] = 16
                    elif c2 >= 5:
                        flush_shift[key] = 32
                    elif c3 >= 5:
                        flush_shift[key] = 48

    straight_table = [0] * 8192
    top5_table = [0] * 8192
    flush_table = [0] * 8192

    wheel_mask = (1 << 12) | (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3)
    for mask in range(8192):
        # Highest 5 set bits packed into 20-bit base-16 kicker score
        picked = 0
        kicker = 0
        for r in range(12, -1, -1):
            if mask & (1 << r):
                kicker = (kicker << 4) | r
                picked += 1
                if picked == 5:
                    break
        top5_table[mask] = kicker

        # Check 5-card straight from Ace-high (12) down to 6-high (4), then 5-high wheel (3)
        st_high = 0
        for high in range(12, 3, -1):
            win = 0x1F << (high - 4)
            if (mask & win) == win:
                st_high = high
                break
        if st_high == 0 and (mask & wheel_mask) == wheel_mask:
            st_high = 3
        straight_table[mask] = st_high

        if mask.bit_count() >= 5:
            if st_high > 0:
                flush_table[mask] = (int(HandCategory.STRAIGHT_FLUSH) << 20) | st_high
            else:
                flush_table[mask] = (int(HandCategory.FLUSH) << 20) | kicker

    return tuple(flush_shift), tuple(straight_table), tuple(top5_table), tuple(flush_table)


FLUSH_SHIFT, STRAIGHT_TABLE, TOP5_TABLE, FLUSH_TABLE = _build_tables()
MULT_CACHE: Dict[int, int] = {}


def _score_from_mult(mult: int) -> int:
    """Compute and cache non-flush hand score for a 3-bit-per-rank multiplicity integer."""
    quads = -1
    trips1 = -1
    trips2 = -1
    pair1 = -1
    pair2 = -1
    rank_mask = 0
    counts = [0] * 13

    m = mult
    for r in range(13):
        c = m & 7
        counts[r] = c
        if c:
            rank_mask |= 1 << r
        m >>= 3

    for r in range(12, -1, -1):
        c = counts[r]
        if c == 4:
            quads = r
        elif c == 3:
            if trips1 == -1:
                trips1 = r
            else:
                trips2 = r
        elif c == 2:
            if pair1 == -1:
                pair1 = r
            elif pair2 == -1:
                pair2 = r

    if quads != -1:
        kicker = 0
        for r in range(12, -1, -1):
            if r != quads and counts[r] > 0:
                kicker = r
                break
        score = (int(HandCategory.FOUR_OF_A_KIND) << 20) | (quads << 4) | kicker
        MULT_CACHE[mult] = score
        return score

    if trips1 != -1 and (trips2 != -1 or pair1 != -1):
        house_pair = max(trips2, pair1)
        score = (int(HandCategory.FULL_HOUSE) << 20) | (trips1 << 4) | house_pair
        MULT_CACHE[mult] = score
        return score

    st = STRAIGHT_TABLE[rank_mask]
    if st > 0:
        score = (int(HandCategory.STRAIGHT) << 20) | st
        MULT_CACHE[mult] = score
        return score

    if trips1 != -1:
        k = 0
        picked = 0
        for r in range(12, -1, -1):
            if r != trips1 and counts[r] > 0:
                k = (k << 4) | r
                picked += 1
                if picked == 2:
                    break
        score = (int(HandCategory.THREE_OF_A_KIND) << 20) | (trips1 << 8) | k
        MULT_CACHE[mult] = score
        return score

    if pair1 != -1 and pair2 != -1:
        kicker = 0
        for r in range(12, -1, -1):
            if r != pair1 and r != pair2 and counts[r] > 0:
                kicker = r
                break
        score = (int(HandCategory.TWO_PAIR) << 20) | (pair1 << 8) | (pair2 << 4) | kicker
        MULT_CACHE[mult] = score
        return score

    if pair1 != -1:
        k = 0
        picked = 0
        for r in range(12, -1, -1):
            if r != pair1 and counts[r] > 0:
                k = (k << 4) | r
                picked += 1
                if picked == 3:
                    break
        score = (int(HandCategory.ONE_PAIR) << 20) | (pair1 << 12) | k
        MULT_CACHE[mult] = score
        return score

    score = (int(HandCategory.HIGH_CARD) << 20) | TOP5_TABLE[rank_mask]
    MULT_CACHE[mult] = score
    return score


def eval7_ids(c0: int, c1: int, c2: int, c3: int, c4: int, c5: int, c6: int) -> int:
    """Fastest O(1) path for evaluating 7 distinct card IDs (0..51)."""
    sc = (
        CARD_SUIT_COUNT[c0]
        + CARD_SUIT_COUNT[c1]
        + CARD_SUIT_COUNT[c2]
        + CARD_SUIT_COUNT[c3]
        + CARD_SUIT_COUNT[c4]
        + CARD_SUIT_COUNT[c5]
        + CARD_SUIT_COUNT[c6]
    )
    shift = FLUSH_SHIFT[sc]
    if shift >= 0:
        suits = (
            CARD_SUIT_MASK[c0]
            | CARD_SUIT_MASK[c1]
            | CARD_SUIT_MASK[c2]
            | CARD_SUIT_MASK[c3]
            | CARD_SUIT_MASK[c4]
            | CARD_SUIT_MASK[c5]
            | CARD_SUIT_MASK[c6]
        )
        return FLUSH_TABLE[(suits >> shift) & 0x1FFF]

    mult = (
        CARD_MULT_INC[c0]
        + CARD_MULT_INC[c1]
        + CARD_MULT_INC[c2]
        + CARD_MULT_INC[c3]
        + CARD_MULT_INC[c4]
        + CARD_MULT_INC[c5]
        + CARD_MULT_INC[c6]
    )
    score = MULT_CACHE.get(mult)
    if score is None:
        return _score_from_mult(mult)
    return score


def eval_ids(card_ids: Sequence[int]) -> int:
    """Evaluate 5, 6, or 7 card IDs."""
    n = len(card_ids)
    if n == 7:
        return eval7_ids(
            card_ids[0],
            card_ids[1],
            card_ids[2],
            card_ids[3],
            card_ids[4],
            card_ids[5],
            card_ids[6],
        )
    if n < 5 or n > 7:
        raise ValueError(f"Hand evaluation requires 5 to 7 cards, got {n}")

    sc = 0
    suits = 0
    mult = 0
    for cid in card_ids:
        sc += CARD_SUIT_COUNT[cid]
        suits |= CARD_SUIT_MASK[cid]
        mult += CARD_MULT_INC[cid]

    shift = FLUSH_SHIFT[sc]
    if shift >= 0:
        return FLUSH_TABLE[(suits >> shift) & 0x1FFF]
    score = MULT_CACHE.get(mult)
    if score is None:
        return _score_from_mult(mult)
    return score


def evaluate_cards(cards: Sequence[Card | str | int]) -> int:
    """Evaluate 5 to 7 cards (Card instances, strings like 'Ah', or integer IDs)."""
    ids = [c.id if isinstance(c, Card) else parse_card(c).id for c in cards]
    return eval_ids(ids)


def score_category(score: int) -> HandCategory:
    return HandCategory(score >> 20)


def format_hand_rank(score: int) -> str:
    """Human-friendly description of an evaluated hand score (e.g., 'Royal Flush', 'Full House, Aces full of Kings')."""
    cat = score_category(score)
    sub = score & 0xFFFFF

    if cat == HandCategory.STRAIGHT_FLUSH:
        if sub == 12:
            return "Royal Flush"
        return f"Straight Flush ({RANK_NAMES[sub]}-high)"
    if cat == HandCategory.FOUR_OF_A_KIND:
        q = (sub >> 4) & 0xF
        return f"Four of a Kind ({RANK_NAMES[q]}s)"
    if cat == HandCategory.FULL_HOUSE:
        t = (sub >> 4) & 0xF
        p = sub & 0xF
        return f"Full House ({RANK_NAMES[t]}s full of {RANK_NAMES[p]}s)"
    if cat == HandCategory.FLUSH:
        top = (sub >> 16) & 0xF
        return f"Flush ({RANK_NAMES[top]}-high)"
    if cat == HandCategory.STRAIGHT:
        return f"Straight ({RANK_NAMES[sub]}-high)"
    if cat == HandCategory.THREE_OF_A_KIND:
        t = (sub >> 8) & 0xF
        return f"Three of a Kind ({RANK_NAMES[t]}s)"
    if cat == HandCategory.TWO_PAIR:
        p1 = (sub >> 8) & 0xF
        p2 = (sub >> 4) & 0xF
        return f"Two Pair ({RANK_NAMES[p1]}s & {RANK_NAMES[p2]}s)"
    if cat == HandCategory.ONE_PAIR:
        p = (sub >> 12) & 0xF
        return f"One Pair ({RANK_NAMES[p]}s)"
    top = (sub >> 16) & 0xF
    return f"High Card ({RANK_NAMES[top]}-high)"
