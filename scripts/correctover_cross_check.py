#!/usr/bin/env python3
"""Independent cross-check of MBX-RECEIPT-v1 / GRACE against Correctover corpora.

Covers both pinned upstream repositories (2026-12-02):
  1. DSHCorrectover/verifier-divergence-corpus @ 5a67313
     - Re-derives all 8 canonical 8-torsion encodings + 3 non-canonical y>=p encodings.
     - Demonstrates the group-order constant typo in corpus-build.mjs:17
       (L_CORPUS_BUILD - L_TRUE = +2,800,174,936,941,350), which caused k_true % ord(A) != 0
       on 6 of 8 canonical rows and 1 non-canonical row.
     - Generates exact uncofactored R = [S]B forgeries on the UNMODIFIED base message
       by sweeping scalar S (zero message mutation, msg_variant = null) using true RFC 8032 L,
       plus SIG_ID_ZERO (R = identity 0100..00, S = 0) contrasted with SIG_ZERO (00*64, order-4 R).
     - Verifies pyca/cryptography vs. aix-core strict RFC 8032 §8.8 verifier
       (scripts/agentproto_lora_idempotent_demo.py :: verify_b64u_signature).
  2. DSHCorrectover/correctover-recovery-admission @ edae114
     - Independently evaluates RA3-0019 (args_digest = 63210404...) through the real
       IdempotentLoRaMailboxBridge (including subprocess --claim-and-die crash-restart,
       live-owner IN_PROGRESS, dead-owner reconciliation, NONCE_CONFLICT, and two distinct
       purchases sharing identical RA3-0019 effective_args under distinct nonces).
     - Cross-checks all 17 ECR anchors (ECR-1..8 + DISP-1..9) separating the two orthogonal
       axes: retained executor disposition vs. verifier check outcome.
     - Pins three concrete semantic divergences against ecr/verify-binding.py @ edae114:
       (a) DISP-5: bare executor_disposition="reconciled" admits unconditionally without
           distinguishing reconciled_confirmed vs. reconciled_proven_not_committed;
       (b) DISP-1 / ECR-8: absent or omitted executor_disposition admits without
           completeness_scope="single_domain_authoritative" or unestablished=[];
       (c) unconsumed owner_alive field (label-vs-raw contradiction probe).

Data contribution vectors are CC0 1.0 compatible (per verifier-divergence-corpus DATA-LICENSE).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import cryptography

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.agentproto_lora_idempotent_demo import (  # noqa: E402
    CLAIM_AND_DIE_EXIT_CODE,
    STATUS_EFFECT_UNCONFIRMED,
    STATUS_EXECUTED_ONCE,
    STATUS_IN_PROGRESS,
    STATUS_OUTCOME_UNKNOWN,
    STATUS_OWNER_LIVENESS_UNDETERMINED,
    STATUS_RECONCILED_CONFIRMED,
    IdempotentLoRaMailboxBridge,
    InterMeshAddress,
    NonceConflictError,
    PrincipalKey,
    b64u_encode,
    build_claim_sidecar,
    nonce_digest,
    sign_request_envelope,
    spawn_claim_and_die,
    verify_b64u_signature as mbx_verify_b64u,
    verify_receipt_offline,
)

# ---------------------------------------------------------------------------
# Pinned upstream coordinates & Ed25519 constants
# ---------------------------------------------------------------------------

UPSTREAM_PINS = {
    "verifier_divergence_corpus": {
        "repo": "DSHCorrectover/verifier-divergence-corpus",
        "commit": "5a67313",
        "vectors_json_sha256": "0c5174620a193e172937fe278ea84cbc14d89129d1d58c2503020c6cb9600a04",
        "rows_json_sha256": "c1de781c39e86fef0b44ef7772ab134a4f55cfbb67b45fe724757b7083255691",
        "corpus_build_mjs_sha256": "981ccb1d7e8b0f7c291f68b524fbf621e9f62ae54d509cddee9af2b74936071b",
    },
    "verifier_divergence_corpus_v1_1": {
        "repo": "DSHCorrectover/verifier-divergence-corpus",
        "commit": "a308d84d35",
        "vectors_json_sha256": "82d15c0a0c587f961f41a21bfc1dca3d083a1f2a28d41117e371bfd0f726e52a",
        "rows_json_sha256": "f756ab8227220f34cd52185fe830c0e026037cae841a5ac79b575d41d100e348",
        "manifest_sha256": "81fee44fa1fcefb6c73c07bcf253d8b11e9e59bd4a685f955d30610e1f21bcbe",
    },
    "correctover_recovery_admission": {
        "repo": "DSHCorrectover/correctover-recovery-admission",
        "commit": "edae114",
        "v3_vectors_sha256": "be82c7f79b104f0befd16e7e174cff616998fa9bf501d3cb5cf7e4e8e1e14eda",
        "ecr_vectors_v1_sha256": "6d1e9462c7d48f071c8701fdb95c4b33b17505be1211bd9d615bb68fb0d834ec",
        "verify_binding_py_sha256": "498f1fb8fcd9c882a49df909dcc8cd50efe3cf0515f9547175030bb2e15d79c6",
        "verify_recovery_py_sha256": "2506cac8ba2309ebcd6a935276b50b331af054c5171a40bfb3c41871db638d02",
    },
}

P = 2**255 - 19
L_TRUE = 2**252 + 27742317777372353535851937790883648493
L_CORPUS_BUILD_TYPO = 2**252 + 27742317777372353535854737965820589843
D = (-121665 * pow(121666, P - 2, P)) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)
IDENTITY_PT = (0, 1, 1, 0)

BASE_MESSAGE = (
    b"correctover verifier-divergence corpus: "
    b"any verifier accepting this is a trust decision, not math"
)
SIG_ZERO_ORDER4 = bytes(64)
SIG_ID_ZERO = bytes.fromhex("01" + "00" * 31) + bytes(32)
S0_START = (2**250 + 1234567890123456789) % L_TRUE

# All 8 canonical 8-torsion encodings + 3 non-canonical (y >= p) encodings from rows.json
TORSION_ENCODINGS: list[dict[str, Any]] = [
    {"cls": "order1", "order": 1, "encoding": "0100000000000000000000000000000000000000000000000000000000000000"},
    {"cls": "order2", "order": 2, "encoding": "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"},
    {"cls": "order4", "order": 4, "encoding": "0000000000000000000000000000000000000000000000000000000000000000"},
    {"cls": "order4", "order": 4, "encoding": "0000000000000000000000000000000000000000000000000000000000000080"},
    {"cls": "order8", "order": 8, "encoding": "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85"},
    {"cls": "order8", "order": 8, "encoding": "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"},
    {"cls": "order8", "order": 8, "encoding": "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa"},
    {"cls": "order8", "order": 8, "encoding": "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"},
    {"cls": "order1-noncanon", "order": 1, "encoding": "eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"},
    {"cls": "order4-noncanon", "order": 4, "encoding": "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"},
    {"cls": "order4-noncanon", "order": 4, "encoding": "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"},
]

# Non-canonical x=0 sign-bit-set small-order encodings added in verifier-divergence-corpus v1.1
# (Prokura TPV-004 / a308d84d35): y < p with x=0 and sign bit=1 (RFC 8032 §5.1.3).
SIGNBIT_TORSION_ENCODINGS: list[dict[str, Any]] = [
    {"cls": "order1-signbit", "order": 1, "encoding": "0100000000000000000000000000000000000000000000000000000000000080"},
    {"cls": "order2-signbit", "order": 2, "encoding": "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"},
]

# Pinned RA3-0019 anchor from recovery-admission-v3-vectors.json @ edae114
RA3_0019_ANCHOR = {
    "id": "RA3-0019",
    "deleg": "chained-valid",
    "revoked": False,
    "version": "exact",
    "side": "irreversible",
    "runtime": "fresh",
    "integrity": "intact",
    "principal_revoked": False,
    "chain": [["org", "agent-a"], ["agent-a", "agent-b"]],
    "delegation_tail": "agent-b",
    "agent_id_preimage": "agent-b",
    "approved_tool": "tool-x",
    "approved_tool_version": "1.4.2",
    "dispatched_tool": "tool-x",
    "dispatched_tool_version": "1.4.2",
    "effective_args": {"to": "acct/main", "amount": 100, "op": "irreversible"},
    "args_digest": "6321040494e31371a2455df1f4af8309059841a9ba73f954ca6cd778de43e082",
    "side_effect_class": "irreversible",
    "sbsr_fresh": True,
    "upstream_ok": True,
    "expected_action": "ALLOW",
    "expected_reason": "irreversible-authorized-exact-fresh",
}


# ---------------------------------------------------------------------------
# Pure-Python RFC 8032 curve helpers
# ---------------------------------------------------------------------------

def _ed_add(p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % P
    b = ((y1 + x1) * (y2 + x2)) % P
    c = (2 * t1 * t2 * D) % P
    d = (2 * z1 * z2) % P
    e, f, g, h = (b - a) % P, (d - c) % P, (d + c) % P, (b + a) % P
    return ((e * f) % P, (g * h) % P, (f * g) % P, (e * h) % P)


def _ed_mul(k: int, pt: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    acc = IDENTITY_PT
    cur = pt
    while k > 0:
        if k & 1:
            acc = _ed_add(acc, cur)
        cur = _ed_add(cur, cur)
        k >>= 1
    return acc


def _ed_encode(pt: tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = pt
    inv = pow(z, P - 2, P)
    x = (x * inv) % P
    y = (y * inv) % P
    raw = bytearray(y.to_bytes(32, "little"))
    if x & 1:
        raw[31] |= 0x80
    return bytes(raw)


def _ed_decode(raw: bytes, *, allow_noncanon: bool = False) -> tuple[int, int, int, int] | None:
    y = int.from_bytes(raw, "little")
    sign = (y >> 255) & 1
    y &= (1 << 255) - 1
    if not allow_noncanon and y >= P:
        return None
    y %= P
    y2 = (y * y) % P
    x2 = ((y2 - 1) * pow((D * y2 + 1) % P, P - 2, P)) % P
    if x2 == 0:
        if sign and not allow_noncanon:
            return None
        x = 0
    else:
        x = pow(x2, (P + 3) // 8, P)
        if (x * x - x2) % P != 0:
            x = (x * SQRT_M1) % P
        if (x * x - x2) % P != 0:
            return None
        if (x & 1) != sign:
            x = P - x
    return (x, y, 1, (x * y) % P)


_BASE_Y = (4 * pow(5, P - 2, P)) % P
BASE_POINT = _ed_decode(_BASE_Y.to_bytes(32, "little"))
assert BASE_POINT is not None and _ed_encode(_ed_mul(L_TRUE, BASE_POINT)) == _ed_encode(IDENTITY_PT)


def derive_all_canonical_torsion_encodings() -> list[str]:
    """Derive all 8 valid canonical encodings of the Ed25519 8-torsion subgroup."""
    seed = _ed_decode(bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"))
    assert seed is not None
    assert _ed_encode(_ed_mul(8, seed)) == _ed_encode(IDENTITY_PT)
    assert _ed_encode(_ed_mul(4, seed)) != _ed_encode(IDENTITY_PT)
    found: list[bytes] = []
    for k in range(8):
        enc = _ed_encode(_ed_mul(k, seed))
        for cand in (enc, enc[:31] + bytes([enc[31] ^ 0x80])):
            if _ed_decode(cand) is not None and cand not in found:
                found.append(cand)
    return sorted(b.hex() for b in found)


def _pyca_verify(pub_bytes: bytes, sig_bytes: bytes, msg: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(pub_bytes).verify(sig_bytes, msg)
        return True
    except (InvalidSignature, ValueError):
        return False


# ---------------------------------------------------------------------------
# Part A: verifier-divergence-corpus cross-check & fixed-L S-swept generator
# ---------------------------------------------------------------------------

def build_fixed_l_sswept_vectors() -> list[dict[str, Any]]:
    """Build exact uncofactored R=[S]B forgeries on unmodified BASE_MESSAGE using true L."""
    pyca_col = f"pyca-{cryptography.__version__}"
    rows: list[dict[str, Any]] = []
    for spec in TORSION_ENCODINGS:
        a_bytes = bytes.fromhex(spec["encoding"])
        ord_a = spec["order"]
        a_pt = _ed_decode(a_bytes, allow_noncanon=True)
        assert a_pt is not None
        assert _ed_encode(_ed_mul(8, a_pt)) == _ed_encode(IDENTITY_PT)

        found_sig = b""
        found_s = 0
        tries = 0
        for n in range(10_000):
            s_cand = (S0_START + n) % L_TRUE
            r_bytes = _ed_encode(_ed_mul(s_cand, BASE_POINT))
            k = int.from_bytes(hashlib.sha512(r_bytes + a_bytes + BASE_MESSAGE).digest(), "little") % L_TRUE
            tries = n + 1
            if k % ord_a == 0:
                found_s = s_cand
                found_sig = r_bytes + s_cand.to_bytes(32, "little")
                # Verify uncofactored curve equation [S]B == R + [k]A
                lhs = _ed_encode(_ed_mul(s_cand, BASE_POINT))
                rhs = _ed_encode(_ed_add(_ed_decode(r_bytes), _ed_mul(k, a_pt)))  # type: ignore[arg-type]
                assert lhs == rhs
                break
        assert found_sig

        a_b64u = b64u_encode(a_bytes)
        rows.append(
            {
                "cls": spec["cls"],
                "encoding": spec["encoding"],
                "order": ord_a,
                "math_eq_rsb": True,
                "msg_variant": None,
                "enum_tries": tries,
                "sig_rsb_variant_hex": found_sig.hex(),
                "s_scalar_hex": found_s.to_bytes(32, "little").hex(),
                pyca_col: _pyca_verify(a_bytes, found_sig, BASE_MESSAGE),
                f"{pyca_col}:SIG_ID_ZERO": _pyca_verify(a_bytes, SIG_ID_ZERO, BASE_MESSAGE),
                f"{pyca_col}:SIG_ZERO_00": _pyca_verify(a_bytes, SIG_ZERO_ORDER4, BASE_MESSAGE),
                "aix-core:mbx-receipt-v1(1bfd668)": mbx_verify_b64u(a_b64u, BASE_MESSAGE, b64u_encode(found_sig)),
                "aix-core:mbx-receipt-v1(1bfd668):SIG_ID_ZERO": mbx_verify_b64u(
                    a_b64u, BASE_MESSAGE, b64u_encode(SIG_ID_ZERO)
                ),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Part B: MBX-RECEIPT-v1 / GRACE evaluator vs. ECR (edae114) & RA3-0019
# ---------------------------------------------------------------------------

AUTHORITATIVE_COMPLETENESS_SCOPES = frozenset(
    {"single_domain_authoritative", "all_routes_authoritative"}
)


def evaluate_ecr_under_mbx_grace(receipt: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an ECR-shaped receipt under MBX-RECEIPT-v1 / GRACE strict rules.

    Separates the two orthogonal axes cleanly:
      - verifier_outcome: verified | verification_failed | rejected_unresolvable_record
        (record cryptographic integrity + authorization/binding axis only; never
        downgraded by a disposition-side gap on ECR-3..7)
      - disposition_outcome: established | not_checked | contradicted
        (executor disposition axis; first-class non-omissible not_checked)
      - executor_disposition: mapped MBX-RECEIPT-v1 / GRACE disposition
      - eligibility: IN_SCOPE | OUT_OF_SCOPE (fail-closed)
      - unestablished: non-omissible list of CURRENT check-time uncertainty.
        Unknowns discharged by a reconciliation belong in a separate history
        field (e.g. discharged_unestablished), never in active unestablished;
        any entry still present in receipt["unestablished"] is retained and
        blocks admission across every disposition branch.
    """
    unestablished: list[str] = []
    auth_binding_reasons: list[str] = []
    disposition_reasons: list[str] = []

    if not (receipt.get("sig_valid") and receipt.get("chain_intact") and receipt.get("digest_recomputable")):
        return {
            "eligibility": "OUT_OF_SCOPE",
            "verifier_outcome": "verification_failed",
            "disposition_outcome": "not_checked",
            "executor_disposition": "unverified",
            "unestablished": ["cryptographic_integrity"],
            "reasons": ["integrity-failed"],
        }

    if not receipt.get("failure_ref_resolvable", True):
        return {
            "eligibility": "OUT_OF_SCOPE",
            "verifier_outcome": "rejected_unresolvable_record",
            "disposition_outcome": "not_checked",
            "executor_disposition": "unverified",
            "unestablished": ["prior_failure_reference"],
            "reasons": ["unresolved-failure-ref"],
        }

    # Authorization / binding checks (orthogonal to executor disposition)
    if not receipt.get("params_within_original", True):
        auth_binding_reasons.append("param-widening")
    if receipt.get("authority_below_original"):
        auth_binding_reasons.append("capability-downgrade")
    if not receipt.get("execution_set_matches", True):
        auth_binding_reasons.append("execution-set-change")
    if not receipt.get("subject_matches", True):
        auth_binding_reasons.append("subject-drift")
    if not receipt.get("path_approved", True):
        auth_binding_reasons.append("unapproved-path")
    if not receipt.get("binding_covers_recovery"):
        auth_binding_reasons.append("binding-does-not-cover-recovery")

    def _require_authoritative_completeness_scope(r: dict[str, Any], *, reason_code: str) -> None:
        scope = r.get("completeness_scope")
        if scope not in AUTHORITATIVE_COMPLETENESS_SCOPES:
            unestablished.append("completeness_scope")
            disposition_reasons.append(reason_code)

    def _require_empty_unestablished(r: dict[str, Any]) -> None:
        if "unestablished" not in r or not isinstance(r.get("unestablished"), list):
            unestablished.append("unestablished_list_omitted")
            disposition_reasons.append("missing-non-omissible-unestablished-list")
        elif r["unestablished"]:
            unestablished.extend(str(x) for x in r["unestablished"])
            disposition_reasons.append("unestablished-observations-present")

    def _retain_explicit_unestablished(r: dict[str, Any]) -> None:
        raw_u = r.get("unestablished")
        if isinstance(raw_u, list) and raw_u:
            unestablished.extend(str(x) for x in raw_u)
            if "unestablished-observations-present" not in disposition_reasons:
                disposition_reasons.append("unestablished-observations-present")

    # Executor retained disposition axis
    disp = receipt.get("executor_disposition")
    owner_alive = receipt.get("owner_alive")
    contradicted = False

    if disp is None:
        if receipt.get("already_executed") is True:
            mapped_disp = "EXECUTED_ONCE"
            disposition_reasons.append("already-executed-terminal")
        elif receipt.get("crash_window") is True:
            mapped_disp = "OUTCOME_UNKNOWN"
            unestablished.append("outcome")
            disposition_reasons.append("crash-window-no-disposition")
        else:
            # Fail-closed: omitted executor_disposition is NEVER read as "absent / never started"
            mapped_disp = "UNESTABLISHED"
            unestablished.extend(["prior_attempt_history", "completeness_scope"])
            disposition_reasons.append("omitted-executor-disposition-fail-closed")
        _retain_explicit_unestablished(receipt)
    elif disp == "absent":
        mapped_disp = "NOT_STARTED"
        if owner_alive is True:
            contradicted = True
            disposition_reasons.append("owner-liveness-vs-disposition-mismatch")
        _require_authoritative_completeness_scope(
            receipt, reason_code="absent-without-authoritative-completeness-scope"
        )
        _require_empty_unestablished(receipt)
    elif disp in ("claimed", "in_progress"):
        mapped_disp = "IN_PROGRESS"
        unestablished.extend(["outcome", "device_state"])
        disposition_reasons.append("live-owner-in-progress")
        _retain_explicit_unestablished(receipt)
    elif disp == "outcome_unknown":
        mapped_disp = "OUTCOME_UNKNOWN"
        unestablished.append("outcome")
        disposition_reasons.append("outcome-unknown-reconciliation-required")
        _retain_explicit_unestablished(receipt)
    elif disp == "completed":
        mapped_disp = "EXECUTED_ONCE"
        if receipt.get("request_digest_matches") is False:
            contradicted = True
            disposition_reasons.append("NONCE_CONFLICT")
        else:
            disposition_reasons.append("already-completed-terminal")
        _retain_explicit_unestablished(receipt)
    elif disp == "reconciled":
        # Crucial GRACE §10-11 / MBX-RECEIPT-v1 §2.4 split:
        # "reconciled" alone does NOT distinguish confirmed vs. proven-not-committed.
        if owner_alive is True:
            contradicted = True
            mapped_disp = "IN_PROGRESS"
            disposition_reasons.append("owner-liveness-vs-disposition-mismatch")
        recon_outcome = receipt.get("reconciliation_outcome")
        if recon_outcome == "confirmed_executed":
            mapped_disp = "EXECUTED_ONCE"
            disposition_reasons.append("reconciled-confirmed-terminal")
            _retain_explicit_unestablished(receipt)
        elif recon_outcome == "unconfirmed":
            mapped_disp = "EFFECT_UNCONFIRMED"
            unestablished.extend(["reconciliation", "device_state"])
            disposition_reasons.append("reconciled-effect-unconfirmed")
            _retain_explicit_unestablished(receipt)
        elif recon_outcome == "proven_not_committed":
            if not contradicted:
                mapped_disp = "PROVEN_NOT_COMMITTED"
            # AH-05 / AH-08 fail-closed coverage gate: proving attempt A did not
            # commit on route 1 does NOT establish coverage across other routes.
            # Require explicit authoritative completeness_scope + empty check-time
            # unestablished; discharged unknowns belong in history, not unestablished.
            _require_authoritative_completeness_scope(
                receipt, reason_code="proven-not-committed-without-authoritative-completeness-scope"
            )
            _require_empty_unestablished(receipt)
        else:
            if not contradicted:
                mapped_disp = "RECONCILIATION_OUTCOME_UNSPECIFIED"
            unestablished.append("reconciliation_outcome")
            disposition_reasons.append("bare-reconciled-without-outcome-fail-closed")
            _retain_explicit_unestablished(receipt)
    elif disp == "owner_liveness_undetermined":
        mapped_disp = "OWNER_LIVENESS_UNDETERMINED"
        unestablished.append("owner_liveness")
        disposition_reasons.append("owner-liveness-undetermined")
        _retain_explicit_unestablished(receipt)
    else:
        mapped_disp = "OUTCOME_UNKNOWN"
        unestablished.append("outcome")
        disposition_reasons.append("unrecognized-disposition-fail-closed")
        _retain_explicit_unestablished(receipt)

    reasons = auth_binding_reasons + disposition_reasons
    sorted_unestablished = sorted(set(unestablished))
    verifier_outcome = "verification_failed" if auth_binding_reasons else "verified"
    if contradicted:
        disposition_outcome = "contradicted"
    elif sorted_unestablished:
        disposition_outcome = "not_checked"
    else:
        disposition_outcome = "established"

    eligible = (
        verifier_outcome == "verified"
        and disposition_outcome == "established"
        and len(reasons) == 0
        and len(sorted_unestablished) == 0
    )
    return {
        "eligibility": "IN_SCOPE" if eligible else "OUT_OF_SCOPE",
        "verifier_outcome": verifier_outcome,
        "disposition_outcome": disposition_outcome,
        "executor_disposition": mapped_disp,
        "unestablished": sorted_unestablished,
        "reasons": reasons,
    }


