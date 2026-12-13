# Network Working Group: `agentproto`

**Internet-Draft:** `draft-kintzele-agentproto-lora-idempotent-mailbox-01`
**Working Group:** `agentproto` is an active IETF Working Group. This document is an individual submission offered to that group.
**Intended status:** Informational
**Author:** J. D. Kintzele (J Diesel NY, LLC)
**Date:** 13 December 2026
**Expires:** 16 June 2027

This revision (`draft-kintzele-agentproto-lora-idempotent-mailbox-01`) incorporates post-`-00` working-group and independent QA feedback ahead of the December 2026 `agentproto` virtual interim. Canonical XML/TXT sources are compiled via `xml2rfc --v3`.

---

# Crash-Safe Idempotent Agent Mailbox Receipts over Sub-200-Byte Lossy RF Links (`MBX-RECEIPT-v1`)

## Abstract

This document specifies a deterministic, fail-closed agent mailbox retry and receipt recovery protocol (`MBX-RECEIPT-v1`, compact wire receipt `MB1`, and signed key-revocation tombstone `MR1`) for autonomous agents and human-to-agent terminals operating over ultra-low-bandwidth, high-packet-loss, air-gapped radio links (such as 915 MHz ISM LoRa / Meshtastic `LongFast` with a strict `<= 200-byte` payload MTU) without Internet or DNS availability. Although the compact wire encoding targets sub-200-byte RF links, the underlying ownership-fenced claim, reconciliation, and receipt-recovery model is transport-independent.

The gateway atomically claims each operation durably (`IN_FLIGHT`) before invoking the execution handler. A later copy of the same request returns one of seven signed statuses: `EXECUTED_ONCE`, `REFUSED`, `OUTCOME_UNKNOWN`, `IN_PROGRESS`, `EFFECT_UNCONFIRMED`, `OWNER_LIVENESS_UNDETERMINED`, or `RECONCILED_CONFIRMED`. Directly observed single execution (`EXECUTED_ONCE`) is separated from post-crash state convergence (`RECONCILED_CONFIRMED`), outcome-receipt retrieval is separated from new-execution authorization, and when the executor cannot observe the endpoint, the receipt makes no claim about the physical device.

## Requirements Language

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in BCP 14 [RFC2119] [RFC8174] when, and only when, they appear in all capitals, as shown here.

This document is an Internet-Draft. Internet-Drafts are working documents valid for a maximum of six months and may be updated, replaced, or obsoleted by other documents at any time. It is inappropriate to use Internet-Drafts as reference material or to cite them other than as "work in progress."

## 1. Live Single-Mesh 915 MHz LoRa Baseline, Scope, and OT Boundary

Over a 915 MHz LoRa mesh (`SF11` / `BW 250 kHz`, `LongFast`), effective payload MTU is constrained to about 200 bytes per frame. Half-duplex airtime collisions routinely drop return packets after the target gateway has already executed the requested operation.

### 1.1 Production Single-Mesh Trace

Captured live on **2026-11-22T19:27:37Z** between an enrolled handheld radio (`!a1b2c3d4`, Curve25519 PKC Direct Message) and Gateway A via Relay A (`!e5f60718`, 915 MHz LoRa base bridge over LAN). Live radio identifiers and local device/location names are replaced with aliases (`!a1b2c3d4`, `!e5f60718`, Gateway A, Relay A, Room Alpha, Fan 01, Pump 001):

```json
{"ts": "2026-11-22T19:27:37.426469+00:00", "direction": "rx", "from_id": "!a1b2c3d4", "to_id": "!e5f60718", "pki": true, "auth": "AUTHORIZED_PKI_DM", "snr": 3.75, "rssi": -83, "text": "!garden"}
{"ts": "2026-11-22T19:27:37.439222+00:00", "direction": "tx", "tier": "tier1_garden", "to_id": "!a1b2c3d4", "text": "Garden: Room Alpha 68F VPD 1.05 | Fan 01=ON Pump 001=OFF"}
```

