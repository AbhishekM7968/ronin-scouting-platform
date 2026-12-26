"""Deterministic prompt-contract checks, not a claim of tested model prose quality."""

import unittest
from unittest.mock import patch
from combined_strategy_prompt import COMBINED_INSTRUCTIONS, PROMPT_VERSION
from combined_strategy_llm import prepare_combined_request
from test_phase5 import fixture_payload


class MatchBriefLanguageTests(unittest.TestCase):
    def setUp(self):
        self.prompt = " ".join(COMBINED_INSTRUCTIONS.split())

    def test_self_contained_who_action_trigger_and_existing_word_limits(self):
        for rule in (
            "WHO + ACTION + TRIGGER/GOAL",
            "self-contained paragraph",
            "90 words per phase",
            "at most 14 words",
            "Name the robot/team",
            "complete sentences",
            "35–70 words",
            "Readability takes priority",
            "read aloud",
            "Avoid abrupt bullet fragments",
        ):
            self.assertIn(rule, self.prompt)

    def test_vague_instructions_must_explain_actual_supported_action(self):
        for phrase in ("supports", "stays flexible", "maintain scoring flow"):
            self.assertIn(phrase, self.prompt)
        self.assertIn("Do not use those phrases as complete instructions", self.prompt)
        self.assertIn("supported purpose or condition", self.prompt)

    def test_specificity_does_not_license_new_tactics_or_missing_capability_claims(
        self,
    ):
        for rule in (
            "Do not force unsupported specificity",
            "no invented defensive trigger",
            "does not introduce new claims",
            "without dropping disagreement",
            "Do not invent the opponent's actual planned strategy",
            "turn missing climb data into inability",
        ):
            self.assertIn(rule, self.prompt)

    def test_language_rules_reach_new_request_without_network(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            prepared = prepare_combined_request(fixture_payload()[1], {}, "2026caoec")
        self.assertEqual(prepared["promptVersion"], PROMPT_VERSION)
        self.assertEqual(
            prepared["request"]["input"][0]["content"][0]["text"], COMBINED_INSTRUCTIONS
        )
        self.assertEqual(PROMPT_VERSION, "10.prompt.1")