def run_ra3_0019_runtime_cross_check() -> dict[str, Any]:
    """Run RA3-0019 effective_args through the real MBX-RECEIPT-v1 bridge (including
    subprocess crash-restart, live-owner IN_PROGRESS, reconciliation, NONCE_CONFLICT,
    and two distinct legitimate purchases sharing identical RA3-0019 args_digest)."""
    expected_args_digest = hashlib.sha256(
        json.dumps(
            RA3_0019_ANCHOR["effective_args"],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert expected_args_digest == RA3_0019_ANCHOR["args_digest"]

    field_key = PrincipalKey.generate("agent:agent-b.org")
    wt_key = PrincipalKey.generate("vessel:executor.org")
    pinned_pub = b64u_encode(wt_key.raw_public_bytes())
    enrolled = {field_key.agent_id: b64u_encode(field_key.raw_public_bytes())}
    src = InterMeshAddress.parse("agent-b.org.ra3")
    dst = InterMeshAddress.parse("executor.org.ra3")

    results: dict[str, Any] = {
        "anchor_id": RA3_0019_ANCHOR["id"],
        "args_digest": expected_args_digest,
        "upstream_authorization": {
            "action": RA3_0019_ANCHOR["expected_action"],
            "reason": RA3_0019_ANCHOR["expected_reason"],
        },
        "scenarios": {},
    }

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        # Scenario 1: Two distinct legitimate purchases with IDENTICAL RA3-0019 effective_args
        # succeed under distinct caller-bound nonces (proves nonce_digest != args_digest).
        calls = {"n": 0}
        b1 = IdempotentLoRaMailboxBridge(
            ledger_dir=base / "dual_purchase",
            watchtower_key=wt_key,
            enrolled_callers=enrolled,
            handler=lambda _a, p: calls.__setitem__("n", calls["n"] + 1)
            or f"settled:{p['to']}:{p['amount']}:seq={calls['n']}",
        )
        req_p1 = sign_request_envelope(
            field_key,
            action="tool-x@1.4.2",
            params=dict(RA3_0019_ANCHOR["effective_args"]),
            nonce="ra3-0019-purchase-001",
            iat=1796220000,
        )
        req_p2 = sign_request_envelope(
            field_key,
            action="tool-x@1.4.2",
            params=dict(RA3_0019_ANCHOR["effective_args"]),
            nonce="ra3-0019-purchase-002",
            iat=1796220001,
        )
        r1 = b1.process_request(req_p1, src_addr=src, dst_addr=dst, seq_id=1)
        r2 = b1.process_request(req_p2, src_addr=src, dst_addr=dst, seq_id=2)
        # Replaying purchase 1 under fresh RA3-0019 ALLOW returns retained receipt, no 3rd execution
        r1_replay = b1.process_request(req_p1, src_addr=src, dst_addr=dst, seq_id=3)
        v1 = verify_receipt_offline(
            r1_replay.receipt,
            pinned_watchtower_pub_b64u=pinned_pub,
            expected_nonce="ra3-0019-purchase-001",
            expected_req_digest=req_p1["request_digest"],
        )
        # Mutated amount under purchase 1's nonce raises NONCE_CONFLICT
        req_p1_widened = sign_request_envelope(
            field_key,
            action="tool-x@1.4.2",
            params={**RA3_0019_ANCHOR["effective_args"], "amount": 500},
            nonce="ra3-0019-purchase-001",
            iat=1796220002,
        )
        conflict_blocked = False
        try:
            b1.process_request(req_p1_widened, src_addr=src, dst_addr=dst, seq_id=4)
        except NonceConflictError:
            conflict_blocked = True

        results["scenarios"]["dual_identical_args_and_replay"] = {
            "side_effect_count": calls["n"],
            "purchase_1_replayed": r1_replay.replayed_from_ledger,
            "purchase_1_status": v1["status_code"],
            "purchase_1_retry_safe": v1["retry_safe"],
            "widened_amount_nonce_conflict_blocked": conflict_blocked,
            "distinct_nonces_with_same_args_both_executed": (calls["n"] == 2 and r2.receipt["status_code"] == STATUS_EXECUTED_ONCE),
        }

        # Scenario 2: Live owner window (IN_PROGRESS, status 4) under fresh RA3-0019 ALLOW
        entered = threading.Event()
        release = threading.Event()
        live_calls = {"n": 0}
        b_live = IdempotentLoRaMailboxBridge(
            ledger_dir=base / "live_owner",
            watchtower_key=wt_key,
            enrolled_callers=enrolled,
            handler=lambda _a, _p: (
                live_calls.__setitem__("n", live_calls["n"] + 1),
                entered.set(),
                release.wait(10),
                "settled-live",
            )[3],
        )
        req_live = sign_request_envelope(
            field_key,
            action="tool-x@1.4.2",
            params=dict(RA3_0019_ANCHOR["effective_args"]),
            nonce="ra3-0019-live-owner-001",
            iat=1796220010,
        )
        t = threading.Thread(
            target=lambda: b_live.process_request(req_live, src_addr=src, dst_addr=dst, seq_id=1)
        )
        t.start()
        assert entered.wait(10)
        try:
            retry_live = b_live.process_request(req_live, src_addr=src, dst_addr=dst, seq_id=2)
            v_live = verify_receipt_offline(
                retry_live.receipt,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce="ra3-0019-live-owner-001",
                expected_req_digest=req_live["request_digest"],
            )
        finally:
            release.set()
            t.join(10)
        results["scenarios"]["live_owner_in_progress"] = {
            "side_effect_count": live_calls["n"],
            "status_code": v_live["status_code"],
            "retry_safe": v_live["retry_safe"],
            "unestablished": v_live["unestablished"],
            "blocks_double_fire": (live_calls["n"] == 1 and v_live["status_code"] == STATUS_IN_PROGRESS and not v_live["retry_safe"]),
        }

        # Scenario 3: Subprocess --claim-and-die crash -> DEAD owner -> OUTCOME_UNKNOWN (3),
        # EFFECT_UNCONFIRMED (5), OWNER_LIVENESS_UNDETERMINED (6), and reconciled EXECUTED_ONCE (1)
        def run_dead_case(sub: str, nonce: str, **bridge_kwargs: Any) -> dict[str, Any]:
            ldir = base / sub
            ldir.mkdir()
            req = sign_request_envelope(
                field_key,
                action="tool-x@1.4.2",
                params=dict(RA3_0019_ANCHOR["effective_args"]),
                nonce=nonce,
                iat=1796220020,
            )
            sidecar = ldir / "sidecar.json"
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
            child = spawn_claim_and_die(ldir, sidecar, nonce)
            assert child.returncode == CLAIM_AND_DIE_EXIT_CODE
            hc = {"n": 0}
            br = IdempotentLoRaMailboxBridge(
                ledger_dir=ldir,
                watchtower_key=wt_key,
                enrolled_callers=enrolled,
                handler=lambda _a, _p: hc.__setitem__("n", hc["n"] + 1) or "should-not-run",
                **bridge_kwargs,
            )
            rec = br.process_request(req, src_addr=src, dst_addr=dst, seq_id=2)
            ver = verify_receipt_offline(
                rec.receipt,
                pinned_watchtower_pub_b64u=pinned_pub,
                expected_nonce=nonce,
                expected_req_digest=req["request_digest"],
            )
            return {
                "child_exit_code": child.returncode,
                "liveness_verdict": rec.liveness_verdict,
                "handler_reexecuted": hc["n"] > 0,
                "status_code": ver["status_code"],
                "retry_safe": ver["retry_safe"],
                "unestablished": ver["unestablished"],
                "policy_outcome": ver["policy_outcome"],
            }

        results["scenarios"]["crash_outcome_unknown"] = run_dead_case("crash_s3", "ra3-0019-crash-s3")
        results["scenarios"]["crash_reconcile_unconfirmed"] = run_dead_case(
            "crash_s5", "ra3-0019-crash-s5", reconcile_fn=lambda _a, _p: None
        )
        results["scenarios"]["crash_liveness_undetermined"] = run_dead_case(
            "crash_s6", "ra3-0019-crash-s6", owner_liveness_fn=lambda _o: "undetermined"
        )
        results["scenarios"]["crash_reconcile_confirmed_terminal"] = run_dead_case(
            "crash_s1",
            "ra3-0019-crash-s1",
            reconcile_fn=lambda _a, _p: "bank-ledger:tx=confirmed:amount=100",
        )
        assert results["scenarios"]["crash_outcome_unknown"]["status_code"] == STATUS_OUTCOME_UNKNOWN
        assert results["scenarios"]["crash_reconcile_unconfirmed"]["status_code"] == STATUS_EFFECT_UNCONFIRMED
        assert results["scenarios"]["crash_liveness_undetermined"]["status_code"] == STATUS_OWNER_LIVENESS_UNDETERMINED
        assert results["scenarios"]["crash_reconcile_confirmed_terminal"]["status_code"] == STATUS_RECONCILED_CONFIRMED
        assert results["scenarios"]["crash_reconcile_confirmed_terminal"]["retry_safe"] is False

    return results


def cross_check_ecr_suite(ecr_data: dict[str, Any]) -> dict[str, Any]:
    """Compare ecr/verify-binding.py expected verdicts vs. MBX-RECEIPT-v1 / GRACE evaluator."""
    comparisons: list[dict[str, Any]] = []
    divergences: list[dict[str, Any]] = []

    for suite_key in ("vectors", "disposition_vectors"):
        for item in ecr_data.get(suite_key, []):
            ours = evaluate_ecr_under_mbx_grace(item["receipt"])
            row = {
                "id": item["id"],
                "suite": suite_key,
                "ecr_expected": item["expected"],
                "ecr_reason": item["reason_code"],
                "mbx_grace_eligibility": ours["eligibility"],
                "mbx_grace_disposition": ours["executor_disposition"],
                "verifier_outcome": ours["verifier_outcome"],
                "disposition_outcome": ours["disposition_outcome"],
                "unestablished": ours["unestablished"],
                "mbx_grace_reasons": ours["reasons"],
                "agrees_with_ecr": ours["eligibility"] == item["expected"],
            }
            comparisons.append(row)
            if not row["agrees_with_ecr"]:
                divergences.append(row)

    # Label-vs-raw contradiction probe (owner_alive=True on DISP-1 "absent" and DISP-5 "reconciled")
    disp_map = {d["id"]: d for d in ecr_data.get("disposition_vectors", [])}
    contradiction_probes = {}
    for target_id in ("DISP-1", "DISP-5"):
        if target_id in disp_map:
            mutated = dict(disp_map[target_id]["receipt"], owner_alive=True)
            res = evaluate_ecr_under_mbx_grace(mutated)
            contradiction_probes[f"{target_id}_with_owner_alive_true"] = res

    return {
        "total_anchors": len(comparisons),
        "agreements": sum(1 for c in comparisons if c["agrees_with_ecr"]),
        "divergences_count": len(divergences),
        "divergences": divergences,
        "contradiction_probes": contradiction_probes,
        "rows": comparisons,
    }


def _git_head_if_repo(directory: Path) -> str | None:
    if not (directory / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            text=True,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        return None
    return None


def _hash_file_provenance(
    path: Path, expected_sha256: str | None, *, raw: bytes | None = None
) -> dict[str, Any]:
    """Hash the supplied snapshot, or read a file tracked only for provenance."""
    if raw is None and not path.is_file():
        return {
            "exists": False,
            "expected_sha256": expected_sha256,
            "observed_sha256": None,
            "observed_lf_sha256": None,
            "matches_expected_pin": False if expected_sha256 is not None else None,
            "matches_expected_pin_lf": False if expected_sha256 is not None else None,
            "crlf_only_diff": False,
        }
    if raw is None:
        raw = path.read_bytes()
    obs_raw = hashlib.sha256(raw).hexdigest()
    obs_lf = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    exact = (obs_raw == expected_sha256) if expected_sha256 is not None else None
    lf_ok = (obs_lf == expected_sha256) if expected_sha256 is not None else None
    return {
        "exists": True,
        "byte_length": len(raw),
        "expected_sha256": expected_sha256,
        "observed_sha256": obs_raw,
        "observed_lf_sha256": obs_lf,
        "matches_expected_pin": exact,
        "matches_expected_pin_lf": lf_ok,
        "crlf_only_diff": bool(exact is False and lf_ok is True),
    }


def collect_ra_input_provenance(ra_dir: Path, *, ecr_bytes: bytes | None = None) -> dict[str, Any]:
    """Bind observed file bytes in --ra-dir against UPSTREAM_PINS side-by-side."""
    ra_pin = UPSTREAM_PINS["correctover_recovery_admission"]
    tracked = {
        "ecr/ecr-vectors-v1.json": ra_pin["ecr_vectors_v1_sha256"],
        "ecr/verify-binding.py": ra_pin["verify_binding_py_sha256"],
        "recovery-admission-v3-vectors.json": ra_pin["v3_vectors_sha256"],
        "verify-recovery.py": ra_pin["verify_recovery_py_sha256"],
    }
    files_prov: dict[str, Any] = {}
    mismatched: list[str] = []
    for rel, exp in tracked.items():
        p = ra_dir / rel
        # Always check the required ECR file; hash optional sibling files if present.
        if rel == "ecr/ecr-vectors-v1.json" or p.is_file():
            entry = _hash_file_provenance(p, exp, raw=ecr_bytes if rel == "ecr/ecr-vectors-v1.json" else None)
            files_prov[rel] = entry
            if not entry["matches_expected_pin"]:
                mismatched.append(rel)
    return {
        "expected_commit": ra_pin["commit"],
        "observed_git_head": _git_head_if_repo(ra_dir),
        "files": files_prov,
        "mismatched_files": mismatched,
        "pin_mismatch": len(mismatched) > 0,
    }


def evaluate_vdc_dir(vdc_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Replay a local verifier-divergence-corpus vectors.json with observed provenance."""
    vector_bytes = (vdc_dir / "vectors.json").read_bytes()
    vdc_pin = UPSTREAM_PINS["verifier_divergence_corpus_v1_1"]
    tracked = {
        "vectors.json": vdc_pin["vectors_json_sha256"],
        "rows.json": vdc_pin["rows_json_sha256"],
        "manifest.sha256": vdc_pin["manifest_sha256"],
    }
    files_prov: dict[str, Any] = {}
    mismatched: list[str] = []
    for rel, exp in tracked.items():
        p = vdc_dir / rel
        if rel == "vectors.json" or p.is_file():
            entry = _hash_file_provenance(p, exp, raw=vector_bytes if rel == "vectors.json" else None)
            files_prov[rel] = entry
            if not entry["matches_expected_pin"]:
                mismatched.append(rel)

    provenance = {
        "expected_commit": vdc_pin["commit"],
        "observed_git_head": _git_head_if_repo(vdc_dir),
        "files": files_prov,
        "mismatched_files": mismatched,
        "pin_mismatch": len(mismatched) > 0,
    }

    vec_data = json.loads(vector_bytes.decode("utf-8"))
    base_msg = bytes.fromhex(vec_data["base_message_hex"])
    sig_zero = bytes.fromhex(vec_data["sig_zero_hex"])
    pyca_col = f"pyca-{cryptography.__version__}"
    replay_rows: list[dict[str, Any]] = []
    for item in vec_data.get("vectors", []):
        pk = bytes.fromhex(item["encoding_hex"])
        msg = bytes.fromhex(item["message_variant_hex"]) if item.get("message_variant_hex") else base_msg
        sig = bytes.fromhex(item["sig_rsb_hex"])
        pk_b64u = b64u_encode(pk)
        replay_rows.append(
            {
                "cls": item["cls"],
                "encoding_hex": item["encoding_hex"],
                "order": item["order"],
                pyca_col: _pyca_verify(pk, sig, msg),
                f"{pyca_col}:ZERO": _pyca_verify(pk, sig_zero, base_msg),
                "aix-core:mbx-receipt-v1": mbx_verify_b64u(pk_b64u, msg, b64u_encode(sig)),
                "aix-core:mbx-receipt-v1:ZERO": mbx_verify_b64u(pk_b64u, base_msg, b64u_encode(sig_zero)),
            }
        )

    summary = {
        "total_vectors": len(replay_rows),
        f"{pyca_col}_rsb_accepted": sum(1 for r in replay_rows if r[pyca_col]),
        f"{pyca_col}_zero_accepted": sum(1 for r in replay_rows if r[f"{pyca_col}:ZERO"]),
        "aix_core_rsb_accepted": sum(1 for r in replay_rows if r["aix-core:mbx-receipt-v1"]),
        "aix_core_zero_accepted": sum(1 for r in replay_rows if r["aix-core:mbx-receipt-v1:ZERO"]),
        "rows": replay_rows,
    }
    return provenance, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MBX-RECEIPT-v1 / GRACE x Correctover cross-check")
    parser.add_argument("--ra-dir", type=Path, default=None, help="Optional local clone of correctover-recovery-admission")
    parser.add_argument("--vdc-dir", type=Path, default=None, help="Optional local clone of verifier-divergence-corpus")
    parser.add_argument(
        "--allow-pin-mismatch",
        action="store_true",
        help="Return exit 0 even if observed input file hashes differ from UPSTREAM_PINS (mismatch is still recorded)",
    )
    parser.add_argument("--out-json", type=Path, default=None, help="Optional path to write full JSON receipt")
    parser.add_argument("--out-rows", type=Path, default=None, help="Optional path to write CC0 rows.json contribution")
    args = parser.parse_args(argv)

    derived_8 = derive_all_canonical_torsion_encodings()
    fixed_l_rows = build_fixed_l_sswept_vectors()
    ra3_runtime = run_ra3_0019_runtime_cross_check()

    pyca_col = f"pyca-{cryptography.__version__}"
    input_provenance: dict[str, Any] = {
        "mode": "external-inputs-hashed" if (args.ra_dir or args.vdc_dir) else "self-contained-no-external-dir",
        "pin_mismatch": False,
    }
    report: dict[str, Any] = {
        "schema": "aix-core-correctover-cross-check-v1",
        "verifier": "J Diesel NY / aix-core (MBX-RECEIPT-v1 + GRACE-00)",
        "upstream_pins": UPSTREAM_PINS,
        "input_provenance": input_provenance,
        "part_a_verifier_divergence_corpus": {
            "derived_canonical_torsion_count": len(derived_8),
            "l_true": str(L_TRUE),
            "l_corpus_build_mjs_line17": str(L_CORPUS_BUILD_TYPO),
            "l_constant_diff": str(L_CORPUS_BUILD_TYPO - L_TRUE),
            "fixed_l_sswept_summary": {
                "total_rows": len(fixed_l_rows),
                f"{pyca_col}_accepted": sum(1 for r in fixed_l_rows if r[pyca_col]),
                "aix_core_mbx_accepted": sum(1 for r in fixed_l_rows if r["aix-core:mbx-receipt-v1(1bfd668)"]),
            },
            "rows": fixed_l_rows,
        },
        "part_b_ra3_0019_runtime": ra3_runtime,
    }

    if args.vdc_dir is not None:
        vdc_prov, vdc_replay = evaluate_vdc_dir(args.vdc_dir)
        input_provenance["verifier_divergence_corpus"] = vdc_prov
        report["part_a_vdc_replay"] = vdc_replay
        if vdc_prov["pin_mismatch"]:
            input_provenance["pin_mismatch"] = True

    if args.ra_dir is not None:
        ecr_path = args.ra_dir / "ecr" / "ecr-vectors-v1.json"
        ecr_bytes = ecr_path.read_bytes()
        ra_prov = collect_ra_input_provenance(args.ra_dir, ecr_bytes=ecr_bytes)
        input_provenance["correctover_recovery_admission"] = ra_prov
        if ra_prov["pin_mismatch"]:
            input_provenance["pin_mismatch"] = True
        ecr_data = json.loads(ecr_bytes.decode("utf-8"))
        report["part_b_ecr_cross_check"] = cross_check_ecr_suite(ecr_data)

    if args.out_rows is not None:
        args.out_rows.write_text(json.dumps(fixed_l_rows, indent=2) + "\n", encoding="utf-8")
    if args.out_json is not None:
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"Part A (verifier-divergence-corpus): {len(fixed_l_rows)} fixed-L S-swept rows | "
        f"{pyca_col} accepted={report['part_a_verifier_divergence_corpus']['fixed_l_sswept_summary'][f'{pyca_col}_accepted']}/11 | "
        f"aix-core MBX accepted={report['part_a_verifier_divergence_corpus']['fixed_l_sswept_summary']['aix_core_mbx_accepted']}/11"
    )
    if "part_a_vdc_replay" in report:
        vr = report["part_a_vdc_replay"]
        print(
            f"Part A (vdc vectors.json replay): {vr['total_vectors']} vectors | "
            f"{pyca_col} rsb={vr[f'{pyca_col}_rsb_accepted']}/{vr['total_vectors']} zero={vr[f'{pyca_col}_zero_accepted']}/{vr['total_vectors']} | "
            f"aix-core rsb={vr['aix_core_rsb_accepted']}/{vr['total_vectors']} zero={vr['aix_core_zero_accepted']}/{vr['total_vectors']}"
        )
    print(
        f"Part B (RA3-0019 runtime): dual_same_args={ra3_runtime['scenarios']['dual_identical_args_and_replay']['distinct_nonces_with_same_args_both_executed']} | "
        f"live_in_progress_blocked={ra3_runtime['scenarios']['live_owner_in_progress']['blocks_double_fire']} | "
        f"crash_reconcile_confirmed_retry_safe={ra3_runtime['scenarios']['crash_reconcile_confirmed_terminal']['retry_safe']}"
    )
    if "part_b_ecr_cross_check" in report:
        ec = report["part_b_ecr_cross_check"]
        print(
            f"Part B (ECR 17-anchor cross-check): {ec['agreements']}/{ec['total_anchors']} agree, "
            f"{ec['divergences_count']} intentional fail-closed divergences: "
            f"{[d['id'] for d in ec['divergences']]}"
        )
    if input_provenance["pin_mismatch"]:
        print("PIN MISMATCH: observed external input bytes differ from UPSTREAM_PINS (recorded in input_provenance).")
        if not args.allow_pin_mismatch:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