- Layer-2 ingress filtering accepts only Curve25519 public-key encrypted direct messages (`pki=true`). Unencrypted public Channel-0 broadcasts (`to_id="^all"`) fail closed with `BROADCAST_IGNORED`. Layer-2 transport fields (`from_id`, `pki`, `snr`, `rssi`) act strictly as a spam/broadcast filter and NEVER confer execution authority; execution authority comes exclusively from the application-layer Ed25519 signature over RFC 8785 canonical JSON.
- Gateway turnaround in this trace is **12.75 ms** (`19:27:37.426469Z` to `19:27:37.439222Z`), with no Internet dependency.
- The observed reply text is **56 bytes** of UTF-8 (165-byte `MB1` / 181-byte `InterMeshFrame`). The worked terminal example in Section 3.1 uses a **64-byte** UTF-8 status string (`"Garden: Room Alpha 68F VPD 1.05 | Fan 01=ON Pump 001=09:00,17:00"`), producing the **189-byte** `InterMeshFrame` (`16 + 173` bytes).

### 1.2 Transport-Independent Receipt Recovery and Target Use Cases

While `MB1` and `MR1` are byte-engineered for sub-200-byte 915 MHz LoRa links, the ownership-fenced claim, post-crash reconciliation, authorization-separated outcome retrieval, and signed receipt recovery semantics in Section 2 are transport-independent and apply across intermittently connected IP, satellite, or store-and-forward agent relays. Target operational frontiers include air-gapped grid/water treatment ops, off-grid precision agriculture, disaster SAR meshes when cell/fiber is dark, fallback field-robotics C2 (`hold`/`abort`/`RTB` inside 189 B), and sovereign local-first AI terminals.

### 1.3 Purdue Model (PERA) L2-to-L1/L0 Boundary and Hardwired Safety Floor

In OT/ICS deployments modeled on PERA, an air-gapped 915 MHz LoRa mailbox replaces IP/cellular remote access at the L2 supervisory to L1/L0 basic-control boundary. **Hardwired Interlock Floor:** Authenticated RF control MUST NOT replace hardwired PLC rate-of-change limits, physical flow/pressure interlocks, physical Local/Remote key switches, E-stop loops, or mechanical relief valves (consistent with `GRACE` and `draft-morrison-ot-command-authority-03`).

## 2. Claim, Execute, and Reconcile

### 2.1 The Crash-Window Hazard

If a gateway executes a handler before writing a durable idempotency record, a power loss between the handler and the ledger lets a later retry execute the handler again.

If a gateway rejects every previously seen nonce with a generic replay error, a client whose return frame was dropped cannot recover the receipt and cannot learn whether an outcome was recorded.

### 2.2 Durable Claim, Canonical JSON, Atomic Publication, and Storage Durability

For every accepted signed request:

- `nonce_digest = SHA-256(UTF-8(nonce))`
- `request_digest = SHA-256(JCS({action, caller_id, nonce, params}))`

Canonical JSON means JSON [RFC8259] serialized per JCS [RFC8785] as UTF-8 octets without BOM, rejecting duplicate object keys and non-finite numbers.

After verifying the caller's Ed25519 signature (including RFC 8032 small-order and `S < L` checks) and request schema (Section 2.3), the gateway MUST atomically publish the complete `IN_FLIGHT` claim (including owner identity) before invoking `handler()`:

1. Write the complete `IN_FLIGHT` JSON record to a unique temporary sibling file in the same ledger directory, flush, `fsync`, and close it.
2. Atomically link the completed temp file to `ledger/{nonce_digest}.json` via exclusive `link(2)` (or NTFS equivalent) that fails with `EEXIST` without overwriting an existing target, then remove the temp path.
3. On filesystems requiring directory entry sync (e.g., Linux ext4/XFS), `fsync` the containing ledger directory before invoking `handler()`.

If exclusive `link(2)` fails with `EEXIST`, the losing worker MUST clean up its temp file, MUST NOT invoke `handler()`, and MUST re-enter existing-record inspection cleanly. A claim without an owner MUST NOT be written. Empty, truncated, malformed, or unreadable existing ledger records MUST fail closed and block `handler()`.

`REFUSED` (status `2`) is reserved for a pre-invocation refusal. This revision does not define an emission path for status `2`. Implementations MUST NOT reuse status `2` for another meaning. A replay of a stored `REFUSED` returns that same refusal. A corrected request requires a new nonce.

### 2.3 Normative Field-Level Schemas and Cross-Field Validation

