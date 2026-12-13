"""Executable contract for the agentproto mailbox Internet-Draft, wire revision -01."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

DRAFT = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "draft-kintzele-agentproto-lora-idempotent-mailbox-01.md"
)

FORBIDDEN = (
    "leaves the physical device untouched",
    "device left alone",
    "device left untouched",
    "safe to retry",
)

CITATIONS = (
    "draft-schrock-kintzele-grid-curtailment-00",
    "draft-lee-orprg-permit-receipts-00",
    "draft-madaras-preauth-receipts-00",
)

TOKENS = (
    "IN_PROGRESS",
    "OUTCOME_UNKNOWN",
    "EFFECT_UNCONFIRMED",
    "OWNER_LIVENESS_UNDETERMINED",
    "RECONCILED_CONFIRMED",
    "execution_cardinality",
    "execution_indeterminate",
    "effect_unconfirmed",
    "retry_safe",
    "unestablished",
    "MR1",
)


class TestAgentprotoDraftContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = DRAFT.read_text(encoding="utf-8")
        cls.folded = cls.text.casefold()

    def test_header_names_agentproto_working_group(self):
        header = self.text.split("## Abstract", 1)[0]
        self.assertIn("agentproto", header)
        self.assertIn("Working Group", header)

    def test_bof_string_absent(self):
        self.assertNotIn("BoF", self.text)

    def test_filename_and_document_name_end_01(self):
        self.assertTrue(DRAFT.stem.endswith("-01"))
        self.assertIn("draft-kintzele-agentproto-lora-idempotent-mailbox-01", self.text)

    def test_forbidden_device_phrases_absent(self):
        for phrase in FORBIDDEN:
            self.assertNotIn(phrase.casefold(), self.folded)

    def test_required_citations_present(self):
        for name in CITATIONS:
            self.assertIn(name, self.text)

    def test_required_normative_tokens_present(self):
        for token in TOKENS:
            self.assertIn(token, self.text)

    def test_terminal_byte_budget_is_189_and_173(self):
        self.assertIn("189", self.text)
        self.assertIn("173", self.text)
        self.assertIn("45 + 64 + 64", self.text)
        self.assertIn("16 + 173", self.text)
        self.assertNotRegex(self.folded, r"terminal receipt[^\n]{0,80}\b(?:200|125|109)\b")

    def test_acknowledgments_name_schrock_without_honorific(self):
        self.assertIn("I. Schrock", self.text)
        ack = self.text.split("## Acknowledgments", 1)[1]
        self.assertIn("I. Schrock", ack)
        self.assertNotIn("Dr.", ack)
        self.assertNotIn("Dr.", self.text)

    def test_document_does_not_claim_to_be_a_first_post_publication_or_standard(self):
        self.assertNotIn("first post", self.folded)
        self.assertNotIn("this publication", self.folded)
        self.assertIsNone(re.search(r"this document is an? (standard|publication)", self.folded))
        self.assertNotIn("specification of record", self.folded)

    def test_effect_unconfirmed_maps_to_status_5(self):
        matched = any("effect_unconfirmed" in line and re.search(r"\b5\b", line) for line in self.text.splitlines())
        self.assertTrue(matched)

    def test_offline_verification_requires_retry_safe_consistency_with_status_code(self):
        self.assertIn("require a Boolean value consistent with that derivation", self.text)
        self.assertIn("A. Akhtanin", self.text)

    def test_status_3_does_not_claim_nothing_was_attempted_and_grace_table_marks_reserved_refused(self):
        self.assertNotIn("nothing was attempted after the claim", self.folded)
        grace_sec = self.text.split("## 4. Conformance to GRACE Section 7", 1)[1].split("## 5.", 1)[0]
        self.assertIn("REFUSED", grace_sec)
        self.assertIn("reserved", grace_sec.casefold())
        self.assertIn("retain the specific refusal reason", grace_sec)


if __name__ == "__main__":
    unittest.main()
