"""University of Alberta Effective Hand Strength (EHS) Engine.

Implements Billings, Papp, Schaeffer & Szafron's (University of Alberta Computer Poker
Research Group) decomposition across Flop, Turn, and River:
    HS   = (Ahead + 0.5 * Tied) / (Ahead + Tied + Behind)
    PPot = P(win at River | currently behind or tied)
    NPot = P(lose at River | currently ahead or tied)
    EHS  = HS * (1 - NPot) + (1 - HS) * PPot

- Current Hand Strength (HS) is ALWAYS 100% exact across all remaining 2-card opponent holdings
  (1,081 on Flop, 1,035 on Turn, 990 on River).
- Turn PPot/NPot is 100% exact across all 45,540 (opponent, river) transitions.
- Flop PPot/NPot uses fast state-indexed Monte-Carlo transitions (~8ms for 4,000 rollouts).
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional

from .evaluator import eval7_ids, eval_ids


def _classify_ehs_archetype(hs: float, ppot: float, npot: float, is_river: bool) -> str:
    if is_river:
        if hs >= 0.85:
            return "Monster Showdown"
        if hs >= 0.65:
            return "Strong Value"
        if hs >= 0.45:
            return "Medium Showdown"
        return "Bluff Catcher / Air"

    if hs >= 0.80 and npot < 0.14:
        return "Locked Monster"
    if hs >= 0.68 and npot >= 0.14:
        return "Vulnerable Made Hand"
    if hs < 0.55 and ppot >= 0.26:
        return "Strong Draw / Semi-Bluff"
    if hs >= 0.55:
        return "Ahead / Value"
    if ppot >= 0.15:
        return "Speculative Draw"
    return "Marginal / Fold"


def compute_alberta_ehs(
    hole_ids: List[int],
    board_ids: List[int],
    remaining_ids: List[int],
    num_opponents: int = 1,
    flop_samples: int = 4000,
    rng: Optional[random.Random] = None,
) -> Optional[Dict]:
    """Compute exact HS and exact/MC PPot, NPot, and EHS on Flop, Turn, or River."""
    if len(hole_ids) < 2 or len(board_ids) < 3 or len(board_ids) > 5:
        return None

    num_opponents = max(1, min(8, int(num_opponents)))
    rng = rng or random.Random()
    h0, h1 = hole_ids[0], hole_ids[1]

    # Step 1: 100% Exact Immediate Hand Strength (HS) against all unseen 2-card holdings
    hero_now = eval_ids([h0, h1, *board_ids])
    rem_len = len(remaining_ids)

    counts_now = [0, 0, 0]  # [AHEAD, TIED, BEHIND]
    pair_states: List[tuple[int, int, int]] = []  # (i_idx, j_idx, state_now)
    state_by_cards: Dict[tuple[int, int], int] = {}

    for i in range(rem_len - 1):
        o0 = remaining_ids[i]
        for j in range(i + 1, rem_len):
            o1 = remaining_ids[j]
            opp_now = eval_ids([o0, o1, *board_ids])
            if hero_now > opp_now:
                st = 0
            elif hero_now == opp_now:
                st = 1
            else:
                st = 2
            counts_now[st] += 1
            pair_states.append((i, j, st))
            if len(board_ids) == 3:
                key = (o0, o1) if o0 < o1 else (o1, o0)
                state_by_cards[key] = st

    total_opp = counts_now[0] + counts_now[1] + counts_now[2]
    hs_1 = (counts_now[0] + 0.5 * counts_now[1]) / total_opp if total_opp else 0.0
    hs_multi = hs_1**num_opponents

    # Step 2a: River (no cards left to come -> PPot = 0, NPot = 0)
    if len(board_ids) == 5:
        return {
            "hs": hs_1,
            "hs_multi": hs_multi,
            "ppot": 0.0,
            "npot": 0.0,
            "ehs": hs_1,
            "ehs_optimistic": hs_1,
            "ahead_combos": counts_now[0],
            "tied_combos": counts_now[1],
            "behind_combos": counts_now[2],
            "total_combos": total_opp,
            "archetype": _classify_ehs_archetype(hs_1, 0.0, 0.0, is_river=True),
            "method": f"exact ({total_opp} opponent combos)",
        }

    hp = [[0, 0, 0], [0, 0, 0], [0, 0, 0]]
    hp_total = [0, 0, 0]

    # Step 2b: Turn -> 100% Exact enumeration across all 1,035 * 44 = 45,540 (opponent, river) transitions
    if len(board_ids) == 4:
        b0, b1, b2, b3 = board_ids
        hero_rivers = [eval7_ids(h0, h1, b0, b1, b2, b3, r) for r in remaining_ids]

        for i, j, st_now in pair_states:
            o0 = remaining_ids[i]
            o1 = remaining_ids[j]
            hp_row = hp[st_now]
            hp_total[st_now] += rem_len - 2
            for k in range(rem_len):
                if k == i or k == j:
                    continue
                h_end = hero_rivers[k]
                o_end = eval7_ids(o0, o1, b0, b1, b2, b3, remaining_ids[k])
                if h_end > o_end:
                    hp_row[0] += 1
                elif h_end == o_end:
                    hp_row[1] += 1
                else:
                    hp_row[2] += 1
        method = "exact (45,540 transitions)"
    else:
        # Step 2c: Flop -> Exact HS_1 + fast Monte-Carlo PPot/NPot transitions
        b0, b1, b2 = board_ids
        deck = list(remaining_ids)
        for _ in range(flop_samples):
            o0, o1, turn, river = rng.sample(deck, 4)
            key = (o0, o1) if o0 < o1 else (o1, o0)
            st_now = state_by_cards[key]
            hp_total[st_now] += 1
            h_end = eval7_ids(h0, h1, b0, b1, b2, turn, river)
            o_end = eval7_ids(o0, o1, b0, b1, b2, turn, river)
            if h_end > o_end:
                hp[st_now][0] += 1
            elif h_end == o_end:
                hp[st_now][1] += 1
            else:
                hp[st_now][2] += 1
        method = f"exact HS + MC potential ({flop_samples:,} rollouts)"

    denom_p = hp_total[2] + 0.5 * hp_total[1]
    ppot = (hp[2][0] + 0.5 * hp[2][1] + 0.5 * hp[1][0]) / denom_p if denom_p > 0 else 0.0

    denom_n = hp_total[0] + 0.5 * hp_total[1]
    npot = (hp[0][2] + 0.5 * hp[0][1] + 0.5 * hp[1][2]) / denom_n if denom_n > 0 else 0.0

    ehs_1 = hs_1 * (1.0 - npot) + (1.0 - hs_1) * ppot
    ehs_opt = hs_1 + (1.0 - hs_1) * ppot

    return {
        "hs": hs_1,
        "hs_multi": hs_multi,
        "ppot": ppot,
        "npot": npot,
        "ehs": ehs_1,
        "ehs_optimistic": ehs_opt,
        "ahead_combos": counts_now[0],
        "tied_combos": counts_now[1],
        "behind_combos": counts_now[2],
        "total_combos": total_opp,
        "archetype": _classify_ehs_archetype(hs_1, ppot, npot, is_river=False),
        "method": method,
    }