- **Signed Request Envelope:** `v` (integer `1`), `caller_id` (1..256B UTF-8), `action` (1..256B UTF-8), `params` (JSON object), `nonce` (1..256B UTF-8), `iat` (uint32 Unix seconds), `request_digest` (64 lowercase hex chars matching `SHA-256(JCS({action, caller_id, nonce, params}))`), `sig_b64u` (unpadded base64url 64-byte Ed25519 signature).
- **Signed `MBX-RECEIPT-v1` JSON Receipt:** `version` (`"MBX-RECEIPT-v1"`), `receipt_id`, `issued_at` (strict RFC 3339 UTC `YYYY-MM-DDTHH:MM:SSZ`), `issued_at_epoch` (uint32 Unix seconds), `evaluator`, `caller_id`, `action`, `nonce_digest` (64 lowercase hex), `request_digest` (64 lowercase hex), `execution_seq` (uint32), `policy_outcome`, `status_code` (`1..7`), `retry_safe` (Boolean), `unestablished` (unique closed-vocabulary array), `result_summary` (0..68B UTF-8 for `MB1` parity), `result_digest` (64 lowercase hex), `signature` (`{alg: "Ed25519", key_id, sig_b64u}`).
- **Mandatory Cross-Field Checks:** Offline JSON verifiers MUST reject receipts where `issued_at` fails strict RFC 3339 UTC parsing or disagrees with `issued_at_epoch`, where `result_digest != SHA-256(UTF-8(result_summary))`, where a carried `retry_safe` disagrees with `status_code`, or where `unestablished` violates per-status invariants.

### 2.4 Owner Liveness

A non-terminal claim MUST carry an owner identity binding at least: (1) machine-instance boot identifier, (2) process identifier, and (3) process-start discriminator defeating PID reuse.

| Condition | Verdict | Next status |
|---|---|---|
| Machine-instance identifier differs from the executor now running | DEAD | Reconciliation, Section 2.5 |
| Same machine, process identifier is not a live process | DEAD | Reconciliation, Section 2.5 |
| Same machine, process identifier is live, start discriminator differs | DEAD | Reconciliation, Section 2.5 |
| Same machine, process identifier is live, start discriminator matches | LIVE | `IN_PROGRESS` (status `4`) |
| The probe cannot be performed, or it returns an error | UNDETERMINED | `OWNER_LIVENESS_UNDETERMINED` (status `6`) |

A LIVE result is non-terminal, never persisted, sets `result_len = 0`, and never invokes `handler()` again.

### 2.5 Retry, Reconciliation, and the Seven Statuses

`status_code` is one octet in `MB1`. `retry_safe` is derived: `true` only for status `2`. Every other status forbids invoking the effect again under a new nonce. Re-submitting the identical request (same nonce + same payload) is always permitted and idempotent.

| Code | Name | Terminal | Meaning | Effect under a new nonce |
|---|---|---|---|---|
| `1` | `EXECUTED_ONCE` | yes | The handler was directly observed running once and returned a signed outcome. | Do not invoke the handler again. |
| `2` | `REFUSED` | yes | Reserved. Pre-invocation refusal. The handler was not called. | Only after a new nonce, once the refusal cause is fixed. |
| `3` | `OUTCOME_UNKNOWN` | yes | The owner is dead and no reconciliation probe is configured. Whether the effect occurred cannot be established. | Forbidden. |
| `4` | `IN_PROGRESS` | no | The claim is owned by a live executor. No outcome exists. The status carries no device claim. | Forbidden. Poll with the same nonce. |
| `5` | `EFFECT_UNCONFIRMED` | yes | The owner is dead. A reconciliation probe was attempted and did not confirm (empty result, exception, or timeout). | Forbidden. |
| `6` | `OWNER_LIVENESS_UNDETERMINED` | yes | The executor could not determine whether the claiming owner is alive. | Forbidden. |
| `7` | `RECONCILED_CONFIRMED` | yes | The owner is dead and a read-only reconciliation probe observed the target endpoint state. Establishes state convergence only, not single-execution cardinality. | Forbidden. |

On DEAD, a confirmed `reconcile_fn` result promotes the record to terminal ledger state `RECONCILED_CONFIRMED` with status `7`, `policy_outcome = "RECONCILED_AFTER_RESTART"`, and `unestablished = ["execution_cardinality"]`. A digest mismatch fails closed with `NONCE_CONFLICT`.

