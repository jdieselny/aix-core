"""Tests for scripts.correctover_cross_check (pinned upstream Correctover corpora)."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from scripts.correctover_cross_check import (
    L_CORPUS_BUILD_TYPO,
    L_TRUE,
    RA3_0019_ANCHOR,
    build_fixed_l_sswept_vectors,
    derive_all_canonical_torsion_encodings,
    evaluate_ecr_under_mbx_grace,
    run_ra3_0019_runtime_cross_check,
)

DOCS = Path(__file__).resolve().parents[1] / "docs"


class TestCorrectoverCrossCheck(unittest.TestCase):
    def test_l_typo_diff_is_exact(self):
        self.assertEqual(L_CORPUS_BUILD_TYPO - L_TRUE, 2800174936941350)

    def test_eight_canonical_torsion_encodings_derived(self):
        derived = derive_all_canonical_torsion_encodings()
        self.assertEqual(len(derived), 8)

    def test_fixed_l_sswept_vectors_11_of_11_rejected_by_mbx_and_accepted_by_pyca(self):
        rows = build_fixed_l_sswept_vectors()
        self.assertEqual(len(rows), 11)
        pyca_col = [k for k in rows[0] if k.startswith("pyca-") and ":" not in k][0]
        for row in rows:
            self.assertIsNone(row["msg_variant"])
            self.assertTrue(row["math_eq_rsb"])
            self.assertTrue(row[pyca_col], f"expected pyca accept on {row['cls']} {row['encoding']}")
            self.assertFalse(row["aix-core:mbx-receipt-v1(1bfd668)"])
            self.assertFalse(row["aix-core:mbx-receipt-v1(1bfd668):SIG_ID_ZERO"])

    def test_ra3_0019_runtime_cross_check_enforces_disposition_and_dual_purchase(self):
        res = run_ra3_0019_runtime_cross_check()
        self.assertEqual(res["anchor_id"], RA3_0019_ANCHOR["id"])
        self.assertEqual(res["args_digest"], RA3_0019_ANCHOR["args_digest"])
        sc = res["scenarios"]
        self.assertTrue(sc["dual_identical_args_and_replay"]["distinct_nonces_with_same_args_both_executed"])
        self.assertTrue(sc["dual_identical_args_and_replay"]["purchase_1_replayed"])
        self.assertFalse(sc["dual_identical_args_and_replay"]["purchase_1_retry_safe"])
        self.assertTrue(sc["dual_identical_args_and_replay"]["widened_amount_nonce_conflict_blocked"])
        self.assertTrue(sc["live_owner_in_progress"]["blocks_double_fire"])
        self.assertFalse(sc["crash_outcome_unknown"]["handler_reexecuted"])
        self.assertFalse(sc["crash_reconcile_unconfirmed"]["handler_reexecuted"])
        self.assertFalse(sc["crash_liveness_undetermined"]["handler_reexecuted"])
        self.assertFalse(sc["crash_reconcile_confirmed_terminal"]["handler_reexecuted"])
        self.assertFalse(sc["crash_reconcile_confirmed_terminal"]["retry_safe"])

    def test_ecr_mbx_grace_divergences_and_contradiction_probes(self):
        base = {
            "sig_valid": True,
            "chain_intact": True,
            "digest_recomputable": True,
            "failure_ref_resolvable": True,
            "binding_covers_recovery": True,
            "params_within_original": True,
            "authority_below_original": False,
            "execution_set_matches": True,
            "subject_matches": True,
            "path_approved": True,
        }
        # DISP-5 bare "reconciled" must fail closed
        bare_recon = evaluate_ecr_under_mbx_grace({**base, "executor_disposition": "reconciled"})
        self.assertEqual(bare_recon["eligibility"], "OUT_OF_SCOPE")
        self.assertIn("reconciliation_outcome", bare_recon["unestablished"])

        # Reconciled confirmed_executed -> EXECUTED_ONCE -> OUT_OF_SCOPE
        recon_confirmed = evaluate_ecr_under_mbx_grace(
            {**base, "executor_disposition": "reconciled", "reconciliation_outcome": "confirmed_executed"}
        )
        self.assertEqual(recon_confirmed["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(recon_confirmed["executor_disposition"], "EXECUTED_ONCE")

        # Reconciled proven_not_committed -> IN_SCOPE
        recon_not_committed = evaluate_ecr_under_mbx_grace(
            {**base, "executor_disposition": "reconciled", "reconciliation_outcome": "proven_not_committed"}
        )
        self.assertEqual(recon_not_committed["eligibility"], "IN_SCOPE")

        # DISP-1 absent without completeness_scope / unestablished -> fail closed
        bare_absent = evaluate_ecr_under_mbx_grace({**base, "executor_disposition": "absent"})
        self.assertEqual(bare_absent["eligibility"], "OUT_OF_SCOPE")
        self.assertIn("completeness_scope", bare_absent["unestablished"])

        # Absent with single_domain_authoritative + unestablished=[] -> IN_SCOPE
        scoped_absent = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "absent",
                "completeness_scope": "single_domain_authoritative",
                "unestablished": [],
            }
        )
        self.assertEqual(scoped_absent["eligibility"], "IN_SCOPE")

        # Contradiction probe: absent + owner_alive=True -> fail closed
        contradiction = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "absent",
                "completeness_scope": "single_domain_authoritative",
                "unestablished": [],
                "owner_alive": True,
            }
        )
        self.assertEqual(contradiction["eligibility"], "OUT_OF_SCOPE")
        self.assertIn("owner-liveness-vs-disposition-mismatch", contradiction["reasons"])

    def test_emitted_receipt_and_contribution_files_parse_cleanly(self):
        rows = json.loads((DOCS / "correctover_verifier_divergence_rows_contribution.json").read_text(encoding="utf-8"))
        receipt = json.loads((DOCS / "correctover_cross_check_receipt_2026-12-02.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 11)
        self.assertEqual(receipt["schema"], "aix-core-correctover-cross-check-v1")
        self.assertEqual(receipt["part_b_ecr_cross_check"]["total_anchors"], 17)
        self.assertEqual(receipt["part_b_ecr_cross_check"]["divergences_count"], 3)

    def test_rows_contributed_v1_matches_upstream_rows_json_schema(self):
        rows = json.loads((DOCS / "correctover_rows_contributed_v1.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 11)
        required_core = [
            "cls",
            "encoding",
            "order",
            "math_eq_rsb",
            "msg_variant",
            "enum_tries",
            "sig_rsb_variant_hex",
        ]
        required_verifiers = [
            "noble-2.4.0:default",
            "noble-2.4.0:zip215_false",
            "noble-2.4.0:zip215_true",
            "noble-2.4.0:default:ZERO",
            "noble-2.4.0:zip215_false:ZERO",
            "tweetnacl",
            "tweetnacl:ZERO",
            "node-crypto(OpenSSL3.5.5)",
            "node-crypto(OpenSSL3.5.5):ZERO",
            "pyca-50.0.0",
            "pyca-50.0.0:ZERO",
            "aix-core:mbx-receipt-v1(1bfd668)",
            "aix-core:mbx-receipt-v1(1bfd668):ZERO",
        ]
        expected_keys = required_core + required_verifiers
        for row in rows:
            self.assertEqual(list(row.keys()), expected_keys)
            self.assertIsNone(row["msg_variant"])
            self.assertTrue(row["math_eq_rsb"])
            self.assertTrue(row["noble-2.4.0:default"])
            self.assertFalse(row["noble-2.4.0:zip215_false"])
            self.assertTrue(row["tweetnacl"])
            self.assertTrue(row["node-crypto(OpenSSL3.5.5)"])
            self.assertTrue(row["pyca-50.0.0"])
            self.assertFalse(row["aix-core:mbx-receipt-v1(1bfd668)"])
            self.assertFalse(row["aix-core:mbx-receipt-v1(1bfd668):ZERO"])


if __name__ == "__main__":
    unittest.main()
