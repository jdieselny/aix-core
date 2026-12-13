"""Unit tests for scripts.agentproto_lora_idempotent_demo (wire revision -01)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from scripts.agentproto_lora_idempotent_demo import (
    CLAIM_AND_DIE_EXIT_CODE,
    GARDEN_RESULT_TEXT,
    MTU_MAX_BYTES,
    POLICY_RECONCILED_AFTER_RESTART,
    RECEIPT_SCHEMA_VERSION,
    REVOCATION_REASON_DEVICE_LOST_OR_STOLEN,
    STATUS_EFFECT_UNCONFIRMED,
    STATUS_EXECUTED_ONCE,
    STATUS_IN_PROGRESS,
    STATUS_OUTCOME_UNKNOWN,
    STATUS_OWNER_LIVENESS_UNDETERMINED,
    STATUS_RECONCILED_CONFIRMED,
    STATUS_REFUSED,
    UNESTABLISHED_DEVICE_STATE,
    UNESTABLISHED_EXECUTION_CARDINALITY,
    UNESTABLISHED_OUTCOME,
    UNESTABLISHED_OWNER_LIVENESS,
    UNESTABLISHED_RECONCILIATION,
    ExecutionAuthorizationError,
    IdempotentLoRaMailboxBridge,
    InterMeshAddress,
    LedgerCorruptionError,
    NonceConflictError,
    OfflineVerificationError,
    PrincipalKey,
    RetrievalAuthorizationError,
    b64u_encode,
    build_claim_sidecar,
    canonical_json,
    loads_strict_json,
    nonce_digest,
    pack_compact_wire_receipt,
    pack_revocation_wire_frame,
    parse_linux_proc_stat_start_ticks,
    request_core_digest,
    run_demo,
    sign_request_envelope,
    spawn_claim_and_die,
    spawn_effect_and_die,
    verify_b64u_signature,
    verify_compact_wire_receipt_offline,
    verify_receipt_offline,
    verify_revocation_wire_frame_offline,
)

FORBIDDEN_DEVICE_PHRASES = (
    "device left alone",
    "device left untouched",
    "leaves the physical device untouched",
    "no effect",
    "not actuated",
    "safe to retry",
    "device is off",
)


class _Live:
    def __init__(self, ledger: Path, handler_result: str):
        self.ledger = ledger
        self.field_key = PrincipalKey.generate("agent:fieldguide-01.weedsport.ny")
        self.wt_key = PrincipalKey.generate("vessel:watchtower.weedsport.ny")
        self.pinned = b64u_encode(self.wt_key.raw_public_bytes())
        self.src = InterMeshAddress.parse("fieldguide.weedsport.ny")
        self.dst = InterMeshAddress.parse("watchtower.weedsport.ny")
        self.calls = {"n": 0}
        self.release = threading.Event()
        self.entered = threading.Event()
        self.worker_error: list[BaseException] = []
        self.nonce = "nonce-live-claim-01"

        def handler(_action: str, _params: dict) -> str:
            self.calls["n"] += 1
            self.entered.set()
            if not self.release.wait(10):
                raise TimeoutError("live handler was not released")
            return handler_result

        self.bridge = IdempotentLoRaMailboxBridge(
            ledger_dir=ledger,
            watchtower_key=self.wt_key,
            enrolled_callers={self.field_key.agent_id: b64u_encode(self.field_key.raw_public_bytes())},
            handler=handler,
        )
        self.req = sign_request_envelope(
            self.field_key,
            action="garden.flood_pump.actuate",
            params={"duration_s": 300},
            nonce=self.nonce,
            iat=1795453200,
        )

        def worker() -> None:
            try:
                self.bridge.process_request(self.req, src_addr=self.src, dst_addr=self.dst, seq_id=1)
            except BaseException as exc:
                self.worker_error.append(exc)
                self.entered.set()

        self.thread = threading.Thread(target=worker)

    @property
    def record_path(self) -> Path:
        return self.ledger / f"{nonce_digest(self.nonce)}.json"

    def start(self) -> None:
        self.thread.start()
        if not self.entered.wait(10):
            self.release.set()
            self.thread.join(5)
            raise TimeoutError("live handler did not start")
        if self.worker_error:
            self.release.set()
            self.thread.join(5)
            raise self.worker_error[0]

    def finish(self) -> None:
        self.release.set()
        self.thread.join(10)


class TestAgentprotoLoRaIdempotent(unittest.TestCase):
    def _parties(self):
        field_key = PrincipalKey.generate("agent:fieldguide-01.weedsport.ny")
        wt_key = PrincipalKey.generate("vessel:watchtower.weedsport.ny")
        src = InterMeshAddress.parse("fieldguide.weedsport.ny")
        dst = InterMeshAddress.parse("watchtower.weedsport.ny")
        enrolled = {field_key.agent_id: b64u_encode(field_key.raw_public_bytes())}
        return field_key, wt_key, src, dst, enrolled, b64u_encode(wt_key.raw_public_bytes())

    def _child_claim(self, ledger: Path, field_key, wt_key, src, dst, nonce: str):
        req = sign_request_envelope(
            field_key,
            action="garden.flood_pump.actuate",
            params={"duration_s": 300},
            nonce=nonce,
            iat=1795453200,
        )
        sidecar = ledger / "sidecar.json"
        sidecar.write_text(
            json.dumps(
                build_claim_sidecar(
                    field_key=field_key,
                    watchtower_key=wt_key,
                    envelope=req,
                    src_addr=src.full,
                    dst_addr=dst.full,
                )
            ),
            encoding="utf-8",
        )
        child = spawn_claim_and_die(ledger, sidecar, nonce)
        self.assertEqual(child.returncode, CLAIM_AND_DIE_EXIT_CODE, child.stderr)
        self.assertFalse((ledger / "handler_invoked").exists())
        stored = json.loads((ledger / f"{nonce_digest(nonce)}.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["state"], "IN_FLIGHT")
        return req, child, stored

    def test_lost_receipt_retransmit_and_crash_recovery_invariants(self):
        report = run_demo()
        self.assertEqual(report["receipt_format"], RECEIPT_SCHEMA_VERSION)
        self.assertEqual(report["wire_magic"], "MB1")
        self.assertTrue(report["tx1_executed_once"])
        self.assertEqual(report["tx1_side_effect_count"], 1)
        self.assertTrue(report["tx2_retransmit_replayed_from_ledger"])
        self.assertEqual(report["tx2_side_effect_count"], 1)
        self.assertTrue(report["inner_signed_payloads_byte_identical"])
        self.assertTrue(report["outer_frames_differ_only_in_seq_id"])
        self.assertEqual(report["intermesh_frame_total_bytes"], 189)
        self.assertEqual(report["inner_signed_payload_bytes"], 173)
        self.assertLessEqual(report["intermesh_frame_total_bytes"], MTU_MAX_BYTES)
        self.assertTrue(report["offline_wire_verification"]["verified_offline"])
        self.assertEqual(report["offline_wire_verification"]["execution_seq"], 1)
        self.assertTrue(report["offline_json_verification"]["verified_offline"])
        self.assertTrue(report["tx3_mutated_nonce_conflict_blocked"])
        self.assertEqual(report["tx3_side_effect_count_after_conflict"], 1)

        rt = report["restart_test"]
        self.assertNotEqual(rt["child_exit_code"], 0)
        self.assertEqual(rt["liveness_verdict"], "dead")
        self.assertEqual(rt["status_code"], STATUS_OUTCOME_UNKNOWN)
        self.assertIn(UNESTABLISHED_OUTCOME, rt["unestablished"])
        self.assertFalse(rt["handler_reexecuted_after_crash"])
        self.assertTrue(rt["verified_offline"])
        self.assertNotIn("device left alone", json.dumps(rt).casefold())
        pf = report["probe_failure_test"]
        self.assertEqual(pf["status_code"], STATUS_OWNER_LIVENESS_UNDETERMINED)
        self.assertIn(UNESTABLISHED_OWNER_LIVENESS, pf["unestablished"])
        self.assertFalse(pf["exception_escaped"])

    def test_crash_after_claim_with_read_only_device_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned_pub = self._parties()
            ledger = Path(tmp)
            req, _child, _stored = self._child_claim(
                ledger, field_key, wt_key, src, dst, "nonce-crash-reconcile-01"
            )
            calls = {"n": 0}

            def handler(_action: str, _params: dict) -> str:
                calls["n"] += 1
                return "handler-ran"

            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=handler,
                reconcile_fn=lambda _a, _p: "Reconciled WTI A7=OFF (completed 300s run)",
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=11)
            self.assertEqual(calls["n"], 0)
            self.assertEqual(bridge.side_effect_count, 0)
            self.assertEqual(recovered.liveness_verdict, "dead")
            self.assertEqual(recovered.ledger_state, "RECONCILED_CONFIRMED")
            self.assertEqual(recovered.receipt["policy_outcome"], POLICY_RECONCILED_AFTER_RESTART)
            self.assertEqual(recovered.receipt["unestablished"], [UNESTABLISHED_EXECUTION_CARDINALITY])
            self.assertFalse(recovered.receipt["retry_safe"])
            verified = verify_compact_wire_receipt_offline(
                recovered.compact_wire_frame.payload,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce="nonce-crash-reconcile-01",
                expected_req_digest=req["request_digest"],
            )
            self.assertEqual(verified["status_code"], STATUS_RECONCILED_CONFIRMED)
            self.assertFalse(verified["retry_safe"])
            self.assertTrue(verified["verified_offline"])
            verified_json = verify_receipt_offline(
                recovered.receipt,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce="nonce-crash-reconcile-01",
                expected_req_digest=req["request_digest"],
            )
            self.assertEqual(verified_json["status_code"], STATUS_RECONCILED_CONFIRMED)
            self.assertEqual(verified_json["unestablished"], [UNESTABLISHED_EXECUTION_CARDINALITY])

    def test_offline_verifier_rejects_tampered_result_or_wrong_nonce(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned_pub = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "flood_table"},
                nonce="nonce-tamper-check-01",
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)

            bad_receipt = dict(res.receipt)
            bad_receipt["execution_seq"] = 2
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_receipt,
                    pinned_watchtower_pub_b64u=pinned_pub,
                    expected_nonce="nonce-tamper-check-01",
                    expected_req_digest=req["request_digest"],
                )

            with self.assertRaises(OfflineVerificationError):
                verify_compact_wire_receipt_offline(
                    res.compact_wire_frame.payload,
                    pinned_watchtower_pub_b64u=pinned_pub,
                    expected_nonce="wrong-nonce",
                    expected_req_digest=req["request_digest"],
                )

    def test_linux_stat_comm_parentheses_do_not_shift_start_ticks(self):
        tail = "R " + " ".join("1" for _ in range(18)) + " 555"
        text = "7 (weir)d) name) " + tail + "\n"
        self.assertEqual(parse_linux_proc_stat_start_ticks(text), 555)

    def test_live_claim_returns_in_progress_and_never_claims_device_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = _Live(Path(tmp), GARDEN_RESULT_TEXT)
            live.start()
            try:
                retry = live.bridge.process_request(live.req, src_addr=live.src, dst_addr=live.dst, seq_id=2)
                stored = json.loads(live.record_path.read_text(encoding="utf-8"))
                self.assertEqual(retry.receipt["status_code"], STATUS_IN_PROGRESS)
                self.assertFalse(retry.replayed_from_ledger)
                self.assertEqual(live.calls["n"], 1)
                self.assertEqual(retry.receipt["result_summary"], "")
                wire = verify_compact_wire_receipt_offline(
                    retry.compact_wire_frame.payload,
                    pinned_watchtower_pub_b64u=live.pinned,
                    expected_nonce=live.nonce,
                    expected_req_digest=live.req["request_digest"],
                )
                self.assertEqual(wire["result_text"], "")
                self.assertEqual(stored["state"], "IN_FLIGHT")
                self.assertNotIn("receipt", stored)
                self.assertIn(UNESTABLISHED_OUTCOME, retry.receipt["unestablished"])
                self.assertIn(UNESTABLISHED_DEVICE_STATE, retry.receipt["unestablished"])
            finally:
                live.finish()
            self.assertEqual(live.calls["n"], 1)

    def test_subprocess_restart_reports_indeterminate_without_device_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            ledger = Path(tmp)
            req, child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, "nonce-restart-unknown")
            calls = {"n": 0}
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: calls.__setitem__("n", calls["n"] + 1) or "ran",
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(child.returncode, CLAIM_AND_DIE_EXIT_CODE)
            self.assertEqual(recovered.liveness_verdict, "dead")
            self.assertEqual(recovered.receipt["status_code"], STATUS_OUTCOME_UNKNOWN)
            self.assertIn(UNESTABLISHED_OUTCOME, recovered.receipt["unestablished"])
            self.assertEqual(calls["n"], 0)
            verified = verify_compact_wire_receipt_offline(
                recovered.compact_wire_frame.payload,
                pinned_watchtower_pub_b64u=pinned,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertTrue(verified["verified_offline"])
            self.assertNotIn("device left alone", json.dumps(recovered.receipt).casefold())

    def test_subprocess_restart_with_probe_confirming_promotes_to_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            ledger = Path(tmp)
            req, _child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, "nonce-restart-confirmed")
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "handler-ran",
                reconcile_fn=lambda _a, _p: "probe returned a confirmation record",
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(recovered.liveness_verdict, "dead")
            self.assertEqual(recovered.ledger_state, "RECONCILED_CONFIRMED")
            self.assertEqual(recovered.receipt["status_code"], STATUS_RECONCILED_CONFIRMED)
            self.assertEqual(recovered.receipt["policy_outcome"], POLICY_RECONCILED_AFTER_RESTART)
            self.assertEqual(recovered.receipt["unestablished"], [UNESTABLISHED_EXECUTION_CARDINALITY])
            self.assertFalse(recovered.receipt["retry_safe"])
            self.assertEqual(bridge.side_effect_count, 0)

    def test_restart_with_failing_probe_reports_effect_unconfirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            ledger = Path(tmp)
            req, _child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, "nonce-restart-probe-fail")

            def reconcile(_action: str, _params: dict) -> str:
                raise RuntimeError("reconciliation probe timed out")

            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "handler-ran",
                reconcile_fn=reconcile,
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(recovered.receipt["status_code"], STATUS_EFFECT_UNCONFIRMED)
            self.assertIn(UNESTABLISHED_RECONCILIATION, recovered.receipt["unestablished"])
            self.assertIn(UNESTABLISHED_DEVICE_STATE, recovered.receipt["unestablished"])
            self.assertEqual(bridge.side_effect_count, 0)

    def test_restart_with_none_probe_reports_effect_unconfirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            ledger = Path(tmp)
            req, _child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, "nonce-restart-probe-none")
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "handler-ran",
                reconcile_fn=lambda _a, _p: None,
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(recovered.receipt["status_code"], STATUS_EFFECT_UNCONFIRMED)
            self.assertIn(UNESTABLISHED_RECONCILIATION, recovered.receipt["unestablished"])
            self.assertIn(UNESTABLISHED_DEVICE_STATE, recovered.receipt["unestablished"])

    def test_liveness_undetermined_when_probe_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            ledger = Path(tmp)
            req, _child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, "nonce-liveness-unknown")
            calls = {"n": 0}
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: calls.__setitem__("n", calls["n"] + 1) or "ran",
                owner_liveness_fn=lambda _owner: "undetermined",
            )
            recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(recovered.receipt["status_code"], STATUS_OWNER_LIVENESS_UNDETERMINED)
            self.assertEqual(recovered.liveness_verdict, "undetermined")
            self.assertIn(UNESTABLISHED_OWNER_LIVENESS, recovered.receipt["unestablished"])
            self.assertEqual(calls["n"], 0)

    def test_reused_pid_is_not_mistaken_for_live_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = _Live(Path(tmp), GARDEN_RESULT_TEXT)
            live.start()
            try:
                stored = json.loads(live.record_path.read_text(encoding="utf-8"))
                self.assertIn("start_ticks", stored["owner"])
                self.assertIsInstance(stored["owner"]["start_ticks"], int)
                self.assertNotIsInstance(stored["owner"]["start_ticks"], bool)
                stored["owner"]["start_ticks"] = stored["owner"]["start_ticks"] + 1
                live.record_path.write_text(json.dumps(stored), encoding="utf-8")
                retry = live.bridge.process_request(live.req, src_addr=live.src, dst_addr=live.dst, seq_id=2)
                self.assertEqual(retry.liveness_verdict, "dead")
                self.assertNotEqual(retry.receipt["status_code"], STATUS_IN_PROGRESS)
                self.assertEqual(retry.receipt["status_code"], STATUS_OUTCOME_UNKNOWN)
                self.assertEqual(live.calls["n"], 1)
            finally:
                live.finish()

    def test_no_outcome_asserts_physical_device_state(self):
        report = run_demo()
        blobs = [
            json.dumps(report["live_claim_test"]),
            json.dumps(report["restart_test"]),
            json.dumps(report["probe_failure_test"]),
            report["restart_test"]["policy_outcome"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            base = Path(tmp)

            def capture(nonce: str, **kwargs):
                ledger = base / nonce
                ledger.mkdir()
                req, _child, _stored = self._child_claim(ledger, field_key, wt_key, src, dst, nonce)
                bridge = IdempotentLoRaMailboxBridge(
                    ledger_dir=ledger,
                    watchtower_key=wt_key,
                    enrolled_callers=enrolled,
                    handler=lambda _a, _p: "handler-ran",
                    **kwargs,
                )
                recovered = bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
                blobs.append(json.dumps(recovered.receipt))
                blobs.append(recovered.receipt["result_summary"])
                blobs.append(recovered.receipt["policy_outcome"])

            capture("nonce-phrase-3")
            capture("nonce-phrase-5", reconcile_fn=lambda _a, _p: (_ for _ in ()).throw(RuntimeError("down")))
            capture("nonce-phrase-6", owner_liveness_fn=lambda _owner: "undetermined")

            live = _Live(base / "phrase-live", GARDEN_RESULT_TEXT)
            live.start()
            try:
                retry = live.bridge.process_request(live.req, src_addr=live.src, dst_addr=live.dst, seq_id=2)
                blobs.append(json.dumps(retry.receipt))
                blobs.append(retry.receipt["result_summary"])
            finally:
                live.finish()

        folded = "\n".join(blobs).casefold()
        for phrase in FORBIDDEN_DEVICE_PHRASES:
            self.assertNotIn(phrase, folded)

    def test_in_progress_is_non_terminal_and_wire_smaller(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = _Live(Path(tmp), GARDEN_RESULT_TEXT)
            live.start()
            try:
                retry = live.bridge.process_request(live.req, src_addr=live.src, dst_addr=live.dst, seq_id=2)
                self.assertEqual(len(retry.compact_wire_frame.payload), 109)
                self.assertEqual(len(retry.compact_wire_frame.to_bytes()), 125)
                self.assertEqual(retry.compact_wire_frame.payload[44], 0)
            finally:
                live.finish()
            self.assertFalse(live.thread.is_alive())
            done = live.bridge.process_request(live.req, src_addr=live.src, dst_addr=live.dst, seq_id=3)
            self.assertEqual(done.receipt["status_code"], STATUS_EXECUTED_ONCE)
            self.assertEqual(len(done.compact_wire_frame.payload), 173)
            self.assertEqual(len(done.compact_wire_frame.to_bytes()), 189)

    def test_receipt_missing_unestablished_field_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "flood_table"},
                nonce="nonce-missing-unestablished",
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)
            broken = dict(res.receipt)
            del broken["unestablished"]
            reparsed = json.loads(json.dumps(broken))
            for candidate in (broken, reparsed):
                with self.assertRaises(OfflineVerificationError) as ctx:
                    verify_receipt_offline(
                        candidate,
                        pinned_watchtower_pub_b64u=pinned,
                        expected_nonce=req["nonce"],
                        expected_req_digest=req["request_digest"],
                    )
                message = str(ctx.exception).casefold()
                self.assertIn("contract", message)
                self.assertIn("unestablished", message)

    def _resign_receipt(self, wt_key: PrincipalKey, base_receipt: dict, **overrides) -> dict:
        unsigned = {k: v for k, v in base_receipt.items() if k != "signature"}
        for key, value in overrides.items():
            if value is Ellipsis:
                unsigned.pop(key, None)
            else:
                unsigned[key] = value
        assert wt_key.private_key is not None
        sig = wt_key.private_key.sign(canonical_json(unsigned).encode("utf-8"))
        return {
            **unsigned,
            "signature": {
                **dict(base_receipt["signature"]),
                "sig_b64u": b64u_encode(sig),
            },
        }

    def test_offline_verifier_rejects_signed_retry_safe_disagreement(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "flood_table"},
                nonce="nonce-retry-safe-semantic-check",
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)

            # Authenticated EXECUTED_ONCE receipt with contradictory retry_safe=True
            contradictory_exec = self._resign_receipt(wt_key, res.receipt, retry_safe=True)
            with self.assertRaises(OfflineVerificationError) as ctx:
                verify_receipt_offline(
                    contradictory_exec,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )
            self.assertIn("retry_safe", str(ctx.exception))

            # Authenticated STATUS_REFUSED receipt with contradictory retry_safe=False
            contradictory_refused = self._resign_receipt(
                wt_key, res.receipt, status_code=STATUS_REFUSED, retry_safe=False
            )
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    contradictory_refused,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # Non-Boolean retry_safe values (0, "false", None) must also fail
            for bad_val in (0, 1, "false", None):
                bad_type = self._resign_receipt(wt_key, res.receipt, retry_safe=bad_val)
                with self.assertRaises(OfflineVerificationError):
                    verify_receipt_offline(
                        bad_type,
                        pinned_watchtower_pub_b64u=pinned,
                        expected_nonce=req["nonce"],
                        expected_req_digest=req["request_digest"],
                    )

    def test_offline_verifier_derives_retry_safe_when_field_omitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "flood_table"},
                nonce="nonce-retry-safe-omitted",
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)

            omitted_exec = self._resign_receipt(wt_key, res.receipt, retry_safe=...)
            verified_exec = verify_receipt_offline(
                omitted_exec,
                pinned_watchtower_pub_b64u=pinned,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertFalse(verified_exec["retry_safe"])

            omitted_refused = self._resign_receipt(
                wt_key, res.receipt, status_code=STATUS_REFUSED, retry_safe=...
            )
            verified_refused = verify_receipt_offline(
                omitted_refused,
                pinned_watchtower_pub_b64u=pinned,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertTrue(verified_refused["retry_safe"])

    def test_offline_verifier_rejects_unrecognized_or_boolean_status_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "flood_table"},
                nonce="nonce-bad-status-code",
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)

            for bad_status in (0, 8, 99, None, True, "1"):
                bad_json = self._resign_receipt(
                    wt_key, res.receipt, status_code=bad_status, retry_safe=...
                )
                with self.assertRaises(OfflineVerificationError):
                    verify_receipt_offline(
                        bad_json,
                        pinned_watchtower_pub_b64u=pinned,
                        expected_nonce=req["nonce"],
                        expected_req_digest=req["request_digest"],
                    )

            # Compact MB1 wire verifier must also derive retry_safe and reject unknown status_code
            wire_ok = verify_compact_wire_receipt_offline(
                res.compact_wire_frame.payload,
                pinned_watchtower_pub_b64u=pinned,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertFalse(wire_ok["retry_safe"])

            bad_wire = pack_compact_wire_receipt(
                nonce_dig_hex=nonce_digest(req["nonce"]),
                req_dig_hex=req["request_digest"],
                execution_seq=1,
                issued_at_epoch=1795453200,
                status_code=99,
                result_text="unknown",
                watchtower_key=wt_key,
            )
            with self.assertRaises(OfflineVerificationError):
                verify_compact_wire_receipt_offline(
                    bad_wire,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

    def test_subprocess_crash_after_effect_before_receipt_keeps_effect_count_one_and_outcome_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned_pub = self._parties()
            ledger = Path(tmp)
            effect_log = ledger / "effects.log"
            nonce = "nonce-crash-after-effect-01"
            req = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 300},
                nonce=nonce,
                iat=1795453200,
            )
            sidecar = ledger / "sidecar.json"
            sidecar.write_text(
                json.dumps(
                    build_claim_sidecar(
                        field_key=field_key,
                        watchtower_key=wt_key,
                        envelope=req,
                        src_addr=src.full,
                        dst_addr=dst.full,
                    )
                ),
                encoding="utf-8",
            )
            child = spawn_effect_and_die(ledger, sidecar, nonce, effect_log)
            self.assertEqual(child.returncode, CLAIM_AND_DIE_EXIT_CODE, child.stderr)
            effects_before = [line for line in effect_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(effects_before), 1)
            stored = json.loads((ledger / f"{nonce_digest(nonce)}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["state"], "IN_FLIGHT")

            parent_handler_calls = {"n": 0}

            def parent_handler(action: str, _params: dict) -> str:
                parent_handler_calls["n"] += 1
                with open(effect_log, "a", encoding="utf-8") as fh:
                    fh.write(f"effect:{nonce}:{action}\n")
                return "should-never-run"

            restarted = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=parent_handler,
                reconcile_fn=None,
            )
            res = restarted.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(parent_handler_calls["n"], 0)
            effects_after = [line for line in effect_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(effects_after), 1)
            self.assertEqual(res.receipt["status_code"], STATUS_OUTCOME_UNKNOWN)
            self.assertFalse(res.receipt["retry_safe"])
            self.assertIn(UNESTABLISHED_OUTCOME, res.receipt["unestablished"])
            self.assertEqual(res.ledger_state, "OUTCOME_UNKNOWN")

            off_json = verify_receipt_offline(
                res.receipt,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertTrue(off_json["verified_offline"])
            self.assertFalse(off_json["retry_safe"])
            off_wire = verify_compact_wire_receipt_offline(
                res.compact_wire_frame.payload,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce=req["nonce"],
                expected_req_digest=req["request_digest"],
            )
            self.assertTrue(off_wire["verified_offline"])
            self.assertEqual(off_wire["status_code"], STATUS_OUTCOME_UNKNOWN)
            self.assertFalse(off_wire["retry_safe"])

            replay = restarted.process_request(req, src_addr=src, dst_addr=dst, seq_id=3)
            self.assertTrue(replay.replayed_from_ledger)
            self.assertEqual(replay.receipt["status_code"], STATUS_OUTCOME_UNKNOWN)
            effects_replay = [line for line in effect_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(effects_replay), 1)

    def test_empty_truncated_and_corrupt_ledger_records_fail_closed_and_block_handler(self):
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            ledger = Path(tmp)
            calls = {"n": 0}

            def handler(_a: str, _p: dict) -> str:
                calls["n"] += 1
                return "should-never-run"

            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=handler,
            )
            cases = [
                ("empty", b""),
                ("whitespace", b"   \n"),
                ("truncated", b'{"state":"IN_FLIGHT","nonce_digest":"ab'),
                ("non_object", b"[1, 2, 3]\n"),
                ("bad_utf8", b"\xff\xfe\x00\x01"),
                ("duplicate_key", b'{"state":"COMPLETED","state":"IN_FLIGHT"}'),
            ]
            for label, payload in cases:
                nonce = f"nonce-corrupt-{label}"
                req = sign_request_envelope(
                    field_key,
                    action="garden.status.snapshot",
                    params={"zone": "Room Alpha"},
                    nonce=nonce,
                    iat=1795453200,
                )
                rec_path = ledger / f"{nonce_digest(nonce)}.json"
                rec_path.write_bytes(payload)
                with self.assertRaises(LedgerCorruptionError):
                    bridge.process_request(req, src_addr=src, dst_addr=dst, seq_id=1)
                self.assertEqual(calls["n"], 0, f"handler ran on corrupt record: {label}")
                self.assertEqual(rec_path.read_bytes(), payload, f"corrupt record overwritten: {label}")

    def test_canonical_json_rfc8785_rules_and_duplicate_key_rejection(self):
        # UTF-16 code unit ordering: U+1F600 (D83D DE00) sorts BEFORE U+E000 (E000) in RFC 8785
        obj = {"\ue000": 1, "\U0001f600": 2, "a": -0.0, "b": 42}
        self.assertEqual(canonical_json(obj), '{"a":0,"b":42,"\U0001f600":2,"\ue000":1}')
        with self.assertRaises(ValueError):
            canonical_json({"x": float("nan")})
        with self.assertRaises(ValueError):
            canonical_json({"x": float("inf")})
        with self.assertRaises(OfflineVerificationError):
            loads_strict_json('{"k":1,"k":2}')
        with self.assertRaises(OfflineVerificationError):
            loads_strict_json('{"k":NaN}')

    def test_draft_00_pinned_request_and_receipt_vectors(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519

        caller_priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("01" * 32))
        gw_priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("02" * 32))
        caller_key = PrincipalKey("agent:handheld-a.mesh.local", caller_priv, caller_priv.public_key())
        gw_key = PrincipalKey("vessel:gateway-a.mesh.local", gw_priv, gw_priv.public_key())

        caller_pub_b64u = b64u_encode(caller_key.raw_public_bytes())
        gw_pub_b64u = b64u_encode(gw_key.raw_public_bytes())
        self.assertEqual(caller_pub_b64u, "iojj3XQJ8ZX9UtstPLpdcspnCb8dlBIb83SIAbQPb1w")
        self.assertEqual(gw_pub_b64u, "gTl3Dqh9F19Wo1Rmw0x-zMuNipG07jeiXfYPW4_Js5Q")

        nonce = "mbx-vec-20261208-0001"
        action = "garden.status.snapshot"
        params = {"zone": "Room Alpha"}
        iat = 1795453200
        result_text = "Garden: Room Alpha 68F VPD 1.05 | Fan 01=ON Pump 001=09:00,17:00"
        self.assertEqual(len(result_text.encode("utf-8")), 64)

        self.assertEqual(
            nonce_digest(nonce),
            "47cfcdcd2957942ba61710e054f8b07e2b09ec3b5e8bc167473a064a3f3bd76e",
        )
        req_core = canonical_json({"caller_id": caller_key.agent_id, "action": action, "params": params, "nonce": nonce})
        self.assertEqual(
            req_core,
            '{"action":"garden.status.snapshot","caller_id":"agent:handheld-a.mesh.local","nonce":"mbx-vec-20261208-0001","params":{"zone":"Room Alpha"}}',
        )
        req_dig = request_core_digest(caller_key.agent_id, action, params, nonce)
        self.assertEqual(req_dig, "24e8c3ce080486bfd1fb9fb36f2a7041f267c2bf06a4384a79378c71e3075de3")

        env = sign_request_envelope(caller_key, action=action, params=params, nonce=nonce, iat=iat)
        self.assertEqual(
            env["sig_b64u"],
            "nc7LCnzk-OhyU7lFk7zMZTyGReBh-RLVJ-pYI8Qg62ZqQrMHNrCFQz1ns37mqvX4_HWnJ6HjL4mEr4DuWzmyBQ",
        )
        unsigned_env = {k: v for k, v in env.items() if k != "sig_b64u"}
        self.assertTrue(verify_b64u_signature(caller_pub_b64u, unsigned_env, env["sig_b64u"]))

        with tempfile.TemporaryDirectory() as tmp:
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=gw_key,
                enrolled_callers={caller_key.agent_id: caller_pub_b64u},
                handler=lambda _a, _p: result_text,
            )
            receipt, wire = bridge._sign_and_pack_outcome(
                n_digest=nonce_digest(nonce),
                calc_req_digest=req_dig,
                caller_id=caller_key.agent_id,
                action=action,
                exec_seq=1,
                issued_epoch=iat,
                policy_outcome="ACCEPTED_EXECUTED_ONCE",
                status_code=STATUS_EXECUTED_ONCE,
                result_text=result_text,
                unestablished=[],
            )
        self.assertEqual(
            receipt["signature"]["sig_b64u"],
            "hWzkcUa3Zn_hbGItgkmxL7SiegxPF1ugvpVwofWK2WQ4kpyddrDYzXWrQdtij2foWWyE-Q4_LD32Ndw8WTnvDw",
        )
        self.assertEqual(len(wire), 173)
        self.assertTrue(
            verify_receipt_offline(
                receipt,
                pinned_watchtower_pub_b64u=gw_pub_b64u,
                expected_nonce=nonce,
                expected_req_digest=req_dig,
            )["verified_offline"]
        )
        self.assertTrue(
            verify_compact_wire_receipt_offline(
                wire,
                pinned_watchtower_pub_b64u=gw_pub_b64u,
                expected_nonce=nonce,
                expected_req_digest=req_dig,
            )["verified_offline"]
        )

    def test_miridon_concurrent_duplicate_burst_while_in_flight(self):
        """Regression test contributed by Miridon Sadiku: 8 duplicates during active IN_FLIGHT."""
        with tempfile.TemporaryDirectory() as tmp:
            started = threading.Event()
            release = threading.Event()
            count_lock = threading.Lock()
            calls = 0

            def handler(_action: str, _params: dict) -> str:
                nonlocal calls
                with count_lock:
                    calls += 1
                started.set()
                if not release.wait(15):
                    raise TimeoutError("handler release timed out")
                return "test completed"

            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=handler,
            )
            request = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 300},
                nonce="independent-concurrency-burst-01",
                iat=1795453200,
            )

            def process(seq: int):
                return bridge.process_request(request, src_addr=src, dst_addr=dst, seq_id=seq)

            with ThreadPoolExecutor(max_workers=9) as pool:
                original = pool.submit(process, 1)
                try:
                    self.assertTrue(started.wait(10), "original handler never started")
                    duplicate_futures = [pool.submit(process, i) for i in range(2, 10)]
                    duplicates = [f.result(timeout=10) for f in duplicate_futures]
                    self.assertTrue(
                        all(r.receipt["status_code"] == STATUS_IN_PROGRESS for r in duplicates)
                    )
                    self.assertEqual(calls, 1, "a duplicate invoked the handler")
                finally:
                    release.set()
                first = original.result(timeout=10)
                self.assertEqual(first.receipt["status_code"], STATUS_EXECUTED_ONCE)
                replay = process(10)
                self.assertTrue(replay.replayed_from_ledger)
                self.assertEqual(calls, 1)

    def test_synchronized_pre_claim_atomic_link_race_no_file_exists_error_and_single_execution(self):
        """Phase 1 os.link() race: 8 workers race fresh claim simultaneously with zero errors."""
        with tempfile.TemporaryDirectory() as tmp:
            worker_count = 8
            barrier = threading.Barrier(worker_count, timeout=10)
            release = threading.Event()
            entered = threading.Event()
            count_lock = threading.Lock()
            calls = 0

            def handler(_action: str, _params: dict) -> str:
                nonlocal calls
                with count_lock:
                    calls += 1
                entered.set()
                if not release.wait(10):
                    raise TimeoutError("handler release timed out")
                return "atomic-claim-ok"

            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=handler,
            )
            request = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 60},
                nonce="synchronized-pre-claim-race-01",
                iat=1795453200,
            )

            def racer(seq: int):
                barrier.wait()
                return bridge.process_request(request, src_addr=src, dst_addr=dst, seq_id=seq)

            with ThreadPoolExecutor(max_workers=worker_count) as pool:
                futures = [pool.submit(racer, i) for i in range(1, worker_count + 1)]
                self.assertTrue(entered.wait(10), "no worker won the atomic claim")
                # Let losers hit the IN_FLIGHT record before releasing the winner
                release.set()
                results = [f.result(timeout=10) for f in futures]

            self.assertEqual(calls, 1, "handler must execute strictly once under synchronized claim race")
            statuses = [r.receipt["status_code"] for r in results]
            self.assertIn(STATUS_EXECUTED_ONCE, statuses)
            self.assertTrue(
                all(s in (STATUS_EXECUTED_ONCE, STATUS_IN_PROGRESS) for s in statuses),
                f"unexpected status codes under race: {statuses}",
            )

    def test_normative_schema_and_cross_field_issued_at_epoch_validation(self):
        """Nicholas Kornoelje §3.2: strict field bounds and issued_at <-> issued_at_epoch parity."""
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: "Garden: 68F VPD 1.05",
            )
            req = sign_request_envelope(
                field_key,
                action="garden.status.snapshot",
                params={"zone": "Room Alpha"},
                nonce="nonce-schema-validation-01",
                iat=1795453200,
            )
            res = bridge.process_request(req, src_addr=src, dst_addr=dst)

            # 1. Cross-field mismatch: issued_at != issued_at_epoch
            bad_ts = self._resign_receipt(wt_key, res.receipt, issued_at="2026-11-23T17:00:01Z")
            with self.assertRaises(OfflineVerificationError) as ctx:
                verify_receipt_offline(
                    bad_ts,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )
            self.assertIn("issued_at", str(ctx.exception))

            # 2. Non-Z / offset RFC 3339 format rejected
            bad_fmt = self._resign_receipt(wt_key, res.receipt, issued_at="2026-11-23T17:00:00+00:00")
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_fmt,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # 3. Cross-field result_digest mismatch rejected
            bad_rd = self._resign_receipt(wt_key, res.receipt, result_digest="0" * 64)
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_rd,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # 4. Unknown or duplicate unestablished tokens rejected
            bad_tok = self._resign_receipt(wt_key, res.receipt, unestablished=["made_up_token"])
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_tok,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # 5. status_code=1 with non-empty unestablished rejected
            bad_exec_unest = self._resign_receipt(
                wt_key, res.receipt, unestablished=[UNESTABLISHED_EXECUTION_CARDINALITY]
            )
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_exec_unest,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # 6. status_code=7 missing execution_cardinality rejected
            bad_rec7 = self._resign_receipt(
                wt_key, res.receipt, status_code=STATUS_RECONCILED_CONFIRMED, unestablished=[]
            )
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    bad_rec7,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req["nonce"],
                    expected_req_digest=req["request_digest"],
                )

            # 7. Request envelope schema validation (bad v / negative iat)
            bad_env = dict(req)
            bad_env["v"] = 2
            with self.assertRaises(ValueError):
                bridge.process_request(bad_env, src_addr=src, dst_addr=dst)

    def test_authorization_boundary_retrieval_after_execution_expiry_and_retrieval_denial_non_inference(self):
        """B1 outcome-check convergence: execution auth vs retrieval auth separation."""
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, pinned = self._parties()
            auth_state = {"exec_allowed": True, "retrieval_allowed": True}
            calls = {"n": 0}

            def handler(_a: str, _p: dict) -> str:
                calls["n"] += 1
                return "Actuated once"

            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=handler,
                execution_auth_fn=lambda _env: auth_state["exec_allowed"],
                retrieval_auth_fn=lambda _env: auth_state["retrieval_allowed"],
            )
            req1 = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 120},
                nonce="nonce-auth-sep-01",
                iat=1795453200,
            )
            tx1 = bridge.process_request(req1, src_addr=src, dst_addr=dst, seq_id=1)
            self.assertEqual(calls["n"], 1)
            self.assertEqual(tx1.receipt["status_code"], STATUS_EXECUTED_ONCE)

            # Outage occurs; execution authority expires/rotates.
            auth_state["exec_allowed"] = False

            # New nonce MUST be blocked pre-invocation.
            req2 = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 120},
                nonce="nonce-auth-sep-02",
                iat=1795453300,
            )
            with self.assertRaises(ExecutionAuthorizationError):
                bridge.process_request(req2, src_addr=src, dst_addr=dst, seq_id=2)
            self.assertEqual(calls["n"], 1)

            # Read-only retrieval for req1 STILL succeeds without invoking handler.
            replayed = bridge.process_request(req1, src_addr=src, dst_addr=dst, seq_id=3)
            self.assertTrue(replayed.replayed_from_ledger)
            self.assertEqual(calls["n"], 1)
            self.assertEqual(
                verify_receipt_offline(
                    replayed.receipt,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req1["nonce"],
                    expected_req_digest=req1["request_digest"],
                )["status_code"],
                STATUS_EXECUTED_ONCE,
            )

            # If retrieval itself is denied, RetrievalAuthorizationError is raised without
            # mutating the ledger or implying non-execution.
            auth_state["retrieval_allowed"] = False
            with self.assertRaises(RetrievalAuthorizationError) as ctx:
                bridge.process_request(req1, src_addr=src, dst_addr=dst, seq_id=4)
            self.assertIn("unresolved", str(ctx.exception).casefold())
            self.assertEqual(calls["n"], 1)

            # Once retrieval permission is restored, the same recorded outcome is recovered.
            auth_state["retrieval_allowed"] = True
            recovered = bridge.process_request(req1, src_addr=src, dst_addr=dst, seq_id=5)
            self.assertEqual(recovered.receipt["status_code"], STATUS_EXECUTED_ONCE)
            self.assertEqual(calls["n"], 1)

    def test_b1_6_reply_swap_rejection_and_cross_caller_confidentiality(self):
        """Andrii/Ise B1-6: swapped replies fail binding; cross-caller replay leaks nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            caller_a = PrincipalKey.generate("agent:caller-a.mesh.local")
            caller_b = PrincipalKey.generate("agent:caller-b.mesh.local")
            wt_key = PrincipalKey.generate("vessel:gateway-a.mesh.local")
            pinned = b64u_encode(wt_key.raw_public_bytes())
            src = InterMeshAddress.parse("handheld.mesh.local")
            dst = InterMeshAddress.parse("gateway.mesh.local")
            enrolled = {
                caller_a.agent_id: b64u_encode(caller_a.raw_public_bytes()),
                caller_b.agent_id: b64u_encode(caller_b.raw_public_bytes()),
            }
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, p: f"Booked:{p['booking_id']}",
            )

            # Two distinct inquiries under the same logical booking/task.
            req_1 = sign_request_envelope(
                caller_a,
                action="hotel.booking.confirm",
                params={"booking_id": "BK-9001"},
                nonce="inq-001",
                iat=1795453200,
            )
            req_2 = sign_request_envelope(
                caller_a,
                action="hotel.booking.confirm",
                params={"booking_id": "BK-9001"},
                nonce="inq-002",
                iat=1795453201,
            )
            res_1 = bridge.process_request(req_1, src_addr=src, dst_addr=dst, seq_id=1)
            res_2 = bridge.process_request(req_2, src_addr=src, dst_addr=dst, seq_id=2)

            # Swapping signed replies between inq-001 and inq-002 MUST fail both JSON and MB1 checks.
            with self.assertRaises(OfflineVerificationError):
                verify_receipt_offline(
                    res_2.receipt,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req_1["nonce"],
                    expected_req_digest=req_1["request_digest"],
                )
            with self.assertRaises(OfflineVerificationError):
                verify_compact_wire_receipt_offline(
                    res_1.compact_wire_frame.payload,
                    pinned_watchtower_pub_b64u=pinned,
                    expected_nonce=req_2["nonce"],
                    expected_req_digest=req_2["request_digest"],
                )

            # Cross-caller confidentiality: caller_b reusing caller_a's nonce MUST fail closed
            # with NonceConflictError and NEVER disclose caller_a's recorded outcome.
            cross_caller_req = sign_request_envelope(
                caller_b,
                action="hotel.booking.confirm",
                params={"booking_id": "BK-9001"},
                nonce="inq-001",
                iat=1795453202,
            )
            with self.assertRaises(NonceConflictError):
                bridge.process_request(cross_caller_req, src_addr=src, dst_addr=dst, seq_id=3)

    def test_mr1_signed_key_revocation_tombstone_and_monotonic_epoch(self):
        """Sub-200B Master-Admin signed MR1 tombstone permanently blocks compromised radio key."""
        with tempfile.TemporaryDirectory() as tmp:
            field_key, wt_key, src, dst, enrolled, _pinned = self._parties()
            admin_key = PrincipalKey.generate("admin:master-a.mesh.local")
            admin_pub = b64u_encode(admin_key.raw_public_bytes())
            ledger = Path(tmp)
            calls = {"n": 0}

            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: calls.__setitem__("n", calls["n"] + 1) or "ok",
                master_admin_pub_b64u=admin_pub,
            )
            mr1_wire = pack_revocation_wire_frame(
                target_pubkey_raw=field_key.raw_public_bytes(),
                revocation_epoch=1,
                issued_at_epoch=1795453200,
                reason_code=REVOCATION_REASON_DEVICE_LOST_OR_STOLEN,
                master_admin_key=admin_key,
            )
            self.assertEqual(len(mr1_wire), 109)
            self.assertLessEqual(len(mr1_wire) + 16, MTU_MAX_BYTES)

            applied = bridge.apply_revocation_frame(mr1_wire)
            self.assertEqual(applied["revocation_epoch"], 1)
            self.assertEqual(
                applied["target_pubkey_hash"],
                hashlib.sha256(field_key.raw_public_bytes()).hexdigest(),
            )

            # Replaying the same or lower epoch MUST fail closed.
            with self.assertRaises(OfflineVerificationError):
                bridge.apply_revocation_frame(mr1_wire)

            # Revoked caller MUST be blocked pre-invocation even across a gateway restart.
            restarted = IdempotentLoRaMailboxBridge(
                ledger_dir=ledger,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: calls.__setitem__("n", calls["n"] + 1) or "should-not-run",
                master_admin_pub_b64u=admin_pub,
            )
            req = sign_request_envelope(
                field_key,
                action="garden.flood_pump.actuate",
                params={"duration_s": 300},
                nonce="nonce-after-revocation-01",
                iat=1795453250,
            )
            with self.assertRaises(ExecutionAuthorizationError):
                restarted.process_request(req, src_addr=src, dst_addr=dst, seq_id=1)
            self.assertEqual(calls["n"], 0)

    def test_draft_01_pinned_reconciled_confirmed_and_mr1_vectors(self):
        """Pin Appendix B status_code=7 (RECONCILED_CONFIRMED) and MR1 revocation vectors."""
        from cryptography.hazmat.primitives.asymmetric import ed25519

        caller_priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("01" * 32))
        gw_priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("02" * 32))
        admin_priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("03" * 32))
        caller_key = PrincipalKey("agent:handheld-a.mesh.local", caller_priv, caller_priv.public_key())
        gw_key = PrincipalKey("vessel:gateway-a.mesh.local", gw_priv, gw_priv.public_key())
        admin_key = PrincipalKey("admin:master-a.mesh.local", admin_priv, admin_priv.public_key())

        gw_pub_b64u = b64u_encode(gw_key.raw_public_bytes())
        admin_pub_b64u = b64u_encode(admin_key.raw_public_bytes())
        self.assertEqual(admin_pub_b64u, "7UkoxijRwsbq6QM4kFmVYSlZJzpcY_k2NsFGFKyHN9E")

        nonce = "mbx-vec-20261208-0001"
        action = "garden.status.snapshot"
        params = {"zone": "Room Alpha"}
        iat = 1795453200
        req_dig = request_core_digest(caller_key.agent_id, action, params, nonce)
        rec_text = "Reconciled: Room Alpha Pump 001=OFF (target state observed)"
        self.assertEqual(len(rec_text.encode("utf-8")), 59)

        with tempfile.TemporaryDirectory() as tmp:
            bridge = IdempotentLoRaMailboxBridge(
                ledger_dir=Path(tmp),
                watchtower_key=gw_key,
                enrolled_callers={caller_key.agent_id: b64u_encode(caller_key.raw_public_bytes())},
                handler=lambda _a, _p: rec_text,
            )
            receipt7, wire7 = bridge._sign_and_pack_outcome(
                n_digest=nonce_digest(nonce),
                calc_req_digest=req_dig,
                caller_id=caller_key.agent_id,
                action=action,
                exec_seq=1,
                issued_epoch=iat,
                policy_outcome=POLICY_RECONCILED_AFTER_RESTART,
                status_code=STATUS_RECONCILED_CONFIRMED,
                result_text=rec_text,
                unestablished=[UNESTABLISHED_EXECUTION_CARDINALITY],
            )

        self.assertEqual(
            receipt7["signature"]["sig_b64u"],
            "GbpfAIqWPXQyGjyByjbAetOEvvXudl8Q4v4Gz9E1W-mQ6bhlG-btt5AcgLcJ4Kxp2_8lwA-RBvNAEyarezAnCw",
        )
        self.assertEqual(len(wire7), 168)
        self.assertEqual(
            wire7.hex(),
            "4d423107000000016b04711047cfcdcd2957942ba61710e054f8b07e24e8c3ce"
            "080486bfd1fb9fb36f2a70413b5265636f6e63696c65643a20526f6f6d20416c"
            "7068612050756d70203030313d4f46462028746172676574207374617465206f"
            "627365727665642985c5b5852a88224ea4a0251c0c44b46ae52d6025042106c8"
            "6a0ea04056c72a18c5acf35c661f2b746db15197b28ae41cb7b23dc63d9a0981"
            "448ca344cb45e907",
        )
        v7 = verify_receipt_offline(
            receipt7,
            pinned_watchtower_pub_b64u=gw_pub_b64u,
            expected_nonce=nonce,
            expected_req_digest=req_dig,
        )
        self.assertEqual(v7["status_code"], STATUS_RECONCILED_CONFIRMED)
        self.assertEqual(v7["unestablished"], [UNESTABLISHED_EXECUTION_CARDINALITY])
        self.assertFalse(v7["retry_safe"])
        v7_wire = verify_compact_wire_receipt_offline(
            wire7,
            pinned_watchtower_pub_b64u=gw_pub_b64u,
            expected_nonce=nonce,
            expected_req_digest=req_dig,
        )
        self.assertEqual(v7_wire["status_code"], STATUS_RECONCILED_CONFIRMED)
        self.assertFalse(v7_wire["retry_safe"])

        mr1 = pack_revocation_wire_frame(
            target_pubkey_raw=caller_key.raw_public_bytes(),
            revocation_epoch=1,
            issued_at_epoch=iat,
            reason_code=REVOCATION_REASON_DEVICE_LOST_OR_STOLEN,
            master_admin_key=admin_key,
        )
        self.assertEqual(len(mr1), 109)
        self.assertEqual(
            mr1.hex(),
            "4d523101000000016b04711034750f98bd59fcfc946da45aaabe933be154a4b5"
            "094e1c4abf42866505f3c97e02f04dedb3e91a154d4d1d8dcc9765864ac1aaf0"
            "07544ff55206d45f2924c595201edef53beb3de64c7a376663f118ff84fdbbec"
            "76ef11f51cc0bff35f14364000",
        )
        vmr1 = verify_revocation_wire_frame_offline(
            mr1, pinned_master_admin_pub_b64u=admin_pub_b64u, min_revocation_epoch=0
        )
        self.assertTrue(vmr1["verified_offline"])
        self.assertEqual(vmr1["revocation_epoch"], 1)


if __name__ == "__main__":
    unittest.main()