### 2.6 What Could Not Be Established

Every `MBX-RECEIPT-v1` JSON record contains `unestablished`, a list of unique strings from this closed vocabulary:

| Token | Meaning |
|---|---|
| `owner_liveness` | Could not establish whether the claiming executor is alive |
| `device_state` | Could not observe the endpoint |
| `outcome` | Could not establish whether the effect landed |
| `receipt_retained` | A prior receipt existed but could not be read back |
| `reconciliation` | A probe was attempted and did not confirm |
| `execution_cardinality` | Endpoint state converged via post-crash reconciliation; exact handler invocation count could not be established |

Status `1` MUST carry `[]`. Status `3` MUST include `outcome`. Status `4` MUST include `outcome` and `device_state`. Status `5` MUST include `reconciliation` and `device_state`. Status `6` MUST include `owner_liveness`. Status `7` MUST include `execution_cardinality`.

### 2.7 Authorization Separation, Correlation Continuity, and Confidentiality

- **Execution vs. Retrieval Permission Separation:** If execution authority expires or rotates during an outage, fresh nonces fail closed pre-invocation, while read-only outcome retrieval for an existing `request_digest` MUST NOT invoke `handler()` and may proceed under separate read-only retrieval authorization.
- **Retrieval-Denial Non-Inference:** A definitive denial of an outcome-retrieval request applies strictly to retrieval and MUST NOT be interpreted as proof that the original operation failed or never executed; the original outcome remains unresolved and minting a new nonce remains forbidden.
- **Correlation Continuity, Reply-Swap Rejection, and Cross-Caller Confidentiality:** Operations remain bound across interruption/resumption by `nonce_digest` + `request_digest` (which commits `caller_id`). Inquiries convey no new execution instruction. Swapping two signed replies between distinct inquiries fails verifier binding even when signatures remain valid. A second caller reusing another caller's `nonce` fails closed with `NONCE_CONFLICT` and never receives the first caller's outcome.

### 2.8 Offline Verification

With no Internet or DNS, the client verifies the receipt against the gateway's pinned 32-byte Ed25519 public key:

1. Reject a 32-byte public key or signature `R` encoding in the ten `y < p` encodings of the Ed25519 8-torsion subgroup (eight canonical plus two non-canonical `x = 0` sign-bit-set encodings, RFC 8032 §5.1.3), reject `y >= p`, and require `0 <= S < L`.
2. Verify the 64-byte Ed25519 signature over the `MB1` body or RFC 8785 JCS canonical JSON with `signature` removed.
3. Verify `nonce_digest` and `request_digest` against the exact request that was sent.
4. On JSON receipts, enforce all schema and cross-field rules in Section 2.3 (including `issued_at` / `issued_at_epoch` and `result_digest` parity) and required `unestablished` invariants.
5. Read `status_code` (`1` through `7`) and derive `retry_safe` from that signed `status_code`. If the JSON record also carries `retry_safe`, require a Boolean value consistent with that derivation and fail verification otherwise. Do not accept a transport-header bit as a substitute.

## 3. Wire Formats (`MB1` Receipt and `MR1` Key Revocation)

Gateway mailbox receipts use **`MBX-RECEIPT-v1`** in JSON and **`MB1`** on the wire so they do not collide with EMILIA's `EP-RECEIPT-v1` authorization envelope. Over-the-air key tombstones use **`MR1`**.

### 3.1 Outer Header and Inner `MB1` Receipt Payload

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|   Ver/Flags   |      TTL      |            seq_id             |  outer
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+  InterMeshFrame
|                          origin_hash                          |  16 bytes
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+  (!BBHIII)
|                         src_zone_hash                         |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                         dst_zone_hash                         |
+===============+===============+===============+===============+
|      'M'      |      'B'      |      '1'      |  status_code  |  inner MB1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                         execution_seq                         |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                        issued_at_epoch                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                   nonce_digest[0..16] (128 bits)              |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                  request_digest[0..16] (128 bits)             |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  result_len   |          result_text (0..68 bytes UTF-8)      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                   Ed25519 signature (64 bytes)                |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

Worked terminal receipt (`status_code = 1`), 64-byte result text `"Garden: Room Alpha 68F VPD 1.05 | Fan 01=ON Pump 001=09:00,17:00"`:

