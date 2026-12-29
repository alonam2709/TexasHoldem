import tempfile
import unittest
from pathlib import Path

from poker import (
    PREFLOP_169,
    HandCategory,
    HandHistoryStore,
    analyze_hand,
    calculate_preflop_strength,
    evaluate_cards,
    format_hand_rank,
    lookup_preflop_metrics,
    parse_card,
    parse_cards,
)
from poker.evaluator import score_category


class TestPokerEngine(unittest.TestCase):
    def test_card_parsing_formats(self):
        self.assertEqual(parse_card("10h").code, "10h")
        self.assertEqual(parse_card("Th").code, "10h")
        self.assertEqual(parse_card("A♠").code, "As")
        self.assertEqual(parse_card("aceofspades.gif").code, "As")
        self.assertEqual(parse_card("10ofdiamonds").code, "10d")
        with self.assertRaises(ValueError):
            parse_cards(["Ah", "Ah"])

    def test_hand_category_ordering_and_edge_cases(self):
        royal = evaluate_cards(["As", "Ks", "Qs", "Js", "10s", "2c", "3d"])
        sf = evaluate_cards(["9h", "8h", "7h", "6h", "5h", "Ac", "Kd"])
        quads = evaluate_cards(["Ac", "Ad", "Ah", "As", "Kc", "2d", "3h"])
        # Two three-of-a-kinds in 7 cards -> Full House using higher trips!
        fh_double_trips = evaluate_cards(["Kc", "Kd", "Kh", "Qc", "Qd", "Qh", "2s"])
        fh_lower = evaluate_cards(["Qc", "Qd", "Qh", "Kc", "Kd", "2s", "3c"])
        flush = evaluate_cards(["Ah", "Jh", "9h", "6h", "3h", "Kc", "Kd"])
        straight_broadway = evaluate_cards(["As", "Kd", "Qh", "Jc", "10s", "2c", "4d"])
        straight_wheel = evaluate_cards(["As", "2d", "3h", "4c", "5s", "Kc", "Qd"])
        trips = evaluate_cards(["8c", "8d", "8h", "As", "Kc", "2d", "4s"])
        # Three pairs in 7 cards -> Two Pair using top 2 pairs + best remaining kicker
        two_pair_from_three = evaluate_cards(["Ac", "Ad", "Kc", "Kd", "Qc", "Qd", "2s"])
        two_pair_weak_kicker = evaluate_cards(["Ac", "Ad", "Kc", "Kd", "Jc", "5d", "2s"])
        one_pair = evaluate_cards(["10c", "10d", "As", "Kh", "9c", "4d", "2s"])
        high_card = evaluate_cards(["As", "Kd", "Jh", "9c", "7s", "4c", "2d"])

        self.assertEqual(format_hand_rank(royal), "Royal Flush")
        self.assertEqual(score_category(sf), HandCategory.STRAIGHT_FLUSH)
        self.assertEqual(score_category(quads), HandCategory.FOUR_OF_A_KIND)
        self.assertEqual(score_category(fh_double_trips), HandCategory.FULL_HOUSE)
        self.assertEqual(score_category(flush), HandCategory.FLUSH)
        self.assertEqual(score_category(straight_wheel), HandCategory.STRAIGHT)
        self.assertEqual(score_category(trips), HandCategory.THREE_OF_A_KIND)
        self.assertEqual(score_category(two_pair_from_three), HandCategory.TWO_PAIR)
        self.assertEqual(score_category(one_pair), HandCategory.ONE_PAIR)
        self.assertEqual(score_category(high_card), HandCategory.HIGH_CARD)

        ordered = [
            royal,
            sf,
            quads,
            fh_double_trips,
            fh_lower,
            flush,
            straight_broadway,
            straight_wheel,
            trips,
            two_pair_from_three,
            two_pair_weak_kicker,
            one_pair,
            high_card,
        ]
        for higher, lower in zip(ordered, ordered[1:]):
            self.assertGreater(higher, lower)

    def test_exact_turn_flush_draw_and_probability_sum(self):
        # 4 hearts on Turn (Ah Kh on 9h 4h 2c 7d) with no straight-flush possibility -> 9 flush outs out of 46 rivers
        res = analyze_hand(["Ah", "Kh"], ["9h", "4h", "2c", "7d"], num_opponents=1, equity_samples=500)
        self.assertEqual(res["street"], "Turn")
        self.assertEqual(res["probability_method"], "exact")

        total_exact = sum(p["exact_prob"] for p in res["probabilities"])
        self.assertAlmostEqual(total_exact, 1.0, places=9)

        flush_entry = next(p for p in res["probabilities"] if p["hand"] == "Flush")
        self.assertAlmostEqual(flush_entry["exact_prob"], 9 / 46, places=9)

        # High Card at_least_prob must always be 1.0
        high_entry = next(p for p in res["probabilities"] if p["hand"] == "High Card")
        self.assertAlmostEqual(high_entry["at_least_prob"], 1.0, places=9)

    def test_river_exact_1v1_threat_enumeration(self):
        res = analyze_hand(["As", "Ks"], ["Qs", "Js", "10s", "2c", "3d"], num_opponents=1)
        self.assertTrue(res["is_complete"])
        threats = res["equity"]["river_1v1_threats"]
        self.assertIsNotNone(threats)
        self.assertEqual(threats["total_opponent_hands"], 990)
        self.assertEqual(threats["hands_that_beat_you"], 0)
        self.assertEqual(res["equity"]["loss_prob"], 0.0)

    def test_preflop_strength_and_history_store(self):
        aa = calculate_preflop_strength(parse_cards(["As", "Ah"]))
        trash = calculate_preflop_strength(parse_cards(["7c", "2d"]))
        self.assertGreater(aa["strength_pct"], trash["strength_pct"])
        self.assertEqual(aa["tier"], "Premium")

        with tempfile.TemporaryDirectory() as tmp:
            store = HandHistoryStore(Path(tmp) / "history.db")
            analysis = analyze_hand(["As", "Ah"], ["Ks", "7d", "2c"], num_opponents=2, mc_samples=400, equity_samples=400)
            saved = store.add_entry(analysis, source="vision", notes="Top pair blocker")
            self.assertEqual(saved["hole_cards"], ["As", "Ah"])
            self.assertEqual(len(store.list_entries()), 1)
            txt = store.export_text()
            self.assertIn("As Ah", txt)
            self.assertTrue(store.delete_entry(saved["id"]))
            self.assertEqual(len(store.list_entries()), 0)

    def test_option1_preflop_169_and_option3_sklansky_chubukov(self):
        # 169 canonical classes must partition all C(52, 2) = 1,326 two-card deals
        self.assertEqual(len(PREFLOP_169), 169)
        self.assertEqual(sum(v["combos"] for v in PREFLOP_169.values()), 1326)

        aa_1 = lookup_preflop_metrics(parse_cards(["As", "Ah"]), num_opponents=1)
        self.assertEqual(aa_1["canonical"], "AA")
        self.assertEqual(aa_1["rank_169"], 1)
        self.assertAlmostEqual(aa_1["top_pct"], round(6 / 1326 * 100, 2))
        self.assertTrue(aa_1["sklansky_chubukov"]["is_infinite"])

        # Multi-way crossover: 87s trails 22 and K9o heads-up (N=1), but overtakes both vs 6 opponents!
        h_87s_1 = lookup_preflop_metrics(parse_cards(["8s", "7s"]), num_opponents=1)
        h_22_1 = lookup_preflop_metrics(parse_cards(["2c", "2d"]), num_opponents=1)
        h_k9o_1 = lookup_preflop_metrics(parse_cards(["Ks", "9h"]), num_opponents=1)
        self.assertLess(h_87s_1["active_equity"], h_22_1["active_equity"])
        self.assertLess(h_87s_1["active_equity"], h_k9o_1["active_equity"])

        h_87s_6 = lookup_preflop_metrics(parse_cards(["8s", "7s"]), num_opponents=6)
        h_22_6 = lookup_preflop_metrics(parse_cards(["2c", "2d"]), num_opponents=6)
        h_k9o_6 = lookup_preflop_metrics(parse_cards(["Ks", "9h"]), num_opponents=6)
        self.assertGreater(h_87s_6["active_equity"], h_22_6["active_equity"])
        self.assertGreater(h_87s_6["active_equity"], h_k9o_6["active_equity"])

        # Famous Sklansky-Chubukov blocker crossovers: AKs > QQ and AKo > JJ
        aks_sc = lookup_preflop_metrics(parse_cards(["As", "Ks"]))["sklansky_chubukov"]
        qq_sc = lookup_preflop_metrics(parse_cards(["Qc", "Qd"]))["sklansky_chubukov"]
        ako_sc = lookup_preflop_metrics(parse_cards(["As", "Kh"]))["sklansky_chubukov"]
        jj_sc = lookup_preflop_metrics(parse_cards(["Jc", "Jd"]))["sklansky_chubukov"]
        self.assertGreater(aks_sc["max_bb"], qq_sc["max_bb"])
        self.assertGreater(ako_sc["max_bb"], jj_sc["max_bb"])

    def test_option2_alberta_ehs_exact_turn_identity_and_draws(self):
        # Flush draw + gutshot with 8-high on Turn: low current HS, high positive draw potential (PPot)
        turn_res = analyze_hand(["8h", "7h"], ["Ah", "Kh", "5c", "2d"], num_opponents=1, equity_samples=3500)
        ehs = turn_res["alberta_ehs"]
        self.assertIsNotNone(ehs)
        self.assertLess(ehs["hs"], 0.25)
        self.assertGreater(ehs["ppot"], 0.18)

        # Exact algebraic identity on Turn: EHS = HS*(1 - NPot) + (1 - HS)*PPot == exact 1v1 showdown equity!
        reconstructed = ehs["hs"] * (1.0 - ehs["npot"]) + (1.0 - ehs["hs"]) * ehs["ppot"]
        self.assertAlmostEqual(ehs["ehs"], reconstructed, places=12)
        self.assertAlmostEqual(ehs["ehs"], turn_res["equity"]["equity"], places=12)

        # On River, PPot and NPot must be strictly 0.0 and EHS == HS
        river_res = analyze_hand(["As", "Ad"], ["Kh", "9c", "4d", "2s", "7c"], num_opponents=1)
        r_ehs = river_res["alberta_ehs"]
        self.assertEqual(r_ehs["ppot"], 0.0)
        self.assertEqual(r_ehs["npot"], 0.0)
        self.assertAlmostEqual(r_ehs["ehs"], r_ehs["hs"], places=12)


if __name__ == "__main__":
    unittest.main()
