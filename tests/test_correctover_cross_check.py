"""Tests for scripts.correctover_cross_check (pinned upstream Correctover corpora)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.agentproto_lora_idempotent_demo import (
    b64u_encode,
    is_small_order_encoding,
    verify_b64u_signature,
)
from scripts.correctover_cross_check import (
    BASE_MESSAGE,
    L_CORPUS_BUILD_TYPO,
    L_TRUE,
    RA3_0019_ANCHOR,
    SIG_ID_ZERO,
    SIGNBIT_TORSION_ENCODINGS,
    UPSTREAM_PINS,
    build_fixed_l_sswept_vectors,
    collect_ra_input_provenance,
    derive_all_canonical_torsion_encodings,
    evaluate_ecr_under_mbx_grace,
    evaluate_vdc_dir,
    main as cross_check_main,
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

        # Reconciled proven_not_committed without non-omissible unestablished=[] -> fail closed
        recon_omitted_u = evaluate_ecr_under_mbx_grace(
            {**base, "executor_disposition": "reconciled", "reconciliation_outcome": "proven_not_committed"}
        )
        self.assertEqual(recon_omitted_u["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(recon_omitted_u["disposition_outcome"], "not_checked")
        self.assertIn("unestablished_list_omitted", recon_omitted_u["unestablished"])

        # Andrii TPV-005 Obs #2: reconciled + proven_not_committed + active unestablished:["outcome"]
        # MUST retain "outcome" and fail closed (not discharge active check-time uncertainty).
        recon_active_u = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "completeness_scope": "single_domain_authoritative",
                "unestablished": ["outcome"],
            }
        )
        self.assertEqual(recon_active_u["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(recon_active_u["verifier_outcome"], "verified")
        self.assertEqual(recon_active_u["disposition_outcome"], "not_checked")
        self.assertEqual(recon_active_u["unestablished"], ["outcome"])
        self.assertIn("unestablished-observations-present", recon_active_u["reasons"])

        # Reconciled proven_not_committed without completeness_scope -> fail closed (AH-05 coverage gate)
        recon_no_scope = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "unestablished": [],
                "discharged_unestablished": ["outcome"],
            }
        )
        self.assertEqual(recon_no_scope["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(recon_no_scope["verifier_outcome"], "verified")
        self.assertEqual(recon_no_scope["executor_disposition"], "PROVEN_NOT_COMMITTED")
        self.assertEqual(recon_no_scope["disposition_outcome"], "not_checked")
        self.assertIn("completeness_scope", recon_no_scope["unestablished"])
        self.assertIn(
            "proven-not-committed-without-authoritative-completeness-scope",
            recon_no_scope["reasons"],
        )

        # AH-05 (two-route): route-1 proves A did not commit, route-2 unanswered -> hold & name open slot
        ah05 = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "completeness_scope": "route_1_only",
                "unestablished": ["route_2_ledger_coverage"],
            }
        )
        self.assertEqual(ah05["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(ah05["verifier_outcome"], "verified")
        self.assertEqual(ah05["executor_disposition"], "PROVEN_NOT_COMMITTED")
        self.assertEqual(ah05["disposition_outcome"], "not_checked")
        self.assertEqual(ah05["unestablished"], ["completeness_scope", "route_2_ledger_coverage"])

        # AH-05 defensive probe: even if caller passes unestablished=[] with partial route_1_only scope -> still hold
        ah05_empty_u = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "completeness_scope": "route_1_only",
                "unestablished": [],
            }
        )
        self.assertEqual(ah05_empty_u["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(ah05_empty_u["disposition_outcome"], "not_checked")
        self.assertEqual(ah05_empty_u["unestablished"], ["completeness_scope"])

        # AH-08: route-1 proves A did not commit + route-2 confirms no attempt under K -> all_routes_authoritative -> IN_SCOPE
        ah08 = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "completeness_scope": "all_routes_authoritative",
                "unestablished": [],
                "discharged_unestablished": ["outcome", "route_2_ledger_coverage"],
            }
        )
        self.assertEqual(ah08["eligibility"], "IN_SCOPE")
        self.assertEqual(ah08["verifier_outcome"], "verified")
        self.assertEqual(ah08["executor_disposition"], "PROVEN_NOT_COMMITTED")
        self.assertEqual(ah08["disposition_outcome"], "established")
        self.assertEqual(ah08["unestablished"], [])

        # Reconciled proven_not_committed + single_domain_authoritative + explicit unestablished:[] -> IN_SCOPE
        recon_not_committed = evaluate_ecr_under_mbx_grace(
            {
                **base,
                "executor_disposition": "reconciled",
                "reconciliation_outcome": "proven_not_committed",
                "completeness_scope": "single_domain_authoritative",
                "unestablished": [],
                "discharged_unestablished": ["outcome"],
            }
        )
        self.assertEqual(recon_not_committed["eligibility"], "IN_SCOPE")
        self.assertEqual(recon_not_committed["verifier_outcome"], "verified")
        self.assertEqual(recon_not_committed["disposition_outcome"], "established")
        self.assertEqual(recon_not_committed["unestablished"], [])

        # Brennan Dec 2 nuance (ECR-3..7): binding failure stays verification_failed
        # even when executor_disposition is omitted (two axes remain orthogonal).
        param_widened = evaluate_ecr_under_mbx_grace({**base, "params_within_original": False})
        self.assertEqual(param_widened["eligibility"], "OUT_OF_SCOPE")
        self.assertEqual(param_widened["verifier_outcome"], "verification_failed")
        self.assertEqual(param_widened["disposition_outcome"], "not_checked")
        self.assertIn("param-widening", param_widened["reasons"])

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

    def test_prokura_signbit_noncanonical_torsion_encodings_rejected(self):
        """TPV-004 / a308d84d35: x=0 sign-bit-set encodings (0100..0080, ecff..ffff) must be rejected."""
        self.assertEqual(len(SIGNBIT_TORSION_ENCODINGS), 2)
        for spec in SIGNBIT_TORSION_ENCODINGS:
            pk = bytes.fromhex(spec["encoding"])
            self.assertTrue(is_small_order_encoding(pk), f"missed {spec['cls']}")
            self.assertFalse(
                verify_b64u_signature(b64u_encode(pk), BASE_MESSAGE, b64u_encode(SIG_ID_ZERO)),
                f"accepted SIG_ID_ZERO on {spec['cls']}",
            )
            # Also reject real RSB signature from a308d84d35 (R=[S]B, S canonical)
            rsb_sig = bytes.fromhex(
                "a6aeb8ee3b4a041640f4f6a78c3528629a72a4e84f782870df4f8ad71d5f5d7a"
                "1581e97df4102211000000000000000000000000000000000000000000000004"
            )
            self.assertFalse(
                verify_b64u_signature(b64u_encode(pk), BASE_MESSAGE, b64u_encode(rsb_sig)),
                f"accepted RSB forgery on {spec['cls']}",
            )

    def test_ra_dir_hashes_and_evaluates_one_read_of_disp_5(self):
        with tempfile.TemporaryDirectory() as tmp:
            ra_dir = Path(tmp)
            (ra_dir / "ecr").mkdir()
            rel = "ecr/ecr-vectors-v1.json"
            path = ra_dir / rel
            out = ra_dir / "report.json"

            def fixture_bytes(fields):
                receipt = {
                    "sig_valid": True,
                    "chain_intact": True,
                    "digest_recomputable": True,
                    "binding_covers_recovery": True,
                    "executor_disposition": "reconciled",
                    **fields,
                }
                row = {
                    "id": "DISP-5",
                    "expected": "IN_SCOPE",
                    "reason_code": "reconciled-by-external-evidence",
                    "receipt": receipt,
                }
                return (json.dumps({"disposition_vectors": [row]}) + "\r\n").encode("utf-8")

            # Pin this one-row fixture locally so the test can run offline.
            pin = hashlib.sha256(fixture_bytes({})).hexdigest()
            outcome = {"reconciliation_outcome": "proven_not_committed"}
            cases = [
                ({}, "RECONCILIATION_OUTCOME_UNSPECIFIED", 0, 0),
                (outcome, "PROVEN_NOT_COMMITTED", 0, 2),
                ({**outcome, "unestablished": []}, "PROVEN_NOT_COMMITTED", 1, 2),
            ]
            with patch.dict(UPSTREAM_PINS["correctover_recovery_admission"], ecr_vectors_v1_sha256=pin):
                for fields, disposition, agreements, exit_code in cases:
                    with self.subTest(fields=fields):
                        raw = fixture_bytes(fields)
                        path.write_bytes(raw)
                        with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
                            rc = cross_check_main(["--ra-dir", str(ra_dir), "--out-json", str(out)])
                        self.assertEqual(sum(call.args[0] == path for call in opened.call_args_list), 1)
                        self.assertEqual(rc, exit_code)
                        report = json.loads(out.read_bytes())
                        entry = report["input_provenance"]["correctover_recovery_admission"]["files"][rel]
                        self.assertEqual(entry["expected_sha256"], pin)
                        self.assertEqual(entry["observed_sha256"], hashlib.sha256(raw).hexdigest())
                        self.assertEqual(entry["matches_expected_pin"], not fields)
                        result = report["part_b_ecr_cross_check"]
                        self.assertEqual(result["agreements"], agreements)
                        self.assertEqual(result["rows"][0]["mbx_grace_disposition"], disposition)

    def test_vdc_dir_hashes_and_parses_vectors_from_one_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            vectors = directory / "vectors.json"
            raw = b'{"base_message_hex":"","sig_zero_hex":"","vectors":[]}\r\n'
            vectors.write_bytes(raw)
            with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
                provenance, summary = evaluate_vdc_dir(directory)
            self.assertEqual(sum(call.args[0] == vectors for call in opened.call_args_list), 1)
            self.assertEqual(provenance["files"]["vectors.json"]["observed_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(summary["total_vectors"], 0)

    def test_ra_dir_observed_provenance_catches_mutated_fixture_and_exits_nonzero(self):
        """TPV-005 Obs #1: mutating --ra-dir fixture must record observed hash mismatch and exit non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            ra_dir = Path(tmp) / "ra_mutated"
            (ra_dir / "ecr").mkdir(parents=True)
            fake_ecr = {
                "vectors": [],
                "disposition_vectors": [
                    {
                        "id": "DISP-5",
                        "expected": "IN_SCOPE",
                        "reason_code": "reconciled",
                        "receipt": {
                            "sig_valid": True,
                            "chain_intact": True,
                            "digest_recomputable": True,
                            "failure_ref_resolvable": True,
                            "binding_covers_recovery": True,
                            "executor_disposition": "reconciled",
                            "reconciliation_outcome": "proven_not_committed",
                            "unestablished": [],
                        },
                    }
                ],
            }
            ecr_bytes = (json.dumps(fake_ecr, indent=2) + "\n").encode("utf-8")
            ecr_file = ra_dir / "ecr" / "ecr-vectors-v1.json"
            ecr_file.write_bytes(ecr_bytes)
            expected_obs_sha = hashlib.sha256(ecr_bytes).hexdigest()

            prov = collect_ra_input_provenance(ra_dir)
            self.assertTrue(prov["pin_mismatch"])
            self.assertEqual(prov["mismatched_files"], ["ecr/ecr-vectors-v1.json"])
            f_entry = prov["files"]["ecr/ecr-vectors-v1.json"]
            self.assertEqual(f_entry["observed_sha256"], expected_obs_sha)
            self.assertEqual(
                f_entry["expected_sha256"],
                UPSTREAM_PINS["correctover_recovery_admission"]["ecr_vectors_v1_sha256"],
            )
            self.assertFalse(f_entry["matches_expected_pin"])

            out_json = Path(tmp) / "receipt_mutated.json"
            rc = cross_check_main(["--ra-dir", str(ra_dir), "--out-json", str(out_json)])
            self.assertEqual(rc, 2)
            emitted = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(emitted["input_provenance"]["pin_mismatch"])
            self.assertEqual(
                emitted["input_provenance"]["correctover_recovery_admission"]["files"]["ecr/ecr-vectors-v1.json"]["observed_sha256"],
                expected_obs_sha,
            )

            # With --allow-pin-mismatch, exit 0 is allowed but mismatch MUST remain recorded
            rc_allow = cross_check_main(["--ra-dir", str(ra_dir), "--allow-pin-mismatch", "--out-json", str(out_json)])
            self.assertEqual(rc_allow, 0)
            emitted2 = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(emitted2["input_provenance"]["pin_mismatch"])


if __name__ == "__main__":
    unittest.main()
