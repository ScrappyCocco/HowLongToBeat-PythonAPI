import json
import logging
from unittest import TestCase
import pytest

from howlongtobeatpy.CustomLogger import LogLevel, console_logger
from howlongtobeatpy.HowLongToBeatEntry import HowLongToBeatEntry
from howlongtobeatpy.JSONResultParser import JSONResultParser

from .conftest import getMaxSimilarityElement, getSimpleNumber

pytestmark = pytest.mark.unit


class TestUnitJSONResultParserAndModels(TestCase):

    def test_entry_default_values(self):
        entry = HowLongToBeatEntry()
        self.assertEqual(-1, entry.game_id)
        self.assertEqual(-1, entry.similarity)
        self.assertIsNone(entry.game_name)
        self.assertIsNone(entry.main_story)
        self.assertFalse(entry.complexity_lvl_combine)
        self.assertFalse(entry.complexity_lvl_sp)
        self.assertFalse(entry.complexity_lvl_co)
        self.assertFalse(entry.complexity_lvl_mp)

    def test_custom_logger_levels_and_handler(self):
        logger = console_logger("unit_test_temp_logger", LogLevel.WARNING)
        try:
            self.assertEqual("__unit_test_temp_logger__", logger.name)
            self.assertEqual(logging.WARNING, logger.level)
            self.assertTrue(any(isinstance(h, logging.StreamHandler) for h in logger.handlers))
        finally:
            logger.handlers.clear()

    def test_conftest_helpers(self):
        self.assertIsNone(getMaxSimilarityElement(None))
        self.assertIsNone(getMaxSimilarityElement([]))
        self.assertEqual(0, getSimpleNumber(None))
        self.assertEqual(12.5, getSimpleNumber(12.5))
        self.assertEqual(10, getSimpleNumber(10))
        self.assertEqual(8, getSimpleNumber("8"))

    def test_similar_none_inputs_case_sensitivity_and_number_penalties(self):
        # None handling (JSONResultParser.py L124)
        self.assertEqual(0, JSONResultParser.similar(None, "Celeste", [], True))
        self.assertEqual(0, JSONResultParser.similar("Celeste", None, [], True))
        self.assertEqual(0, JSONResultParser.similar(None, None, None, False))

        # Case-sensitive vs case-insensitive
        sim_cs = JSONResultParser.similar("CELESTE", "Celeste", [], True)
        sim_ci = JSONResultParser.similar("CELESTE", "Celeste", [], False)
        self.assertEqual(1.0, sim_ci)
        self.assertLess(sim_cs, sim_ci)

        # Missing number in candidate applies -0.1 penalty
        sim_no_penalty = JSONResultParser.similar("The Witcher 3", "The Witcher", [], False)
        sim_penalized = JSONResultParser.similar("The Witcher 3", "The Witcher", ["3"], False)
        self.assertAlmostEqual(sim_no_penalty - 0.1, sim_penalized, places=6)

        # Different digit in candidate ("2" vs "3") also applies -0.1 penalty
        sim_diff_num_base = JSONResultParser.similar("The Witcher 3", "The Witcher 2", [], False)
        sim_diff_num = JSONResultParser.similar("The Witcher 3", "The Witcher 2", ["3"], False)
        self.assertAlmostEqual(sim_diff_num_base - 0.1, sim_diff_num, places=6)

        # Matching digit attached to punctuation ("3:") is recognized without penalty
        sim_punct_base = JSONResultParser.similar("The Witcher 3", "The Witcher 3: Wild Hunt", [], False)
        sim_punct = JSONResultParser.similar("The Witcher 3", "The Witcher 3: Wild Hunt", ["3"], False)
        self.assertAlmostEqual(sim_punct_base, sim_punct, places=6)

    def test_parse_json_element_nullable_fields_and_auto_filter_combinations(self):
        # Minimal game entry with missing/None optional fields and only Co-Op enabled
        coop_only_payload = json.dumps({
            "data": [{
                "game_id": 500,
                "game_name": "CoOp Adventure",
                "game_alias": None,
                "game_type": "game",
                "game_image": None,
                "profile_platform": None,
                "comp_main": 3600,
                "comp_plus": None,
                "invested_co": 7200,
                "invested_mp": 1800,
                "comp_lvl_combine": 0,
                "comp_lvl_sp": 0,
                "comp_lvl_co": 1,
                "comp_lvl_mp": 0,
            }]
        })
        parser = JSONResultParser(
            "CoOp Adventure",
            "https://howlongtobeat.com/game",
            input_minimum_similarity=0.4,
            input_auto_filter_times=True,
        )
        parser.parse_json_result(coop_only_payload)

        self.assertEqual(1, len(parser.results))
        entry = parser.results[0]
        self.assertIsNone(entry.game_image_url)
        self.assertIsNone(entry.profile_platforms)
        # SP and MP nullified, Co-Op preserved
        self.assertIsNone(entry.main_story)
        self.assertIsNone(entry.main_extra)
        self.assertIsNone(entry.completionist)
        self.assertIsNone(entry.all_styles)
        self.assertEqual(2.0, entry.coop_time)
        self.assertIsNone(entry.mp_time)

        # Full game entry with SP, Co-Op, and MP all enabled -> auto_filter_times preserves all times
        all_modes_payload = json.dumps({
            "data": [{
                "game_id": 501,
                "game_name": "Complete Game 2",
                "game_alias": "CG 2",
                "game_image": "cg2.jpg",
                "profile_platform": "PC, PlayStation 5",
                "comp_main": 3600,
                "comp_plus": 5400,
                "comp_100": 7200,
                "comp_all": 4500,
                "invested_co": 3600,
                "invested_mp": 9000,
                "comp_lvl_combine": 1,
                "comp_lvl_sp": 1,
                "comp_lvl_co": 1,
                "comp_lvl_mp": 1,
            }]
        })
        parser_all = JSONResultParser(
            "Complete Game 2",
            "https://howlongtobeat.com/game",
            input_minimum_similarity=0.4,
            input_auto_filter_times=True,
        )
        parser_all.parse_json_result(all_modes_payload)
        self.assertEqual(["2"], parser_all.game_name_numbers)
        full_entry = parser_all.results[0]
        self.assertEqual("https://howlongtobeat.com/games/cg2.jpg", full_entry.game_image_url)
        self.assertEqual(["PC", "PlayStation 5"], full_entry.profile_platforms)
        self.assertEqual(1.0, full_entry.main_story)
        self.assertEqual(1.5, full_entry.main_extra)
        self.assertEqual(2.0, full_entry.completionist)
        self.assertEqual(1.25, full_entry.all_styles)
        self.assertEqual(1.0, full_entry.coop_time)
        self.assertEqual(2.5, full_entry.mp_time)

    def test_parse_json_result_filtering_by_id_and_similarity(self):
        payload = json.dumps({
            "data": [
                {"game_id": 10, "game_name": "Completely Different Title"},
                {"game_id": 20, "game_name": "Celeste"},
            ]
        })

        # Filter by game_id keeps only matching ID even if name is completely different
        parser_by_id = JSONResultParser("Celeste", "https://howlongtobeat.com/game", 0.9, input_game_id=10)
        self.assertEqual(0, parser_by_id.minimum_similarity)
        self.assertFalse(parser_by_id.similarity_case_sensitive)
        parser_by_id.parse_json_result(payload)
        self.assertEqual(1, len(parser_by_id.results))
        self.assertEqual(10, parser_by_id.results[0].game_id)

        # minimum_similarity = 0.0 includes all entries
        parser_zero = JSONResultParser("Celeste", "https://howlongtobeat.com/game", 0.0)
        parser_zero.parse_json_result(payload)
        self.assertEqual(2, len(parser_zero.results))

        # High minimum_similarity filters out low-similarity entry
        parser_strict = JSONResultParser("Celeste", "https://howlongtobeat.com/game", 0.8)
        parser_strict.parse_json_result(payload)
        self.assertEqual(1, len(parser_strict.results))
        self.assertEqual(20, parser_strict.results[0].game_id)
