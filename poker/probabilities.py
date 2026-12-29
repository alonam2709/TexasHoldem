"""Exact & Monte-Carlo probability, equity, pre-flop strength, and outs engine.

Upgrades the legacy Java `YourProbabilityFormulae` & `HigherHandProbabilityFormulae` with:
1. 100% exact enumeration on Flop (1,081 runouts), Turn (46 rivers), and River (deterministic),
   plus fast Monte-Carlo sampling Pre-Flop (or partial states).
2. Win / Tie / Loss equity against 1..8 opponents (exact for 1 opponent on River, fast MC otherwise).
3. Complete opponent threat breakdown on 5-card boards (finishing `HigherHandProbabilityFormulae`).
4. Exact next-card Outs breakdown on Flop and Turn (which exact unseen cards improve your hand).
5. Both normalized Chen pre-flop strength AND legacy Java pre-flop strength for reference.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Sequence

from .cards import ALL_CARDS, Card, parse_cards
from .ehs import compute_alberta_ehs
from .evaluator import (
    HAND_CATEGORY_NAMES,
    HandCategory,
    eval7_ids,
    eval_ids,
    format_hand_rank,
    score_category,
)
from .preflop_tables import lookup_preflop_metrics


def calculate_preflop_strength(hole_cards: Sequence[Card]) -> Dict[str, float | str]:
    """Compute Chen pre-flop hand score (normalized 0-100%) and legacy Java strength."""
    if len(hole_cards) < 2:
        return {"chen_score": 0.0, "strength_pct": 0.0, "legacy_pct": 0.0, "tier": "Waiting for 2 hole cards"}

    c1, c2 = hole_cards[0], hole_cards[1]
    r1, r2 = int(c1.rank), int(c2.rank)
    high, low = (r1, r2) if r1 >= r2 else (r2, r1)

    # Legacy Java metric from Hand.java for direct continuity
    v1, v2 = r1 + 2, r2 + 2
    legacy_pts = v1 + v2 + (10 if r1 == r2 else 0) + (5 if c1.suit == c2.suit else 0)
    legacy_pct = round(legacy_pts / 38.0 * 100.0, 2)

    # Standard Bill Chen formula (max 20 for AA)
    base_map = {12: 10.0, 11: 8.0, 10: 7.0, 9: 6.0}
    score = base_map.get(high, (high + 2) / 2.0)

    if high == low:
        score = max(5.0, score * 2.0)
    else:
        if c1.suit == c2.suit:
            score += 2.0
        gap = high - low - 1
        if gap == 1:
            score -= 1.0
        elif gap == 2:
            score -= 2.0
        elif gap == 3:
            score -= 4.0
        elif gap >= 4:
            score -= 5.0
        if gap <= 1 and high < 10:  # Connected cards below Queen get +1 straight bonus
            score += 1.0

    chen = math.ceil(score)
    # Normalize Chen (-1..20) cleanly onto 0..100%
    strength_pct = round(max(0.0, min(100.0, (chen + 2.0) / 22.0 * 100.0)), 1)

    if chen >= 12:
        tier = "Premium"
    elif chen >= 9:
        tier = "Strong"
    elif chen >= 7:
        tier = "Playable"
    elif chen >= 5:
        tier = "Speculative"
    else:
        tier = "Marginal / Fold"

    return {
        "chen_score": float(chen),
        "strength_pct": strength_pct,
        "legacy_pct": legacy_pct,
        "tier": tier,
    }


def _street_name(num_hole: int, num_board: int) -> str:
    if num_hole < 2:
        return "Incomplete Pocket"
    if num_board == 0:
        return "Pre-Flop"
    if num_board < 3:
        return f"Dealing Flop ({num_board}/3)"
    if num_board == 3:
        return "Flop"
    if num_board == 4:
        return "Turn"
    return "River"


def _compute_hand_probabilities(
    known_ids: List[int],
    remaining_ids: List[int],
    mc_samples: int,
    rng: random.Random,
) -> tuple[List[int], int, str]:
    """Return (category_counts[9], total_trials, method_label) for final 7-card best hand."""
    counts = [0] * 9
    needed = 7 - len(known_ids)

    if needed <= 0:
        cat = int(score_category(eval_ids(known_ids[:7])))
        counts[cat] = 1
        return counts, 1, "exact"

    if needed == 1:
        k0, k1, k2, k3, k4, k5 = known_ids
        for r0 in remaining_ids:
            cat = eval7_ids(k0, k1, k2, k3, k4, k5, r0) >> 20
            counts[cat] += 1
        return counts, len(remaining_ids), "exact"

    if needed == 2:
        k0, k1, k2, k3, k4 = known_ids
        rem_len = len(remaining_ids)
        total = 0
        for i in range(rem_len - 1):
            r0 = remaining_ids[i]
            for j in range(i + 1, rem_len):
                cat = eval7_ids(k0, k1, k2, k3, k4, r0, remaining_ids[j]) >> 20
                counts[cat] += 1
                total += 1
        return counts, total, "exact"

    # Pre-flop or <5 known cards: fast Monte-Carlo sampling
    deck = list(remaining_ids)
    for _ in range(mc_samples):
        drawn = rng.sample(deck, needed)
        full = known_ids + drawn
        cat = eval7_ids(full[0], full[1], full[2], full[3], full[4], full[5], full[6]) >> 20
        counts[cat] += 1
    return counts, mc_samples, f"monte_carlo ({mc_samples:,} samples)"


def _compute_outs(known_ids: List[int], remaining_ids: List[int]) -> Dict:
    """Compute exact next-street improving cards ('outs') when 5 or 6 cards are visible (Flop / Turn)."""
    if len(known_ids) not in (5, 6):
        return {"total_outs": 0, "current_category": None, "by_target": [], "cards": []}

    current_score = eval_ids(known_ids)
    current_cat = int(score_category(current_score))

    improving_by_cat: Dict[int, List[dict]] = {}
    all_out_cards: List[dict] = []

    for cid in remaining_ids:
        next_score = eval_ids(known_ids + [cid])
        next_cat = int(score_category(next_score))
        # Count a card as a category-improving out if it upgrades our hand category
        # (e.g., High Card -> Pair+, or Flush Draw -> Flush, Two Pair -> Full House).
        if next_cat > current_cat:
            card_info = ALL_CARDS[cid].to_dict()
            card_info["target_category"] = HAND_CATEGORY_NAMES[next_cat]
            improving_by_cat.setdefault(next_cat, []).append(card_info)
            all_out_cards.append(card_info)

    by_target = []
    rem_total = len(remaining_ids)
    for cat in range(8, -1, -1):
        cards_for_cat = improving_by_cat.get(cat)
        if cards_for_cat:
            by_target.append(
                {
                    "category_id": cat,
                    "category": HAND_CATEGORY_NAMES[cat],
                    "count": len(cards_for_cat),
                    "next_card_prob": len(cards_for_cat) / rem_total,
                    "cards": [c["code"] for c in cards_for_cat],
                }
            )

    return {
        "total_outs": len(all_out_cards),
        "remaining_deck": rem_total,
        "next_street_hit_prob": len(all_out_cards) / rem_total if rem_total else 0.0,
        "by_target": by_target,
        "cards": all_out_cards,
    }


def _compute_equity_and_threats(
    hole_ids: List[int],
    board_ids: List[int],
    remaining_ids: List[int],
    num_opponents: int,
    equity_samples: int,
    rng: random.Random,
) -> Dict:
    """Calculate Win / Tie / Loss equity vs `num_opponents`, plus exact 1v1 threat stats on River."""
    if len(hole_ids) < 2:
        return {
            "num_opponents": num_opponents,
            "win_prob": 0.0,
            "tie_prob": 0.0,
            "loss_prob": 0.0,
            "equity": 0.0,
            "method": "none",
            "river_1v1_threats": None,
        }

    num_opponents = max(1, min(8, int(num_opponents)))
    board_needed = 5 - len(board_ids)
    h0, h1 = hole_ids[0], hole_ids[1]

    # Exact 1v1 threat analysis whenever all 5 community cards are known (completes HigherHandProbabilityFormulae!)
    river_threats = None
    if board_needed == 0:
        b0, b1, b2, b3, b4 = board_ids
        hero_score = eval7_ids(h0, h1, b0, b1, b2, b3, b4)
        wins = 0
        ties = 0
        losses = 0
        beating_cats = [0] * 9
        rem_len = len(remaining_ids)
        total_opp = 0
        for i in range(rem_len - 1):
            o0 = remaining_ids[i]
            for j in range(i + 1, rem_len):
                opp_score = eval7_ids(o0, remaining_ids[j], b0, b1, b2, b3, b4)
                total_opp += 1
                if hero_score > opp_score:
                    wins += 1
                elif hero_score == opp_score:
                    ties += 1
                else:
                    losses += 1
                    beating_cats[opp_score >> 20] += 1

        river_threats = {
            "total_opponent_hands": total_opp,
            "hands_you_beat": wins,
            "hands_that_tie": ties,
            "hands_that_beat_you": losses,
            "higher_hand_prob": losses / total_opp if total_opp else 0.0,
            "beating_breakdown": [
                {
                    "category": HAND_CATEGORY_NAMES[cat],
                    "combos": beating_cats[cat],
                    "prob": beating_cats[cat] / total_opp,
                }
                for cat in range(8, -1, -1)
                if beating_cats[cat] > 0
            ],
        }

        if num_opponents == 1:
            win_p = wins / total_opp
            tie_p = ties / total_opp
            loss_p = losses / total_opp
            return {
                "num_opponents": 1,
                "win_prob": win_p,
                "tie_prob": tie_p,
                "loss_prob": loss_p,
                "equity": win_p + 0.5 * tie_p,
                "method": f"exact ({total_opp} opponent combos)",
                "river_1v1_threats": river_threats,
            }

    # Exact 1v1 on Turn: 46 rivers * 990 opponent hands = 45,540 evals (~45ms)
    if num_opponents == 1 and board_needed == 1 and equity_samples >= 3000:
        b0, b1, b2, b3 = board_ids
        wins = 0
        ties = 0
        losses = 0
        total = 0
        rem_len = len(remaining_ids)
        for r_idx in range(rem_len):
            rev = remaining_ids[r_idx]
            hero_score = eval7_ids(h0, h1, b0, b1, b2, b3, rev)
            for i in range(rem_len - 1):
                if i == r_idx:
                    continue
                o0 = remaining_ids[i]
                for j in range(i + 1, rem_len):
                    if j == r_idx:
                        continue
                    opp_score = eval7_ids(o0, remaining_ids[j], b0, b1, b2, b3, rev)
                    total += 1
                    if hero_score > opp_score:
                        wins += 1
                    elif hero_score == opp_score:
                        ties += 1
                    else:
                        losses += 1
        win_p = wins / total
        tie_p = ties / total
        loss_p = losses / total
        return {
            "num_opponents": 1,
            "win_prob": win_p,
            "tie_prob": tie_p,
            "loss_prob": loss_p,
            "equity": win_p + 0.5 * tie_p,
            "method": f"exact ({total:,} scenarios)",
            "river_1v1_threats": None,
        }

    # Multi-way or Pre-flop/Flop Monte Carlo simulation
    cards_to_draw = board_needed + 2 * num_opponents
    wins = 0
    ties = 0
    losses = 0
    equity_sum = 0.0
    deck = list(remaining_ids)

    for _ in range(equity_samples):
        drawn = rng.sample(deck, cards_to_draw)
        sim_board = board_ids + drawn[:board_needed]
        b0, b1, b2, b3, b4 = sim_board
        hero_score = eval7_ids(h0, h1, b0, b1, b2, b3, b4)

        best_opp = -1
        tied_opps = 0
        offset = board_needed
        for _opp in range(num_opponents):
            opp_score = eval7_ids(drawn[offset], drawn[offset + 1], b0, b1, b2, b3, b4)
            offset += 2
            if opp_score > best_opp:
                best_opp = opp_score
                tied_opps = 1
            elif opp_score == best_opp:
                tied_opps += 1

        if hero_score > best_opp:
            wins += 1
            equity_sum += 1.0
        elif hero_score == best_opp:
            ties += 1
            equity_sum += 1.0 / (tied_opps + 1)
        else:
            losses += 1

    return {
        "num_opponents": num_opponents,
        "win_prob": wins / equity_samples,
        "tie_prob": ties / equity_samples,
        "loss_prob": losses / equity_samples,
        "equity": equity_sum / equity_samples,
        "method": f"monte_carlo ({equity_samples:,} rollouts)",
        "river_1v1_threats": river_threats,
    }


def analyze_hand(
    hole_cards: Sequence[Card | str | int],
    board_cards: Sequence[Card | str | int] = (),
    num_opponents: int = 1,
    mc_samples: int = 4000,
    equity_samples: int = 3000,
    seed: int | None = None,
) -> Dict:
    """Full Texas Hold'em state analysis for the dashboard and vision HUD."""
    hole = parse_cards(hole_cards)
    board = parse_cards(board_cards)
    if len(hole) > 2:
        raise ValueError("Texas Hold'em allows at most 2 hole cards.")
    if len(board) > 5:
        raise ValueError("Texas Hold'em allows at most 5 community cards.")

    combined = parse_cards([*hole, *board])
    known_ids = [c.id for c in combined]
    known_set = set(known_ids)
    remaining_ids = [cid for cid in range(52) if cid not in known_set]

    rng = random.Random(seed)
    chen_preflop = calculate_preflop_strength(hole)
    preflop_table_metrics = lookup_preflop_metrics(hole, num_opponents=num_opponents)
    preflop = {
        **chen_preflop,
        **preflop_table_metrics,
    }

    current_hand = None
    if len(known_ids) >= 5:
        score = eval_ids(known_ids)
        cat = score_category(score)
        current_hand = {
            "category_id": int(cat),
            "category": HAND_CATEGORY_NAMES[int(cat)],
            "description": format_hand_rank(score),
            "score": score,
        }
    elif len(hole) == 2:
        if hole[0].rank == hole[1].rank:
            desc = f"Pocket Pair ({hole[0].pretty} {hole[1].pretty})"
        else:
            suited_tag = "Suited" if hole[0].suit == hole[1].suit else "Offsuit"
            desc = f"{hole[0].pretty} {hole[1].pretty} ({suited_tag})"
        current_hand = {
            "category_id": int(HandCategory.ONE_PAIR if hole[0].rank == hole[1].rank else HandCategory.HIGH_CARD),
            "category": "Pocket Pair" if hole[0].rank == hole[1].rank else "High Cards",
            "description": desc,
            "score": 0,
        }

    probabilities = []
    prob_method = "waiting_for_cards"
    if len(known_ids) >= 2:
        counts, total_trials, prob_method = _compute_hand_probabilities(
            known_ids, remaining_ids, mc_samples=mc_samples, rng=rng
        )
        running_at_least = 0
        # Build from Straight Flush (8) down to High Card (0) just like the original Display.java
        for cat in range(8, -1, -1):
            running_at_least += counts[cat]
            exact_p = counts[cat] / total_trials
            at_least_p = running_at_least / total_trials
            probabilities.append(
                {
                    "category_id": cat,
                    "hand": HAND_CATEGORY_NAMES[cat],
                    "exact_prob": exact_p,
                    "at_least_prob": at_least_p,
                    "combos": counts[cat],
                    "total_trials": total_trials,
                }
            )
    else:
        for cat in range(8, -1, -1):
            probabilities.append(
                {
                    "category_id": cat,
                    "hand": HAND_CATEGORY_NAMES[cat],
                    "exact_prob": 0.0,
                    "at_least_prob": 0.0,
                    "combos": 0,
                    "total_trials": 0,
                }
            )

    outs = _compute_outs(known_ids, remaining_ids)
    hole_id_list = [c.id for c in hole]
    board_id_list = [c.id for c in board]
    equity = _compute_equity_and_threats(
        hole_ids=hole_id_list,
        board_ids=board_id_list,
        remaining_ids=remaining_ids,
        num_opponents=num_opponents,
        equity_samples=equity_samples,
        rng=rng,
    )
    alberta_ehs = compute_alberta_ehs(
        hole_ids=hole_id_list,
        board_ids=board_id_list,
        remaining_ids=remaining_ids,
        num_opponents=num_opponents,
        flop_samples=min(4000, max(1500, equity_samples)),
        rng=rng,
    )
    if alberta_ehs is not None:
        # Pair 1v1 Alberta EHS with active N-opponent effective showdown expectation
        alberta_ehs["ehs_active"] = (
            alberta_ehs["ehs"] if int(num_opponents) == 1 else equity["equity"]
        )

    return {
        "street": _street_name(len(hole), len(board)),
        "hole_cards": [c.to_dict() for c in hole],
        "board_cards": [c.to_dict() for c in board],
        "num_known_cards": len(known_ids),
        "is_complete": len(hole) == 2 and len(board) == 5,
        "preflop_strength": preflop,
        "alberta_ehs": alberta_ehs,
        "hand_strength": {
            "active_stage": "postflop_ehs" if alberta_ehs is not None else "preflop_equity",
            "preflop": preflop,
            "ehs": alberta_ehs,
        },
        "current_hand": current_hand,
        "probability_method": prob_method,
        "probabilities": probabilities,
        "outs": outs,
        "equity": equity,
    }