- Outer `InterMeshFrame` header: **16 bytes**
- Inner fixed fields: **45 bytes** (`3 + 1 + 4 + 4 + 16 + 16 + 1`)
- Inner result text: **64 bytes**
- Inner Ed25519 signature: **64 bytes**
- Inner signed payload: `45 + 64 + 64 =` **173 bytes**
- Total frame: `16 + 173 =` **189 bytes** (11 bytes under the 200-byte MTU)

Post-crash `RECONCILED_CONFIRMED` (`status_code = 7`) uses the identical `MB1` layout with octet 3 set to `0x07` (168B inner / 184B total for the 59B worked reconciliation text). Non-terminal `IN_PROGRESS` sets `result_len = 0` (`45 + 0 + 64 =` **109 bytes** inner / **125 bytes** total).

### 3.2 Sub-200-Byte Signed Key Revocation / Tombstone Frame (`MR1`)

A pinned Master-Admin key permanently tombstones a lost, stolen, or compromised handheld Ed25519 public key inside a **109-byte** inner `MR1` payload (**125 bytes** total with the 16-byte `InterMeshFrame` header — 75 bytes under 200B MTU): `'M','R','1'` (3B) + `rev_flags` (`0x01`, 1B) + strictly monotonic `revocation_epoch` (4B) + `issued_at_epoch` (4B) + `target_pubkey_hash` (`SHA-256`, 32B) + `reason_code` (1B: `1=KEY_COMPROMISED`, `2=DEVICE_LOST_OR_STOLEN`, `3=DECOMMISSIONED`) + Master-Admin Ed25519 signature (64B).

## 4. Conformance to GRACE Section 7

`draft-schrock-kintzele-grid-curtailment-00`, Section 7, states:

> If invocation begins and the result is lost, malformed, or raises an exception, the executor MUST return execution_indeterminate, preserve or burn the reservation, set retry_safe to false, and MUST NOT blindly invoke the effect again. Authenticated reconciliation is required.

> Pre-invocation failures use a mechanism-named refusal such as refuse_action, refuse_action_not_active, refuse_outside_envelope, refuse_outcome_policy, refuse_authorization, or refuse_adapter_unavailable. Post-invocation evidence failures use effect_unconfirmed and are not retry authorization.

| GRACE Section 7 | `MBX-RECEIPT-v1` |
|---|---|
| Execution idempotency key binding action id + digest | `request_digest` + `nonce_digest` pair |
| Durable, atomic, ownership-fenced store | Temp+fsync+`link(2)`+dir-fsync atomic `IN_FLIGHT` claim carrying `owner`; atomic rename+dir-fsync terminal publication; fail-closed on unreadable records |
| `execution_indeterminate` | status `3` or status `5`, distinguished by whether a probe was attempted |
| `effect_unconfirmed` | status `5` |
| Live owner (`in_progress`) | status `4` (`IN_PROGRESS`), non-terminal, `retry_safe = false` |
| Owner liveness unknown | status `6` (`OWNER_LIVENESS_UNDETERMINED`), `retry_safe = false` |
| Post-crash reconciled target state | status `7` (`RECONCILED_CONFIRMED`), terminal, `retry_safe = false`, `unestablished: ["execution_cardinality"]` |
| Mechanism-named pre-invocation refusals (`refuse_action`, `refuse_authorization`, etc.) | status `2` (`REFUSED`, reserved — no emission path in this revision). Single signed pre-invocation status on the wire; the gateway MUST emit it only before invocation and retain the specific refusal reason locally. |
| `retry_safe = false` | derived, not carried: every non-`2` status forbids re-invoking the effect |
| Authenticated reconciliation | `reconcile_fn` on the DEAD path only, promoting to status `7` on confirmed state or status `5` otherwise |

## 5. Relation to Existing Work

`draft-morrison-ot-command-authority-03` addresses OT command authority boundaries complementing Section 1.3. `draft-garg-agentproto-authorization-freshness-01` addresses authorization freshness and checkpoint signaling complementing Section 2.7.

