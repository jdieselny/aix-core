#!/usr/bin/env python3
"""scripts/agentproto_lora_idempotent_demo.py

Reference harness for draft-kintzele-agentproto-lora-idempotent-mailbox-01.

Air-gapped lost-receipt retransmission and ownership-fenced pre-execution
claims over 915 MHz LoRa (<=200-byte MTU) for the IETF agentproto Working Group.

Python 3.10+ stdlib + `cryptography` only.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import IntFlag
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Mapping

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

PROTOCOL_VERSION = 0x1
HEADER_FORMAT = "!BBHIII"
HEADER_SIZE_BYTES = 16
MTU_MAX_BYTES = 200
MAX_PAYLOAD_BYTES = MTU_MAX_BYTES - HEADER_SIZE_BYTES  # 184 bytes

RECEIPT_SCHEMA_VERSION = "MBX-RECEIPT-v1"
COMPACT_WIRE_MAGIC = b"MB1"
REVOCATION_WIRE_MAGIC = b"MR1"
REVOCATION_FLAG_PERMANENT = 0x01
REVOCATION_REASON_KEY_COMPROMISED = 1
REVOCATION_REASON_DEVICE_LOST_OR_STOLEN = 2
REVOCATION_REASON_DECOMMISSIONED = 3
RECOGNIZED_REVOCATION_REASONS = frozenset(
    {
        REVOCATION_REASON_KEY_COMPROMISED,
        REVOCATION_REASON_DEVICE_LOST_OR_STOLEN,
        REVOCATION_REASON_DECOMMISSIONED,
    }
)

STATUS_EXECUTED_ONCE = 1
STATUS_REFUSED = 2  # RESERVED. Defined, never emitted.
STATUS_OUTCOME_UNKNOWN = 3
STATUS_IN_PROGRESS = 4
STATUS_EFFECT_UNCONFIRMED = 5
STATUS_OWNER_LIVENESS_UNDETERMINED = 6
STATUS_RECONCILED_CONFIRMED = 7

RECOGNIZED_STATUS_CODES = frozenset(
    {
        STATUS_EXECUTED_ONCE,
        STATUS_REFUSED,
        STATUS_OUTCOME_UNKNOWN,
        STATUS_IN_PROGRESS,
        STATUS_EFFECT_UNCONFIRMED,
        STATUS_OWNER_LIVENESS_UNDETERMINED,
        STATUS_RECONCILED_CONFIRMED,
    }
)
RETRY_SAFE_STATUSES = frozenset({STATUS_REFUSED})

UNESTABLISHED_OWNER_LIVENESS = "owner_liveness"
UNESTABLISHED_DEVICE_STATE = "device_state"
UNESTABLISHED_OUTCOME = "outcome"
UNESTABLISHED_RECEIPT_RETAINED = "receipt_retained"
UNESTABLISHED_RECONCILIATION = "reconciliation"
UNESTABLISHED_EXECUTION_CARDINALITY = "execution_cardinality"
UNESTABLISHED_VOCABULARY = (
    UNESTABLISHED_OWNER_LIVENESS,
    UNESTABLISHED_DEVICE_STATE,
    UNESTABLISHED_OUTCOME,
    UNESTABLISHED_RECEIPT_RETAINED,
    UNESTABLISHED_RECONCILIATION,
    UNESTABLISHED_EXECUTION_CARDINALITY,
)
UNESTABLISHED_VOCABULARY_SET = frozenset(UNESTABLISHED_VOCABULARY)

REQUIRED_UNESTABLISHED_BY_STATUS: dict[int, frozenset[str]] = {
    STATUS_EXECUTED_ONCE: frozenset(),
    STATUS_REFUSED: frozenset(),
    STATUS_OUTCOME_UNKNOWN: frozenset({UNESTABLISHED_OUTCOME}),
    STATUS_IN_PROGRESS: frozenset({UNESTABLISHED_OUTCOME, UNESTABLISHED_DEVICE_STATE}),
    STATUS_EFFECT_UNCONFIRMED: frozenset({UNESTABLISHED_RECONCILIATION, UNESTABLISHED_DEVICE_STATE}),
    STATUS_OWNER_LIVENESS_UNDETERMINED: frozenset({UNESTABLISHED_OWNER_LIVENESS}),
    STATUS_RECONCILED_CONFIRMED: frozenset({UNESTABLISHED_EXECUTION_CARDINALITY}),
}

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_RFC3339_UTC_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$")

RESULT_TEXT_IN_PROGRESS = ""
RESULT_TEXT_OUTCOME_UNKNOWN = "indeterminate"
RESULT_TEXT_EFFECT_UNCONFIRMED = "effect unconfirmed"
RESULT_TEXT_OWNER_LIVENESS_UNDETERMINED = "owner liveness undetermined"

POLICY_ACCEPTED_EXECUTED_ONCE = "ACCEPTED_EXECUTED_ONCE"
POLICY_RECONCILED_AFTER_RESTART = "RECONCILED_AFTER_RESTART"
POLICY_OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
POLICY_IN_PROGRESS = "IN_PROGRESS"
POLICY_EFFECT_UNCONFIRMED = "EFFECT_UNCONFIRMED"
POLICY_OWNER_LIVENESS_UNDETERMINED = "OWNER_LIVENESS_UNDETERMINED"

TERMINAL_LEDGER_STATES = frozenset(
    {
        "COMPLETED",
        "RECONCILED_CONFIRMED",
        "OUTCOME_UNKNOWN",
        "EFFECT_UNCONFIRMED",
        "OWNER_LIVENESS_UNDETERMINED",
    }
)

LIVENESS_LIVE = "live"
LIVENESS_DEAD = "dead"
LIVENESS_UNDETERMINED = "undetermined"
LIVENESS_VERDICTS = frozenset({LIVENESS_LIVE, LIVENESS_DEAD, LIVENESS_UNDETERMINED})

CLAIM_AND_DIE_EXIT_CODE = 86
GARDEN_RESULT_TEXT = "Garden: Night Tent 68F VPD 1.05 | Fan A1=ON Flood A7=09:00,17:00"
FIXED_DEMO_EPOCH = 1795453200

CANONICAL_SEPARATORS = (",", ":")

# RFC 8032 §8.8 torsion denylist & field prime / group order
# Covers all 8 canonical encodings of the 8-torsion subgroup PLUS the 2
# non-canonical RFC 8032 §5.1.3 sign-bit-set x=0 encodings (0100..0080,
# ecff..ffff; Prokura TPV-004 / verifier-divergence-corpus @ a308d84d35).
_ED25519_P = 2**255 - 19
_ED25519_ORDER = 2**252 + 27742317777372353535851937790883648493
_SMALL_ORDER_ENCODINGS = frozenset(
    bytes.fromhex(h)
    for h in (
        "0000000000000000000000000000000000000000000000000000000000000000",
        "0000000000000000000000000000000000000000000000000000000000000080",
        "0100000000000000000000000000000000000000000000000000000000000000",
        "0100000000000000000000000000000000000000000000000000000000000080",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa",
        "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
        "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
    )
)


class NonceConflictError(ValueError):
    """Raised when a retransmission reuses a nonce with a different request digest."""


class OfflineVerificationError(ValueError):
    """Raised when an offline client cannot cryptographically verify a receipt."""


class LedgerCorruptionError(OfflineVerificationError):
    """Raised when an existing ledger record is empty, truncated, or unreadable."""


class ExecutionAuthorizationError(PermissionError):
    """Raised pre-invocation when a fresh execution request lacks authorization."""


class RetrievalAuthorizationError(PermissionError):
    """Raised when outcome-receipt retrieval is denied.

    Per B1 outcome-check separation, this denial applies strictly to the
    retrieval request and MUST NOT be interpreted as proof that the original
    operation failed or never executed.
    """


class FrameFlags(IntFlag):
    ACK = 0x0
    DISCOVER = 0x1
    ROUTE_HIT = 0x2
    UNKNOWN_NOTICE = 0x3
    DATA = 0x4
    STREAM = 0x8
    TIMEOUT_PENALTY = 0xF


def fnv1a_32(text: str) -> int:
    h = 0x811C9DC5
    for b in text.strip().lower().encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


@dataclass(frozen=True)
class InterMeshAddress:
    name: str
    system: str
    suffix: str

    @classmethod
    def parse(cls, raw: str) -> "InterMeshAddress":
        parts = [p.strip() for p in raw.strip().split(".")]
        if len(parts) != 3 or any(not p for p in parts):
            raise ValueError(f"Invalid InterMeshNet 3-part address '{raw}'")
        return cls(name=parts[0], system=parts[1], suffix=parts[2])

    @property
    def full(self) -> str:
        return f"{self.name}.{self.system}.{self.suffix}"

    @property
    def zone(self) -> str:
        return f"{self.system}.{self.suffix}"

    @property
    def origin_hash(self) -> int:
        return fnv1a_32(self.full)

    @property
    def zone_hash(self) -> int:
        return fnv1a_32(self.zone)


@dataclass
class InterMeshFrame:
    flags: FrameFlags
    ttl: int
    seq_id: int
    origin_hash: int
    src_zone_hash: int
    dst_zone_hash: int
    payload: bytes = b""
    version: int = PROTOCOL_VERSION

    def __post_init__(self) -> None:
        if len(self.payload) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"Payload ({len(self.payload)}B) exceeds {MAX_PAYLOAD_BYTES}B limit")

    def to_bytes(self) -> bytes:
        ver_flags = ((self.version & 0x0F) << 4) | (int(self.flags) & 0x0F)
        header = struct.pack(
            HEADER_FORMAT,
            ver_flags,
            self.ttl & 0xFF,
            self.seq_id & 0xFFFF,
            self.origin_hash & 0xFFFFFFFF,
            self.src_zone_hash & 0xFFFFFFFF,
            self.dst_zone_hash & 0xFFFFFFFF,
        )
        return header + self.payload


def is_small_order_encoding(raw: bytes) -> bool:
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 32:
        return True
    raw = bytes(raw)
    if raw in _SMALL_ORDER_ENCODINGS:
        return True
    # Defense-in-depth: also strip the sign bit so any x=0 sign-bit-set
    # encoding of a torsion y-coordinate is rejected identically.
    raw_nosign = raw[:31] + bytes([raw[31] & 0x7F])
    if raw_nosign in _SMALL_ORDER_ENCODINGS:
        return True
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    return y >= _ED25519_P


def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def b64u_decode(text: str) -> bytes:
    clean = text.strip()
    pad = "=" * ((4 - len(clean) % 4) % 4)
    return base64.urlsafe_b64decode(clean + pad)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise OfflineVerificationError(f"Duplicate JSON object key: {k!r}")
        obj[k] = v
    return obj


def loads_strict_json(text: str) -> Any:
    """Parse JSON rejecting duplicate object keys and NaN/Infinity constants."""
    def _bad_const(val: str) -> Any:
        raise OfflineVerificationError(f"Non-standard JSON constant not allowed: {val!r}")

    return json.loads(
        text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_bad_const,
    )


def _canonicalize_jcs(obj: Any) -> str:
    """RFC 8785 (JCS) canonical JSON serialization."""
    if obj is None:
        return "null"
    if isinstance(obj, bool):
        return "true" if obj else "false"
    if isinstance(obj, int):
        return str(obj)
    if isinstance(obj, float):
        if not (obj == obj) or obj in (float("inf"), float("-inf")):
            raise ValueError("Non-finite float not permitted in canonical JSON")
        if obj == 0.0:
            return "0"
        if obj.is_integer() and abs(obj) < 1e21:
            return str(int(obj))
        return json.dumps(obj, allow_nan=False)
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(_canonicalize_jcs(item) for item in obj) + "]"
    if isinstance(obj, Mapping):
        items = sorted(obj.items(), key=lambda kv: str(kv[0]).encode("utf-16-be"))
        parts = []
        for k, v in items:
            if not isinstance(k, str):
                raise TypeError(f"Canonical JSON object key must be str, got {type(k).__name__}")
            parts.append(json.dumps(k, ensure_ascii=False) + ":" + _canonicalize_jcs(v))
        return "{" + ",".join(parts) + "}"
    raise TypeError(f"Unsupported type for canonical JSON: {type(obj).__name__}")


def canonical_json(obj: Any) -> str:
    return _canonicalize_jcs(obj)


def compute_digest(data: str | bytes | Mapping[str, Any]) -> str:
    if isinstance(data, (dict, list)):
        raw = canonical_json(data).encode("utf-8")
    elif isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = data
    return hashlib.sha256(raw).hexdigest()


def nonce_digest(nonce: str) -> str:
    if not isinstance(nonce, str) or not nonce.strip():
        raise ValueError("nonce must be a non-empty string")
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def parse_linux_proc_stat_start_ticks(stat_text: str) -> int:
    """Field 22 of /proc/<pid>/stat. The comm field is parsed from the last ')'."""
    right = stat_text.rfind(")")
    if right < 0:
        raise ValueError("unparseable stat comm")
    fields = stat_text[right + 1 :].split()
    if len(fields) < 20:
        raise ValueError("unparseable stat fields")
    return int(fields[19])


def _linux_proc_state(stat_text: str) -> str:
    right = stat_text.rfind(")")
    if right < 0:
        raise ValueError("unparseable stat comm")
    fields = stat_text[right + 1 :].split()
    if not fields:
        raise ValueError("unparseable stat fields")
    return fields[0]


def _read_boot_id() -> str | None:
    try:
        if os.name == "nt":
            return _windows_boot_id()
        text = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        return text or None
    except Exception:
        return None


def _windows_boot_id() -> str:
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtQuerySystemInformation.argtypes = [
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    ]
    ntdll.NtQuerySystemInformation.restype = ctypes.c_long
    # SystemTimeOfDayInformation rejects a buffer larger than the OS structure.
    buf = ctypes.create_string_buffer(48)
    retlen = ctypes.c_ulong(0)
    status = ntdll.NtQuerySystemInformation(3, buf, 48, ctypes.byref(retlen))
    if status != 0:
        raise OSError(f"boot identifier unavailable ({status})")
    boot = int.from_bytes(buf.raw[:8], "little", signed=True)
    if boot == 0:
        raise OSError("boot identifier unavailable")
    return f"win-boot-{boot}"


def _inspect_pid(pid: int) -> tuple[str, int | None]:
    try:
        if os.name == "nt":
            return _inspect_pid_windows(pid)
        return _inspect_pid_posix(pid)
    except Exception:
        return LIVENESS_UNDETERMINED, None


def _inspect_pid_posix(pid: int) -> tuple[str, int | None]:
    stat_path = Path(f"/proc/{pid}/stat")
    try:
        text = stat_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return LIVENESS_DEAD, None
    except OSError:
        return LIVENESS_UNDETERMINED, None
    try:
        state = _linux_proc_state(text)
        if state in ("Z", "X"):
            return LIVENESS_DEAD, None
        return LIVENESS_LIVE, parse_linux_proc_stat_start_ticks(text)
    except (ValueError, OSError):
        return LIVENESS_UNDETERMINED, None


def _inspect_pid_windows(pid: int) -> tuple[str, int | None]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    kernel32.GetProcessTimes.restype = ctypes.c_int
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.GetExitCodeProcess.restype = ctypes.c_int
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p

    process_query = 0x1000
    still_active = 259
    handle = kernel32.OpenProcess(process_query, 0, pid)
    close_handle = True
    if not handle:
        err = ctypes.get_last_error()
        if err == 87:
            return LIVENESS_DEAD, None
        if pid == os.getpid():
            handle = kernel32.GetCurrentProcess()
            close_handle = False
        else:
            return LIVENESS_UNDETERMINED, None
    try:
        exit_code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return LIVENESS_UNDETERMINED, None
        if int(exit_code.value) != still_active:
            return LIVENESS_DEAD, None
        creation = ctypes.c_ulonglong()
        exit_t = ctypes.c_ulonglong()
        kernel_t = ctypes.c_ulonglong()
        user_t = ctypes.c_ulonglong()
        if not kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_t),
            ctypes.byref(kernel_t),
            ctypes.byref(user_t),
        ):
            return LIVENESS_UNDETERMINED, None
        return LIVENESS_LIVE, int(creation.value)
    finally:
        if close_handle and handle:
            kernel32.CloseHandle(handle)


@dataclass(frozen=True)
class LivenessAssessment:
    verdict: str
    pid_reused: bool


def assess_owner_liveness(owner: Mapping[str, Any]) -> LivenessAssessment:
    try:
        if not isinstance(owner, Mapping):
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        boot = _read_boot_id()
        if not boot:
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        owner_boot = owner.get("boot_id")
        if not isinstance(owner_boot, str) or not owner_boot:
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        if owner_boot != boot:
            return LivenessAssessment(LIVENESS_DEAD, False)
        pid = owner.get("pid")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        presence, ticks = _inspect_pid(pid)
        if presence == LIVENESS_UNDETERMINED:
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        if presence == LIVENESS_DEAD:
            return LivenessAssessment(LIVENESS_DEAD, False)
        owner_ticks = owner.get("start_ticks")
        if isinstance(owner_ticks, bool) or not isinstance(owner_ticks, int):
            return LivenessAssessment(LIVENESS_UNDETERMINED, False)
        if ticks is None or int(ticks) != int(owner_ticks):
            return LivenessAssessment(LIVENESS_DEAD, True)
        return LivenessAssessment(LIVENESS_LIVE, False)
    except Exception:
        return LivenessAssessment(LIVENESS_UNDETERMINED, False)


def probe_owner_liveness(owner: Mapping[str, Any]) -> str:
    return assess_owner_liveness(owner).verdict


def current_owner_identity(claimed_at_epoch: int) -> dict[str, Any]:
    pid = os.getpid()
    _presence, ticks = _inspect_pid(pid)
    owner: dict[str, Any] = {
        "host": socket.gethostname(),
        "boot_id": _read_boot_id() or "",
        "pid": pid,
        "claimed_at_epoch": int(claimed_at_epoch),
    }
    owner["start_ticks"] = ticks if isinstance(ticks, int) else None
    return owner


def export_private_b64u(key: PrincipalKey) -> str:
    if key.private_key is None:
        raise ValueError("private key is required")
    raw = key.private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return b64u_encode(raw)


def principal_from_private_b64u(agent_id: str, priv_b64u: str) -> PrincipalKey:
    raw = b64u_decode(priv_b64u)
    priv = ed25519.Ed25519PrivateKey.from_private_bytes(raw)
    return PrincipalKey(agent_id=agent_id, private_key=priv, public_key=priv.public_key())


@dataclass
class PrincipalKey:
    agent_id: str
    private_key: ed25519.Ed25519PrivateKey | None = None
    public_key: ed25519.Ed25519PublicKey | None = None

    @classmethod
    def generate(cls, agent_id: str) -> "PrincipalKey":
        priv = ed25519.Ed25519PrivateKey.generate()
        return cls(agent_id=agent_id, private_key=priv, public_key=priv.public_key())

    def raw_public_bytes(self) -> bytes:
        assert self.public_key is not None
        return self.public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )


def verify_b64u_signature(
    public_key_b64u: str,
    message: bytes | str | Mapping[str, Any],
    signature_b64u: str,
) -> bool:
    try:
        pub_raw = b64u_decode(public_key_b64u)
        if is_small_order_encoding(pub_raw):
            return False
        pub = ed25519.Ed25519PublicKey.from_public_bytes(pub_raw)
        sig_bytes = b64u_decode(signature_b64u)
        if len(sig_bytes) != 64 or is_small_order_encoding(sig_bytes[:32]):
            return False
        if int.from_bytes(sig_bytes[32:], "little") >= _ED25519_ORDER:
            return False
        if isinstance(message, (dict, list)):
            data = canonical_json(message).encode("utf-8")
        elif isinstance(message, str):
            data = message.encode("utf-8")
        else:
            data = message
        pub.verify(sig_bytes, data)
        return True
    except Exception:
        return False


def request_core_digest(caller_id: str, action: str, params: dict[str, Any], nonce: str) -> str:
    return compute_digest({"caller_id": caller_id, "action": action, "params": params, "nonce": nonce})


def sign_request_envelope(
    caller_key: PrincipalKey,
    *,
    action: str,
    params: dict[str, Any],
    nonce: str,
    iat: int | None = None,
) -> dict[str, Any]:
    ts = int(time.time()) if iat is None else int(iat)
    req_digest = request_core_digest(caller_key.agent_id, action, params, nonce)
    unsigned = {
        "v": 1,
        "caller_id": caller_key.agent_id,
        "action": action,
        "params": params,
        "nonce": nonce,
        "iat": ts,
        "request_digest": req_digest,
    }
    assert caller_key.private_key is not None
    sig_bytes = caller_key.private_key.sign(canonical_json(unsigned).encode("utf-8"))
    return {**unsigned, "sig_b64u": b64u_encode(sig_bytes)}


def pack_compact_wire_receipt(
    *,
    nonce_dig_hex: str,
    req_dig_hex: str,
    execution_seq: int,
    issued_at_epoch: int,
    status_code: int,
    result_text: str,
    watchtower_key: PrincipalKey,
) -> bytes:
    """Pack a signed MB1 receipt payload (45B fixed + <=68B text + 64B sig <= 177B)."""
    text_bytes = result_text.encode("utf-8")[:68]
    body = (
        COMPACT_WIRE_MAGIC
        + struct.pack("!BII", status_code & 0xFF, execution_seq & 0xFFFFFFFF, issued_at_epoch & 0xFFFFFFFF)
        + bytes.fromhex(nonce_dig_hex)[:16]
        + bytes.fromhex(req_dig_hex)[:16]
        + struct.pack("!B", len(text_bytes))
        + text_bytes
    )
    assert watchtower_key.private_key is not None
    sig = watchtower_key.private_key.sign(body)
    wire = body + sig
    assert len(wire) <= MAX_PAYLOAD_BYTES, f"Wire receipt {len(wire)}B > {MAX_PAYLOAD_BYTES}B"
    return wire


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_uint32(val: Any) -> bool:
    return _is_strict_int(val) and 0 <= val <= 0xFFFFFFFF


def _is_hex64(val: Any) -> bool:
    return isinstance(val, str) and bool(_HEX64_RE.match(val))


def parse_rfc3339_utc_epoch(text: Any) -> int:
    """Strictly parse RFC 3339 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ) to Unix epoch."""
    if not isinstance(text, str) or not _RFC3339_UTC_RE.match(text):
        raise OfflineVerificationError(
            f"MBX-RECEIPT-v1 schema error: invalid RFC 3339 UTC timestamp {text!r}"
        )
    try:
        dt = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise OfflineVerificationError(
            f"MBX-RECEIPT-v1 schema error: out-of-range RFC 3339 UTC timestamp {text!r}"
        ) from exc
    return int(dt.timestamp())


def validate_request_envelope_schema(envelope: Mapping[str, Any]) -> None:
    """Validate normative field types, bounds, and digest consistency for a signed request."""
    if not isinstance(envelope, Mapping):
        raise ValueError("Request envelope must be a JSON object")
    if not _is_strict_int(envelope.get("v")) or envelope.get("v") != 1:
        raise ValueError("Request envelope field 'v' must be integer 1")
    for field in ("caller_id", "action", "nonce", "sig_b64u"):
        val = envelope.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Request envelope field '{field}' must be a non-empty string")
        if len(val.encode("utf-8")) > 256:
            raise ValueError(f"Request envelope field '{field}' exceeds 256-byte UTF-8 bound")
    params = envelope.get("params")
    if not isinstance(params, Mapping):
        raise ValueError("Request envelope field 'params' must be a JSON object")
    if not _is_uint32(envelope.get("iat")):
        raise ValueError("Request envelope field 'iat' must be an unsigned 32-bit integer")
    if not _is_hex64(envelope.get("request_digest")):
        raise ValueError("Request envelope field 'request_digest' must be 64 lowercase hex characters")


def derive_retry_safe(status_code: Any) -> bool:
    """Derive retry_safe strictly from a recognized MBX-RECEIPT-v1 status_code."""
    if (
        isinstance(status_code, bool)
        or not isinstance(status_code, int)
        or status_code not in RECOGNIZED_STATUS_CODES
    ):
        raise OfflineVerificationError(
            f"Unrecognized MBX-RECEIPT-v1 status_code: {status_code!r}"
        )
    return status_code in RETRY_SAFE_STATUSES


def pack_revocation_wire_frame(
    *,
    target_pubkey_raw: bytes,
    revocation_epoch: int,
    issued_at_epoch: int,
    reason_code: int,
    master_admin_key: PrincipalKey,
    flags: int = REVOCATION_FLAG_PERMANENT,
) -> bytes:
    """Pack a Master-Admin signed MR1 key-revocation tombstone (45B body + 64B sig = 109B)."""
    if not isinstance(target_pubkey_raw, (bytes, bytearray)) or len(target_pubkey_raw) != 32:
        raise ValueError("target_pubkey_raw must be exactly 32 bytes")
    if not _is_uint32(revocation_epoch) or revocation_epoch < 1:
        raise ValueError("revocation_epoch must be a positive uint32")
    if not _is_uint32(issued_at_epoch):
        raise ValueError("issued_at_epoch must be a uint32")
    if reason_code not in RECOGNIZED_REVOCATION_REASONS:
        raise ValueError(f"Unrecognized revocation reason_code: {reason_code!r}")
    target_hash = hashlib.sha256(bytes(target_pubkey_raw)).digest()
    body = (
        REVOCATION_WIRE_MAGIC
        + struct.pack("!BII", flags & 0xFF, revocation_epoch, issued_at_epoch)
        + target_hash
        + struct.pack("!B", reason_code & 0xFF)
    )
    assert len(body) == 45
    assert master_admin_key.private_key is not None
    sig = master_admin_key.private_key.sign(body)
    wire = body + sig
    assert len(wire) == 109 and len(wire) <= MAX_PAYLOAD_BYTES
    return wire


def verify_revocation_wire_frame_offline(
    wire: bytes,
    *,
    pinned_master_admin_pub_b64u: str,
    min_revocation_epoch: int = 0,
) -> dict[str, Any]:
    """Verify an MR1 signed key-revocation tombstone offline."""
    if not isinstance(wire, (bytes, bytearray)) or len(wire) != 109 or wire[:3] != REVOCATION_WIRE_MAGIC:
        raise OfflineVerificationError("Invalid or truncated MR1 key-revocation frame")
    wire_b = bytes(wire)
    body = wire_b[:45]
    sig_b64u = b64u_encode(wire_b[45:])
    if not verify_b64u_signature(pinned_master_admin_pub_b64u, body, sig_b64u):
        raise OfflineVerificationError("MR1 Master-Admin Ed25519 signature invalid")
    flags, revocation_epoch, issued_at_epoch = struct.unpack("!BII", body[3:12])
    target_pubkey_hash = body[12:44].hex()
    reason_code = body[44]
    if flags != REVOCATION_FLAG_PERMANENT:
        raise OfflineVerificationError(f"Unsupported MR1 revocation flags: 0x{flags:02x}")
    if reason_code not in RECOGNIZED_REVOCATION_REASONS:
        raise OfflineVerificationError(f"Unrecognized MR1 revocation reason_code: {reason_code}")
    if revocation_epoch <= min_revocation_epoch:
        raise OfflineVerificationError(
            f"Stale MR1 revocation_epoch={revocation_epoch} (must exceed {min_revocation_epoch})"
        )
    return {
        "verified_offline": True,
        "wire_magic": "MR1",
        "flags": flags,
        "revocation_epoch": revocation_epoch,
        "issued_at_epoch": issued_at_epoch,
        "target_pubkey_hash": target_pubkey_hash,
        "reason_code": reason_code,
    }


def verify_compact_wire_receipt_offline(
    wire: bytes,
    *,
    pinned_watchtower_pub_b64u: str,
    expected_nonce: str,
    expected_req_digest: str,
) -> dict[str, Any]:
    if len(wire) < 3 + 9 + 16 + 16 + 1 + 64 or wire[:3] != COMPACT_WIRE_MAGIC:
        raise OfflineVerificationError("Invalid or truncated MB1 compact wire receipt")
    body = wire[:-64]
    sig_b64u = b64u_encode(wire[-64:])
    if not verify_b64u_signature(pinned_watchtower_pub_b64u, body, sig_b64u):
        raise OfflineVerificationError("Ed25519 signature verification failed offline")

    status_code, exec_seq, issued_at = struct.unpack("!BII", body[3:12])
    nonce_prefix = body[12:28].hex()
    req_prefix = body[28:44].hex()
    text_len = body[44]
    if text_len > 68 or len(body) != 45 + text_len:
        raise OfflineVerificationError(
            f"MB1 compact wire length mismatch: result_len={text_len}, body={len(body)}B"
        )
    try:
        result_text = body[45 : 45 + text_len].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise OfflineVerificationError("MB1 result_text is not valid UTF-8") from exc

    if nonce_prefix != nonce_digest(expected_nonce)[:32]:
        raise OfflineVerificationError("Receipt nonce_digest prefix mismatch")
    if req_prefix != expected_req_digest[:32]:
        raise OfflineVerificationError("Receipt request_digest prefix mismatch")

    derived_retry_safe = derive_retry_safe(status_code)
    if status_code == STATUS_IN_PROGRESS and text_len != 0:
        raise OfflineVerificationError("MB1 status 4 (IN_PROGRESS) MUST set result_len to 0")

    return {
        "verified_offline": True,
        "wire_magic": "MB1",
        "status_code": status_code,
        "retry_safe": derived_retry_safe,
        "execution_seq": exec_seq,
        "issued_at_epoch": issued_at,
        "nonce_digest_128": nonce_prefix,
        "request_digest_128": req_prefix,
        "result_text": result_text,
    }


def verify_receipt_offline(
    receipt: dict[str, Any],
    *,
    pinned_watchtower_pub_b64u: str,
    expected_nonce: str,
    expected_req_digest: str,
) -> dict[str, Any]:
    if not isinstance(receipt, Mapping):
        raise OfflineVerificationError("MBX-RECEIPT-v1 contract error: receipt must be a JSON object")
    if "unestablished" not in receipt or not isinstance(receipt.get("unestablished"), list):
        raise OfflineVerificationError(
            "MBX-RECEIPT-v1 contract error: field unestablished is required"
        )
    if receipt.get("version") != RECEIPT_SCHEMA_VERSION:
        raise OfflineVerificationError(f"Unsupported receipt version: {receipt.get('version')}")

    for field in ("receipt_id", "evaluator", "caller_id", "action", "policy_outcome"):
        val = receipt.get(field)
        if not isinstance(val, str) or not val.strip():
            raise OfflineVerificationError(
                f"MBX-RECEIPT-v1 schema error: field '{field}' must be a non-empty string"
            )
    if not isinstance(receipt.get("result_summary"), str):
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: field 'result_summary' must be a string")
    if not _is_uint32(receipt.get("execution_seq")):
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: field 'execution_seq' must be uint32")
    if not _is_uint32(receipt.get("issued_at_epoch")):
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: field 'issued_at_epoch' must be uint32")
    parsed_issued_epoch = parse_rfc3339_utc_epoch(receipt.get("issued_at"))
    if parsed_issued_epoch != receipt["issued_at_epoch"]:
        raise OfflineVerificationError(
            f"MBX-RECEIPT-v1 cross-field mismatch: issued_at={receipt.get('issued_at')!r} "
            f"({parsed_issued_epoch}) disagrees with issued_at_epoch={receipt.get('issued_at_epoch')}"
        )
    for dig_field in ("nonce_digest", "request_digest", "result_digest"):
        if not _is_hex64(receipt.get(dig_field)):
            raise OfflineVerificationError(
                f"MBX-RECEIPT-v1 schema error: field '{dig_field}' must be 64 lowercase hex characters"
            )
    if receipt["result_digest"] != compute_digest(receipt["result_summary"]):
        raise OfflineVerificationError(
            "MBX-RECEIPT-v1 cross-field mismatch: result_digest does not match SHA-256(result_summary)"
        )

    unest = receipt["unestablished"]
    if len(unest) != len(set(unest)):
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: duplicate token in unestablished")
    for token in unest:
        if not isinstance(token, str) or token not in UNESTABLISHED_VOCABULARY_SET:
            raise OfflineVerificationError(
                f"MBX-RECEIPT-v1 schema error: unrecognized unestablished token {token!r}"
            )

    sig_block = receipt.get("signature")
    if not isinstance(sig_block, Mapping) or sig_block.get("alg") != "Ed25519":
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: signature.alg must be 'Ed25519'")
    if not isinstance(sig_block.get("key_id"), str) or not sig_block["key_id"].strip():
        raise OfflineVerificationError("MBX-RECEIPT-v1 schema error: signature.key_id must be non-empty")
    sig_b64u = str(sig_block.get("sig_b64u") or "")
    unsigned = {k: v for k, v in receipt.items() if k != "signature"}
    if not verify_b64u_signature(pinned_watchtower_pub_b64u, unsigned, sig_b64u):
        raise OfflineVerificationError("MBX-RECEIPT-v1 Ed25519 signature invalid")
    if receipt.get("nonce_digest") != nonce_digest(expected_nonce):
        raise OfflineVerificationError("MBX-RECEIPT-v1 nonce_digest mismatch")
    if receipt.get("request_digest") != expected_req_digest:
        raise OfflineVerificationError("MBX-RECEIPT-v1 request_digest mismatch")

    status_code = receipt.get("status_code")
    derived_retry_safe = derive_retry_safe(status_code)
    if "retry_safe" in receipt:
        carried_retry_safe = receipt["retry_safe"]
        if not isinstance(carried_retry_safe, bool) or carried_retry_safe is not derived_retry_safe:
            raise OfflineVerificationError(
                f"MBX-RECEIPT-v1 semantic mismatch: retry_safe={carried_retry_safe!r} "
                f"disagrees with status_code={status_code}"
            )
    unest_set = set(unest)
    if status_code == STATUS_EXECUTED_ONCE and unest_set:
        raise OfflineVerificationError(
            "MBX-RECEIPT-v1 semantic mismatch: status_code=1 (EXECUTED_ONCE) requires empty unestablished list"
        )
    req_tokens = REQUIRED_UNESTABLISHED_BY_STATUS.get(status_code, frozenset())
    missing_tokens = req_tokens - unest_set
    if missing_tokens:
        raise OfflineVerificationError(
            f"MBX-RECEIPT-v1 semantic mismatch: status_code={status_code} missing required "
            f"unestablished tokens {sorted(missing_tokens)}"
        )

    return {
        "verified_offline": True,
        "version": receipt["version"],
        "receipt_id": receipt["receipt_id"],
        "execution_seq": receipt["execution_seq"],
        "issued_at": receipt["issued_at"],
        "issued_at_epoch": receipt["issued_at_epoch"],
        "policy_outcome": receipt["policy_outcome"],
        "result_summary": receipt["result_summary"],
        "status_code": status_code,
        "unestablished": list(unest),
        "retry_safe": derived_retry_safe,
    }


@dataclass
class BridgeProcessResult:
    receipt: dict[str, Any]
    compact_wire_frame: InterMeshFrame
    replayed_from_ledger: bool
    side_effect_count: int
    ledger_state: str
    liveness_verdict: str | None = None


class IdempotentLoRaMailboxBridge:
    """Ownership-fenced mailbox executor. Claims IN_FLIGHT before handler()."""

    def __init__(
        self,
        ledger_dir: Path,
        watchtower_key: PrincipalKey,
        enrolled_callers: dict[str, str],
        handler: Callable[[str, dict[str, Any]], str],
        reconcile_fn: Callable[[str, dict[str, Any]], str | None] | None = None,
        owner_liveness_fn: Callable[[Mapping[str, Any]], str] | None = None,
        execution_auth_fn: Callable[[dict[str, Any]], bool] | None = None,
        retrieval_auth_fn: Callable[[dict[str, Any]], bool] | None = None,
        master_admin_pub_b64u: str | None = None,
    ) -> None:
        self.ledger_dir = Path(ledger_dir)
        self.ledger_dir.mkdir(parents=True, exist_ok=True)
        self.watchtower_key = watchtower_key
        self.enrolled_callers = dict(enrolled_callers)
        self.handler = handler
        self.reconcile_fn = reconcile_fn
        self.owner_liveness_fn = owner_liveness_fn
        self.execution_auth_fn = execution_auth_fn
        self.retrieval_auth_fn = retrieval_auth_fn
        self.master_admin_pub_b64u = master_admin_pub_b64u
        self.side_effect_count = 0
        self.revocation_epoch = 0
        self.revoked_pubkey_hashes: set[str] = set()
        self._load_revocations()

    def _revocations_path(self) -> Path:
        return self.ledger_dir / "revocations.json"

    def _load_revocations(self) -> None:
        path = self._revocations_path()
        if not path.exists():
            return
        raw = path.read_text(encoding="utf-8")
        data = loads_strict_json(raw)
        if not isinstance(data, dict):
            raise LedgerCorruptionError("Corrupt revocations.json ledger")
        self.revocation_epoch = int(data.get("revocation_epoch") or 0)
        self.revoked_pubkey_hashes = {str(h) for h in (data.get("revoked_pubkey_hashes") or [])}

    def apply_revocation_frame(self, wire: bytes) -> dict[str, Any]:
        """Verify and durably apply a Master-Admin signed MR1 revocation tombstone."""
        if not self.master_admin_pub_b64u:
            raise PermissionError("No pinned Master-Admin public key configured for MR1 revocations")
        verified = verify_revocation_wire_frame_offline(
            wire,
            pinned_master_admin_pub_b64u=self.master_admin_pub_b64u,
            min_revocation_epoch=self.revocation_epoch,
        )
        self.revocation_epoch = int(verified["revocation_epoch"])
        self.revoked_pubkey_hashes.add(str(verified["target_pubkey_hash"]))
        self._atomic_write_json(
            self._revocations_path(),
            {
                "revocation_epoch": self.revocation_epoch,
                "revoked_pubkey_hashes": sorted(self.revoked_pubkey_hashes),
            },
        )
        return verified

    def _caller_pubkey_hash(self, caller_id: str) -> str:
        raw = b64u_decode(self.enrolled_callers[caller_id])
        return hashlib.sha256(raw).hexdigest()

    def _sign_and_pack_outcome(
        self,
        *,
        n_digest: str,
        calc_req_digest: str,
        caller_id: str,
        action: str,
        exec_seq: int,
        issued_epoch: int,
        policy_outcome: str,
        status_code: int,
        result_text: str,
        unestablished: list[str],
    ) -> tuple[dict[str, Any], bytes]:
        issued_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(issued_epoch))
        unsigned_receipt = {
            "version": RECEIPT_SCHEMA_VERSION,
            "receipt_id": f"mbx-{n_digest[:16]}",
            "issued_at": issued_iso,
            "issued_at_epoch": issued_epoch,
            "evaluator": self.watchtower_key.agent_id,
            "caller_id": caller_id,
            "action": action,
            "nonce_digest": n_digest,
            "request_digest": calc_req_digest,
            "execution_seq": exec_seq,
            "policy_outcome": policy_outcome,
            "status_code": status_code,
            "retry_safe": status_code in RETRY_SAFE_STATUSES,
            "unestablished": list(unestablished),
            "result_summary": result_text,
            "result_digest": compute_digest(result_text),
        }
        assert self.watchtower_key.private_key is not None
        sig_bytes = self.watchtower_key.private_key.sign(canonical_json(unsigned_receipt).encode("utf-8"))
        signed_receipt = {
            **unsigned_receipt,
            "signature": {
                "key_id": f"{self.watchtower_key.agent_id}:ed25519:1",
                "alg": "Ed25519",
                "sig_b64u": b64u_encode(sig_bytes),
            },
        }
        wire_payload = pack_compact_wire_receipt(
            nonce_dig_hex=n_digest,
            req_dig_hex=calc_req_digest,
            execution_seq=exec_seq,
            issued_at_epoch=issued_epoch,
            status_code=status_code,
            result_text=result_text,
            watchtower_key=self.watchtower_key,
        )
        return signed_receipt, wire_payload

    @staticmethod
    def _fsync_directory(dir_path: Path) -> None:
        """Persist directory entries (create/rename) on POSIX per Linux fsync(2)."""
        if os.name == "nt":
            return
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        dir_fd = os.open(str(dir_path), flags)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    @classmethod
    def _atomic_write_json(cls, target: Path, payload: dict[str, Any]) -> None:
        tmp_path = target.with_name(
            f".{target.name}.{os.getpid()}.{threading.get_ident()}.{time.monotonic_ns()}.tmp"
        )
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            max_attempts = 20 if os.name == "nt" else 1
            for attempt in range(max_attempts):
                try:
                    os.replace(tmp_path, target)
                    break
                except PermissionError:
                    if os.name != "nt" or attempt + 1 >= max_attempts:
                        raise
                    time.sleep(0.005)
            cls._fsync_directory(target.parent)
        except BaseException:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    @classmethod
    def _atomic_publish_claim(cls, target: Path, payload: dict[str, Any]) -> bool:
        """Atomically create a complete, fsynced IN_FLIGHT claim via os.link().

        Returns True if this worker won exclusive claim creation, or False if
        another worker already created target (eliminating 0-byte visibility and
        unhandled FileExistsError TOCTOU races).
        """
        tmp_path = target.with_name(
            f".{target.name}.{os.getpid()}.{threading.get_ident()}.{time.monotonic_ns()}.claim.tmp"
        )
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.link(tmp_path, target)
            except FileExistsError:
                return False
            cls._fsync_directory(target.parent)
            return True
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _frame(
        self,
        payload: bytes,
        *,
        src_addr: InterMeshAddress,
        dst_addr: InterMeshAddress,
        seq_id: int,
    ) -> InterMeshFrame:
        return InterMeshFrame(
            flags=FrameFlags.ACK | FrameFlags.DATA,
            ttl=4,
            seq_id=seq_id,
            origin_hash=dst_addr.origin_hash,
            src_zone_hash=dst_addr.zone_hash,
            dst_zone_hash=src_addr.zone_hash,
            payload=payload,
        )

    def _liveness_verdict(self, owner: Mapping[str, Any]) -> str:
        fn = self.owner_liveness_fn if self.owner_liveness_fn is not None else probe_owner_liveness
        try:
            verdict = fn(owner)
        except Exception:
            return LIVENESS_UNDETERMINED
        if verdict not in LIVENESS_VERDICTS:
            return LIVENESS_UNDETERMINED
        return str(verdict)

    def _dead_owner_outcome(
        self,
        action: str,
        params: dict[str, Any],
    ) -> tuple[str, str, int, str, list[str]]:
        if self.reconcile_fn is None:
            return (
                "OUTCOME_UNKNOWN",
                POLICY_OUTCOME_UNKNOWN,
                STATUS_OUTCOME_UNKNOWN,
                RESULT_TEXT_OUTCOME_UNKNOWN,
                [UNESTABLISHED_OUTCOME],
            )
        try:
            reconciled = self.reconcile_fn(action, params)
        except Exception:
            reconciled = None
        if reconciled is not None:
            return (
                "RECONCILED_CONFIRMED",
                POLICY_RECONCILED_AFTER_RESTART,
                STATUS_RECONCILED_CONFIRMED,
                reconciled,
                [UNESTABLISHED_EXECUTION_CARDINALITY],
            )
        return (
            "EFFECT_UNCONFIRMED",
            POLICY_EFFECT_UNCONFIRMED,
            STATUS_EFFECT_UNCONFIRMED,
            RESULT_TEXT_EFFECT_UNCONFIRMED,
            [UNESTABLISHED_RECONCILIATION, UNESTABLISHED_DEVICE_STATE],
        )

    def _inspect_existing_record(
        self,
        *,
        rec_path: Path,
        envelope: dict[str, Any],
        caller_id: str,
        action: str,
        params: dict[str, Any],
        n_digest: str,
        calc_req_digest: str,
        src_addr: InterMeshAddress,
        dst_addr: InterMeshAddress,
        seq_id: int,
    ) -> BridgeProcessResult:
        if not rec_path.is_file():
            raise LedgerCorruptionError(
                f"MBX-RECEIPT-v1 ledger error: {rec_path.name} is not a regular file; blocking invocation"
            )
        raw_text = ""
        read_attempts = 10 if os.name == "nt" else 1
        for attempt in range(read_attempts):
            try:
                raw_text = rec_path.read_text(encoding="utf-8")
                break
            except PermissionError as exc:
                if os.name == "nt" and attempt + 1 < read_attempts:
                    time.sleep(0.005)
                    continue
                raise LedgerCorruptionError(
                    f"MBX-RECEIPT-v1 ledger error: unreadable record {rec_path.name}; blocking invocation"
                ) from exc
            except (OSError, UnicodeDecodeError) as exc:
                raise LedgerCorruptionError(
                    f"MBX-RECEIPT-v1 ledger error: unreadable record {rec_path.name}; blocking invocation"
                ) from exc
        if not raw_text.strip():
            raise LedgerCorruptionError(
                f"MBX-RECEIPT-v1 ledger error: empty record {rec_path.name}; blocking invocation"
            )
        try:
            stored = loads_strict_json(raw_text)
        except (json.JSONDecodeError, OfflineVerificationError) as exc:
            raise LedgerCorruptionError(
                f"MBX-RECEIPT-v1 ledger error: truncated or malformed record {rec_path.name}; blocking invocation"
            ) from exc
        if not isinstance(stored, dict):
            raise LedgerCorruptionError(
                f"MBX-RECEIPT-v1 ledger error: non-object record {rec_path.name}; blocking invocation"
            )
        if stored.get("request_digest") != calc_req_digest:
            stored_rd = str(stored.get("request_digest") or "")
            raise NonceConflictError(
                f"NONCE_CONFLICT: nonce_digest={n_digest[:16]} reused with mutated payload "
                f"(expected {stored_rd[:16]}, got {calc_req_digest[:16]})"
            )
        # Retrieval authorization is evaluated independently of new-execution authorization.
        # A denial here applies strictly to retrieval and never implies non-execution.
        if self.retrieval_auth_fn is not None and not self.retrieval_auth_fn(envelope):
            raise RetrievalAuthorizationError(
                "Outcome-receipt retrieval denied; original operation status remains unresolved "
                "(do not infer non-execution or mint a new nonce)"
            )

        state = str(stored.get("state") or "COMPLETED")
        if state in TERMINAL_LEDGER_STATES:
            if "receipt" not in stored or "compact_wire_hex" not in stored:
                raise OfflineVerificationError(
                    "MBX-RECEIPT-v1 contract error: receipt_retained but the record could not be read back"
                )
            frame = self._frame(
                bytes.fromhex(stored["compact_wire_hex"]),
                src_addr=src_addr,
                dst_addr=dst_addr,
                seq_id=seq_id,
            )
            return BridgeProcessResult(
                receipt=stored["receipt"],
                compact_wire_frame=frame,
                replayed_from_ledger=True,
                side_effect_count=self.side_effect_count,
                ledger_state=state,
            )

        if state != "IN_FLIGHT":
            raise OfflineVerificationError(
                f"MBX-RECEIPT-v1 contract error: unrecognized ledger state {state}"
            )

        claimed_seq = int(stored.get("execution_seq") or 0)
        claimed_epoch = int(stored.get("claimed_at_epoch") or int(time.time()))
        owner = stored.get("owner") if isinstance(stored.get("owner"), dict) else {}
        verdict = self._liveness_verdict(owner)

        if verdict == LIVENESS_LIVE:
            signed_receipt, wire_payload = self._sign_and_pack_outcome(
                n_digest=n_digest,
                calc_req_digest=calc_req_digest,
                caller_id=caller_id,
                action=action,
                exec_seq=claimed_seq,
                issued_epoch=claimed_epoch,
                policy_outcome=POLICY_IN_PROGRESS,
                status_code=STATUS_IN_PROGRESS,
                result_text=RESULT_TEXT_IN_PROGRESS,
                unestablished=[UNESTABLISHED_OUTCOME, UNESTABLISHED_DEVICE_STATE],
            )
            # Status 4 is non-terminal and is never written to the ledger.
            frame = self._frame(wire_payload, src_addr=src_addr, dst_addr=dst_addr, seq_id=seq_id)
            return BridgeProcessResult(
                receipt=signed_receipt,
                compact_wire_frame=frame,
                replayed_from_ledger=False,
                side_effect_count=self.side_effect_count,
                ledger_state="IN_FLIGHT",
                liveness_verdict=verdict,
            )

        if verdict == LIVENESS_UNDETERMINED:
            final_state = "OWNER_LIVENESS_UNDETERMINED"
            policy_outcome = POLICY_OWNER_LIVENESS_UNDETERMINED
            status_code = STATUS_OWNER_LIVENESS_UNDETERMINED
            result_text = RESULT_TEXT_OWNER_LIVENESS_UNDETERMINED
            unestablished = [UNESTABLISHED_OWNER_LIVENESS]
        else:
            final_state, policy_outcome, status_code, result_text, unestablished = self._dead_owner_outcome(
                action, params
            )

        signed_receipt, wire_payload = self._sign_and_pack_outcome(
            n_digest=n_digest,
            calc_req_digest=calc_req_digest,
            caller_id=caller_id,
            action=action,
            exec_seq=claimed_seq,
            issued_epoch=claimed_epoch,
            policy_outcome=policy_outcome,
            status_code=status_code,
            result_text=result_text,
            unestablished=unestablished,
        )
        self._atomic_write_json(
            rec_path,
            {
                "state": final_state,
                "nonce_digest": n_digest,
                "request_digest": calc_req_digest,
                "execution_seq": claimed_seq,
                "claimed_at_epoch": claimed_epoch,
                "owner": owner,
                "receipt": signed_receipt,
                "compact_wire_hex": wire_payload.hex(),
            },
        )
        frame = self._frame(wire_payload, src_addr=src_addr, dst_addr=dst_addr, seq_id=seq_id)
        return BridgeProcessResult(
            receipt=signed_receipt,
            compact_wire_frame=frame,
            replayed_from_ledger=True,
            side_effect_count=self.side_effect_count,
            ledger_state=final_state,
            liveness_verdict=verdict,
        )

    def process_request(
        self,
        envelope: dict[str, Any],
        *,
        src_addr: InterMeshAddress,
        dst_addr: InterMeshAddress,
        seq_id: int = 1,
        claim_and_die: bool = False,
    ) -> BridgeProcessResult:
        validate_request_envelope_schema(envelope)
        caller_id = str(envelope["caller_id"])
        action = str(envelope["action"])
        params = dict(envelope["params"])
        nonce = str(envelope["nonce"])
        sig_b64u = str(envelope["sig_b64u"])

        if caller_id not in self.enrolled_callers:
            raise PermissionError(f"Unenrolled caller: {caller_id}")
        unsigned = {k: v for k, v in envelope.items() if k != "sig_b64u"}
        if not verify_b64u_signature(self.enrolled_callers[caller_id], unsigned, sig_b64u):
            raise PermissionError("Caller Ed25519 signature invalid")

        calc_req_digest = request_core_digest(caller_id, action, params, nonce)
        if envelope.get("request_digest") != calc_req_digest:
            raise ValueError("Envelope request_digest mismatch")

        n_digest = nonce_digest(nonce)
        rec_path = self.ledger_dir / f"{n_digest}.json"

        # 1. Existing durable claim check (terminal or IN_FLIGHT).
        # Empty, truncated, corrupt, or unreadable records MUST fail closed and block handler().
        if rec_path.exists():
            return self._inspect_existing_record(
                rec_path=rec_path,
                envelope=envelope,
                caller_id=caller_id,
                action=action,
                params=params,
                n_digest=n_digest,
                calc_req_digest=calc_req_digest,
                src_addr=src_addr,
                dst_addr=dst_addr,
                seq_id=seq_id,
            )

        # New-execution gate: revoked keys and execution-policy denials fail closed BEFORE claim.
        if self._caller_pubkey_hash(caller_id) in self.revoked_pubkey_hashes:
            raise ExecutionAuthorizationError(f"Caller key revoked by MR1 tombstone: {caller_id}")
        if self.execution_auth_fn is not None and not self.execution_auth_fn(envelope):
            raise ExecutionAuthorizationError(
                f"Execution authorization denied pre-invocation for caller={caller_id} action={action}"
            )

        # 2. PHASE 1 — Atomic Durable Pre-Execution Claim (temp+fsync -> os.link -> dir fsync BEFORE handler).
        # Eliminates 0-byte visibility and unhandled FileExistsError TOCTOU races.
        claimed_epoch = int(time.time())
        planned_seq = self.side_effect_count + 1
        owner = current_owner_identity(claimed_epoch)
        in_flight_record = {
            "state": "IN_FLIGHT",
            "nonce_digest": n_digest,
            "request_digest": calc_req_digest,
            "caller_id": caller_id,
            "action": action,
            "execution_seq": planned_seq,
            "claimed_at_epoch": claimed_epoch,
            "owner": owner,
        }
        won_claim = self._atomic_publish_claim(rec_path, in_flight_record)
        if not won_claim:
            return self._inspect_existing_record(
                rec_path=rec_path,
                envelope=envelope,
                caller_id=caller_id,
                action=action,
                params=params,
                n_digest=n_digest,
                calc_req_digest=calc_req_digest,
                src_addr=src_addr,
                dst_addr=dst_addr,
                seq_id=seq_id,
            )

        if claim_and_die:
            os._exit(CLAIM_AND_DIE_EXIT_CODE)

        # 3. PHASE 2 — Execute Handler ONCE, then Atomically Commit COMPLETED Receipt
        self.side_effect_count += 1
        exec_seq = self.side_effect_count
        result_text = self.handler(action, params)

        signed_receipt, wire_payload = self._sign_and_pack_outcome(
            n_digest=n_digest,
            calc_req_digest=calc_req_digest,
            caller_id=caller_id,
            action=action,
            exec_seq=exec_seq,
            issued_epoch=claimed_epoch,
            policy_outcome=POLICY_ACCEPTED_EXECUTED_ONCE,
            status_code=STATUS_EXECUTED_ONCE,
            result_text=result_text,
            unestablished=[],
        )
        self._atomic_write_json(
            rec_path,
            {
                "state": "COMPLETED",
                "nonce_digest": n_digest,
                "request_digest": calc_req_digest,
                "execution_seq": exec_seq,
                "claimed_at_epoch": claimed_epoch,
                "owner": owner,
                "receipt": signed_receipt,
                "compact_wire_hex": wire_payload.hex(),
            },
        )

        frame = self._frame(wire_payload, src_addr=src_addr, dst_addr=dst_addr, seq_id=seq_id)
        return BridgeProcessResult(
            receipt=signed_receipt,
            compact_wire_frame=frame,
            replayed_from_ledger=False,
            side_effect_count=self.side_effect_count,
            ledger_state="COMPLETED",
        )


def run_demo() -> dict[str, Any]:
    real_time = time.time
    time.time = lambda: FIXED_DEMO_EPOCH
    try:
        return _run_demo_body()
    finally:
        time.time = real_time


def _run_demo_body() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        field_key = PrincipalKey.generate("agent:fieldguide-01.weedsport.ny")
        watchtower_key = PrincipalKey.generate("vessel:watchtower.weedsport.ny")
        src_addr = InterMeshAddress.parse("fieldguide.weedsport.ny")
        dst_addr = InterMeshAddress.parse("watchtower.weedsport.ny")

        pinned_wt_pub = b64u_encode(watchtower_key.raw_public_bytes())
        enrolled = {field_key.agent_id: b64u_encode(field_key.raw_public_bytes())}

        bridge = IdempotentLoRaMailboxBridge(
            ledger_dir=Path(tmp),
            watchtower_key=watchtower_key,
            enrolled_callers=enrolled,
            handler=lambda _a, _p: "Garden: Night Tent 68F VPD 1.05 | Fan A1=ON Flood A7=09:00,17:00",
        )

        nonce = "iman-airgap-nonce-20261123-0001"
        req = sign_request_envelope(
            field_key,
            action="garden.status.snapshot",
            params={"zone": "flood_table"},
            nonce=nonce,
            iat=1795453200,
        )

        tx1 = bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=101)
        tx1_wire_bytes = tx1.compact_wire_frame.to_bytes()

        tx2 = bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=102)
        tx2_wire_bytes = tx2.compact_wire_frame.to_bytes()

        wire_verified = verify_compact_wire_receipt_offline(
            tx2.compact_wire_frame.payload,
            pinned_watchtower_pub_b64u=pinned_wt_pub,
            expected_nonce=nonce,
            expected_req_digest=req["request_digest"],
        )
        json_verified = verify_receipt_offline(
            tx2.receipt,
            pinned_watchtower_pub_b64u=pinned_wt_pub,
            expected_nonce=nonce,
            expected_req_digest=req["request_digest"],
        )

        # Mutated payload on same nonce -> NONCE_CONFLICT
        mutated = sign_request_envelope(
            field_key,
            action="garden.status.snapshot",
            params={"zone": "MUTATED_CONFLICT"},
            nonce=nonce,
            iat=1795453205,
        )
        conflict_blocked = False
        conflict_err = ""
        try:
            bridge.process_request(mutated, src_addr=src_addr, dst_addr=dst_addr, seq_id=103)
        except NonceConflictError as exc:
            conflict_blocked = True
            conflict_err = str(exc)

        live_claim = _demo_live_claim(
            root=Path(tmp),
            field_key=field_key,
            watchtower_key=watchtower_key,
            enrolled=enrolled,
            src_addr=src_addr,
            dst_addr=dst_addr,
        )
        restart = _demo_restart(
            root=Path(tmp),
            field_key=field_key,
            watchtower_key=watchtower_key,
            enrolled=enrolled,
            src_addr=src_addr,
            dst_addr=dst_addr,
            pinned_wt_pub=pinned_wt_pub,
        )
        probe_failure = _demo_probe_failure(
            root=Path(tmp),
            field_key=field_key,
            watchtower_key=watchtower_key,
            enrolled=enrolled,
            src_addr=src_addr,
            dst_addr=dst_addr,
        )

        return {
            "protocol": "IETF-agentproto-LoRa-Idempotent-Mailbox-PoC-v01",
            "receipt_format": RECEIPT_SCHEMA_VERSION,
            "wire_magic": "MB1",
            "internet_connected": False,
            "lora_mtu_limit_bytes": MTU_MAX_BYTES,
            "tx1_executed_once": not tx1.replayed_from_ledger,
            "tx1_side_effect_count": tx1.side_effect_count,
            "tx1_outer_seq_id": tx1.compact_wire_frame.seq_id,
            "tx1_receipt_dropped_in_rf": True,
            "tx2_retransmit_replayed_from_ledger": tx2.replayed_from_ledger,
            "tx2_side_effect_count": tx2.side_effect_count,
            "tx2_outer_seq_id": tx2.compact_wire_frame.seq_id,
            "inner_signed_payloads_byte_identical": tx1.compact_wire_frame.payload == tx2.compact_wire_frame.payload,
            "outer_frames_differ_only_in_seq_id": (
                tx1_wire_bytes != tx2_wire_bytes and tx1_wire_bytes[4:] == tx2_wire_bytes[4:]
            ),
            "intermesh_frame_total_bytes": len(tx2_wire_bytes),
            "intermesh_header_bytes": HEADER_SIZE_BYTES,
            "inner_signed_payload_bytes": len(tx2.compact_wire_frame.payload),
            "offline_wire_verification": wire_verified,
            "offline_json_verification": json_verified,
            "tx3_mutated_nonce_conflict_blocked": conflict_blocked,
            "tx3_conflict_detail": conflict_err,
            "tx3_side_effect_count_after_conflict": bridge.side_effect_count,
            "live_claim_test": live_claim,
            "restart_test": restart,
            "probe_failure_test": probe_failure,
            "byte_budget": {
                "inner_signed_payload_bytes": len(tx2.compact_wire_frame.payload),
                "intermesh_frame_total_bytes": len(tx2_wire_bytes),
                "in_progress_inner_bytes": live_claim["inner_bytes"],
                "in_progress_total_bytes": live_claim["total_bytes"],
                "mtu_limit_bytes": MTU_MAX_BYTES,
            },
            "sample_signed_receipt": tx2.receipt,
        }


def build_claim_sidecar(
    *,
    field_key: PrincipalKey,
    watchtower_key: PrincipalKey,
    envelope: dict[str, Any],
    src_addr: str,
    dst_addr: str,
    seq_id: int = 1,
) -> dict[str, Any]:
    return {
        "watchtower_agent_id": watchtower_key.agent_id,
        "watchtower_private_b64u": export_private_b64u(watchtower_key),
        "caller_id": field_key.agent_id,
        "caller_public_b64u": b64u_encode(field_key.raw_public_bytes()),
        "envelope": envelope,
        "src_addr": src_addr,
        "dst_addr": dst_addr,
        "seq_id": seq_id,
    }


def spawn_claim_and_die(ledger_dir: Path, sidecar_path: Path, nonce: str) -> subprocess.CompletedProcess[str]:
    script = str(Path(__file__).resolve())
    return subprocess.run(
        [
            sys.executable,
            script,
            "--claim-and-die",
            "--ledger",
            str(ledger_dir),
            "--sidecar",
            str(sidecar_path),
            "--nonce",
            nonce,
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def spawn_effect_and_die(
    ledger_dir: Path,
    sidecar_path: Path,
    nonce: str,
    effect_log_path: Path,
) -> subprocess.CompletedProcess[str]:
    script = str(Path(__file__).resolve())
    return subprocess.run(
        [
            sys.executable,
            script,
            "--effect-and-die",
            "--ledger",
            str(ledger_dir),
            "--sidecar",
            str(sidecar_path),
            "--nonce",
            nonce,
            "--effect-log",
            str(effect_log_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def effect_and_die_entrypoint(ledger: str, sidecar: str, nonce: str, effect_log: str) -> None:
    """Claim IN_FLIGHT, record a durable mock side effect, and die before saving the receipt."""
    spec = json.loads(Path(sidecar).read_text(encoding="utf-8"))
    envelope = spec["envelope"]
    if str(envelope.get("nonce")) != nonce:
        sys.stderr.write("nonce mismatch\n")
        os._exit(2)
    effect_path = Path(effect_log)

    def handler(action: str, _params: dict[str, Any]) -> str:
        with open(effect_path, "a", encoding="utf-8") as fh:
            fh.write(f"effect:{nonce}:{action}\n")
            fh.flush()
            os.fsync(fh.fileno())
        os._exit(CLAIM_AND_DIE_EXIT_CODE)

    watchtower = principal_from_private_b64u(spec["watchtower_agent_id"], spec["watchtower_private_b64u"])
    bridge = IdempotentLoRaMailboxBridge(
        ledger_dir=Path(ledger),
        watchtower_key=watchtower,
        enrolled_callers={str(spec["caller_id"]): str(spec["caller_public_b64u"])},
        handler=handler,
    )
    bridge.process_request(
        envelope,
        src_addr=InterMeshAddress.parse(spec["src_addr"]),
        dst_addr=InterMeshAddress.parse(spec["dst_addr"]),
        seq_id=int(spec.get("seq_id") or 1),
        claim_and_die=False,
    )
    os._exit(91)


def claim_and_die_entrypoint(ledger: str, sidecar: str, nonce: str) -> None:
    spec = json.loads(Path(sidecar).read_text(encoding="utf-8"))
    envelope = spec["envelope"]
    if str(envelope.get("nonce")) != nonce:
        sys.stderr.write("nonce mismatch\n")
        os._exit(2)
    marker = Path(ledger) / "handler_invoked"

    def handler(_action: str, _params: dict[str, Any]) -> str:
        marker.write_text("1", encoding="utf-8")
        return "handler-ran"

    watchtower = principal_from_private_b64u(spec["watchtower_agent_id"], spec["watchtower_private_b64u"])
    bridge = IdempotentLoRaMailboxBridge(
        ledger_dir=Path(ledger),
        watchtower_key=watchtower,
        enrolled_callers={str(spec["caller_id"]): str(spec["caller_public_b64u"])},
        handler=handler,
    )
    bridge.process_request(
        envelope,
        src_addr=InterMeshAddress.parse(spec["src_addr"]),
        dst_addr=InterMeshAddress.parse(spec["dst_addr"]),
        seq_id=int(spec.get("seq_id") or 1),
        claim_and_die=True,
    )
    os._exit(91)


def _require_dead_claim(ledger_dir: Path, nonce: str, child: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    if child.returncode != CLAIM_AND_DIE_EXIT_CODE:
        raise RuntimeError(f"claim-and-die exit {child.returncode}: {child.stderr}")
    if (ledger_dir / "handler_invoked").exists():
        raise RuntimeError("handler ran inside the claim-and-die child")
    stored = json.loads((ledger_dir / f"{nonce_digest(nonce)}.json").read_text(encoding="utf-8"))
    if stored.get("state") != "IN_FLIGHT":
        raise RuntimeError(f"child left state {stored.get('state')}")
    return stored


def _demo_live_claim(
    *,
    root: Path,
    field_key: PrincipalKey,
    watchtower_key: PrincipalKey,
    enrolled: dict[str, str],
    src_addr: InterMeshAddress,
    dst_addr: InterMeshAddress,
) -> dict[str, Any]:
    live_dir = root / "live"
    release = threading.Event()
    entered = threading.Event()
    calls = {"n": 0}

    def handler(_action: str, _params: dict[str, Any]) -> str:
        calls["n"] += 1
        entered.set()
        if not release.wait(10):
            raise TimeoutError("live handler was not released")
        return GARDEN_RESULT_TEXT

    bridge = IdempotentLoRaMailboxBridge(
        ledger_dir=live_dir,
        watchtower_key=watchtower_key,
        enrolled_callers=enrolled,
        handler=handler,
    )
    nonce = "iman-airgap-live-nonce-20261128-0003"
    req = sign_request_envelope(
        field_key,
        action="garden.flood_pump.actuate",
        params={"duration_s": 300},
        nonce=nonce,
        iat=FIXED_DEMO_EPOCH,
    )
    worker_error: list[BaseException] = []

    def worker() -> None:
        try:
            bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=301)
        except BaseException as exc:
            worker_error.append(exc)
            entered.set()
            release.set()

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        if not entered.wait(10):
            raise TimeoutError("live handler did not start")
        if worker_error:
            raise RuntimeError("live worker failed before the retry") from worker_error[0]
        retry = bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=302)
        stored = json.loads((live_dir / f"{nonce_digest(nonce)}.json").read_text(encoding="utf-8"))
        terminal_written = stored.get("state") in TERMINAL_LEDGER_STATES or "receipt" in stored
        return {
            "status_code": retry.receipt["status_code"],
            "policy_outcome": retry.receipt["policy_outcome"],
            "result_len": len(retry.receipt["result_summary"].encode("utf-8")),
            "inner_bytes": len(retry.compact_wire_frame.payload),
            "total_bytes": len(retry.compact_wire_frame.to_bytes()),
            "handler_invoked_twice": calls["n"] != 1,
            "ledger_terminal_state_written": bool(terminal_written),
        }
    finally:
        release.set()
        thread.join(10)


def _demo_restart(
    *,
    root: Path,
    field_key: PrincipalKey,
    watchtower_key: PrincipalKey,
    enrolled: dict[str, str],
    src_addr: InterMeshAddress,
    dst_addr: InterMeshAddress,
    pinned_wt_pub: str,
) -> dict[str, Any]:
    ledger = root / "restart"
    ledger.mkdir()
    nonce = "iman-airgap-restart-nonce-20261128-0002"
    req = sign_request_envelope(
        field_key,
        action="garden.flood_pump.actuate",
        params={"duration_s": 300},
        nonce=nonce,
        iat=FIXED_DEMO_EPOCH,
    )
    sidecar = ledger / "sidecar.json"
    sidecar.write_text(
        json.dumps(
            build_claim_sidecar(
                field_key=field_key,
                watchtower_key=watchtower_key,
                envelope=req,
                src_addr=src_addr.full,
                dst_addr=dst_addr.full,
                seq_id=201,
            )
        ),
        encoding="utf-8",
    )
    child = spawn_claim_and_die(ledger, sidecar, nonce)
    stored = _require_dead_claim(ledger, nonce, child)
    assessment = assess_owner_liveness(stored["owner"])
    calls = {"n": 0}

    def handler(_action: str, _params: dict[str, Any]) -> str:
        calls["n"] += 1
        return "should-not-run"

    bridge = IdempotentLoRaMailboxBridge(
        ledger_dir=ledger,
        watchtower_key=watchtower_key,
        enrolled_callers=enrolled,
        handler=handler,
    )
    recovered = bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=202)
    verified = verify_compact_wire_receipt_offline(
        recovered.compact_wire_frame.payload,
        pinned_watchtower_pub_b64u=pinned_wt_pub,
        expected_nonce=nonce,
        expected_req_digest=req["request_digest"],
    )
    return {
        "child_exit_code": child.returncode,
        "owner_pid_reused": assessment.pid_reused,
        "liveness_verdict": recovered.liveness_verdict,
        "status_code": verified["status_code"],
        "policy_outcome": recovered.receipt["policy_outcome"],
        "unestablished": list(recovered.receipt["unestablished"]),
        "handler_reexecuted_after_crash": calls["n"] != 0,
        "verified_offline": verified["verified_offline"],
    }


def _demo_probe_failure(
    *,
    root: Path,
    field_key: PrincipalKey,
    watchtower_key: PrincipalKey,
    enrolled: dict[str, str],
    src_addr: InterMeshAddress,
    dst_addr: InterMeshAddress,
) -> dict[str, Any]:
    ledger = root / "probe-failure"
    ledger.mkdir()
    nonce = "iman-airgap-probe-nonce-20261128-0004"
    req = sign_request_envelope(
        field_key,
        action="garden.flood_pump.actuate",
        params={"duration_s": 300},
        nonce=nonce,
        iat=FIXED_DEMO_EPOCH,
    )
    sidecar = ledger / "sidecar.json"
    sidecar.write_text(
        json.dumps(
            build_claim_sidecar(
                field_key=field_key,
                watchtower_key=watchtower_key,
                envelope=req,
                src_addr=src_addr.full,
                dst_addr=dst_addr.full,
                seq_id=401,
            )
        ),
        encoding="utf-8",
    )
    child = spawn_claim_and_die(ledger, sidecar, nonce)
    _require_dead_claim(ledger, nonce, child)
    escaped = False

    def raising_probe(_owner: Mapping[str, Any]) -> str:
        raise RuntimeError("liveness probe unavailable")

    bridge = IdempotentLoRaMailboxBridge(
        ledger_dir=ledger,
        watchtower_key=watchtower_key,
        enrolled_callers=enrolled,
        handler=lambda _a, _p: "should-not-run",
        owner_liveness_fn=raising_probe,
    )
    try:
        recovered = bridge.process_request(req, src_addr=src_addr, dst_addr=dst_addr, seq_id=402)
    except Exception:
        escaped = True
        recovered = None
    if recovered is None:
        return {"status_code": None, "unestablished": [], "exception_escaped": escaped}
    return {
        "status_code": recovered.receipt["status_code"],
        "unestablished": list(recovered.receipt["unestablished"]),
        "exception_escaped": escaped,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run IETF agentproto LoRa idempotent receipt demo")
    parser.add_argument("--claim-and-die", action="store_true")
    parser.add_argument("--effect-and-die", action="store_true")
    parser.add_argument("--ledger")
    parser.add_argument("--sidecar")
    parser.add_argument("--nonce")
    parser.add_argument("--effect-log")
    args = parser.parse_args(argv)
    if args.claim_and_die:
        if not args.ledger or not args.sidecar or not args.nonce:
            sys.stderr.write("claim-and-die requires --ledger, --sidecar, and --nonce\n")
            return 2
        claim_and_die_entrypoint(args.ledger, args.sidecar, args.nonce)
        return 91
    if args.effect_and_die:
        if not args.ledger or not args.sidecar or not args.nonce or not args.effect_log:
            sys.stderr.write("effect-and-die requires --ledger, --sidecar, --nonce, and --effect-log\n")
            return 2
        effect_and_die_entrypoint(args.ledger, args.sidecar, args.nonce, args.effect_log)
        return 91
    print(json.dumps(run_demo(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