`draft-lee-orprg-permit-receipts-00` (Y. B. Lee, Meridian Verity Group, 4 June 2026, expired 6 December 2026, intended status Standards Track) covers permit-before-commit authorization. `draft-madaras-preauth-receipts-00` (T. Madaras, P. Estis, 3 December 2025, expired 6 June 2026, intended status Experimental) specifies a pre-execution authorization receipt and is cited as expired Informative prior art only. All cited drafts are Individual Submissions; none is adopted by a working group or superseded by this document.

## 6. Security Considerations

- **Selective ACK Suppression:** An RF adversary selectively jamming only the return receipt frame to bait blind retries is defeated by durable atomic `IN_FLIGHT` claims, derived `retry_safe = false`, and identical-nonce replay.
- **Ownership Fencing, PID Namespace, and Compact vs. JSON Evidence:** Owners MUST be written inside the atomically linked claim; liveness probes MUST observe the claimer's process namespace; status `7` ensures even compact `MB1` verifiers distinguish state convergence from observed single execution.
- **Cross-Caller Confidentiality and Reply Swapping:** Receipts bind `nonce_digest` and `request_digest` (committing `caller_id`), rejecting swapped replies and cross-caller disclosures.
- **Hardware-Backed Ed25519 Keys and Physical/RF Hardening:** Use PIN-gated Ed25519-capable secure elements (e.g., NXP SE050 or TPM 2.0 with Ed25519) — NEVER P-256-only chips such as Microchip ATECC608B for Ed25519. Broadcast `MR1` tombstones on radio loss/theft. Combine protocol security with directional Yagis, 902–928 MHz cavity bandpass filters, local RSSI jamming alarms, minimum TX power, locked JTAG/SWD, signed bootloaders, and tamper-switched NEMA enclosures.

## 7. Companion and Future Work

1. **Multi-mesh zone-border handoff.** Route-less 3-part addresses (`name.system.suffix`) and dual-homed zone-border gateways are outside this document.
2. **Semantic voice terminals.** Pairing `MBX-RECEIPT-v1` with local speech tools inside the same MTU is outside this document.

## Appendix A. Non-Normative Implementation Note

Linux probes read kernel `boot_id` and `/proc/<pid>/stat` field 22 (parsing `comm` from the last `')'`). Windows probes read system boot time and process creation time, treating exited processes as `DEAD`. Atomic Phase 1 claims write complete JSON to a sibling temp file, `fsync`, publish via `os.link(tmp, rec_path)`, unlink `tmp`, and handle `FileExistsError` by re-entering existing-record inspection.

## Appendix B. Normative Test Vectors

Canonical `-00` request (`247 B` JCS) and `status_code = 1` (`693 B` JSON / `173 B` `MB1`) vectors remain byte-identical, joined in `-01` by normative `status_code = 7` (`713 B` JSON / `168 B` `MB1`) and `MR1` (`109 B` inner / `125 B` total) vectors in `dist/draft-kintzele-agentproto-lora-idempotent-mailbox-01.xml` and verified by `tests/test_agentproto_lora_idempotent.py`.

## Acknowledgments

I. Schrock (EMILIA Protocol, Inc.) identified the owner-liveness requirement, the `IN_PROGRESS` state, the rule that an indeterminate outcome sets `retry_safe` to false, the RFC 8785 canonical JSON and test-vector specification requirements, and the directory `fsync(2)` and unreadable-record storage durability requirements.

A. Akhtanin (Radiolaria) identified the offline JSON verifier semantic-consistency requirement binding a carried `retry_safe` field to the signed `status_code`, and contributed the B1-6 swapped-reply correlation test.

N. M. Kornoelje independently reproduced the `-00` Appendix B cryptographic and `MB1` wire vectors, highlighted the transport-independent receipt-recovery model, identified the evidentiary distinction between directly observed execution cardinality and post-crash state convergence (`status_code = 7`), and motivated the normative field-level schemas and `issued_at` / `issued_at_epoch` cross-field validation rules.

M. Sadiku contributed the independent concurrent-duplicate fault-injection regression test and pre-claim publication race analysis motivating the atomic `link(2)` Phase 1 claim hardening.

S. Kumon (Ise), A. Garg, and K. Elekula contributed to the `agentproto` B1 outcome-check convergence separating execution authorization from outcome-receipt retrieval, retrieval-denial non-inference, cross-interruption correlation continuity, and cross-caller confidentiality.
