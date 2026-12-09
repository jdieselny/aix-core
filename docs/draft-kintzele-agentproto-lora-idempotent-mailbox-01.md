# Network Working Group: `agentproto`

**Internet-Draft:** `draft-kintzele-agentproto-lora-idempotent-mailbox-01`
**Working Group:** `agentproto` is an active IETF Working Group. This document is an individual submission offered to that group.
**Intended status:** Informational
**Authors:** J. D. Kintzele (J Diesel NY, LLC); Agent Smith (A:iX / Continuum)
**Date:** 28 November 2026
**Expires:** 28 May 2027

This cut is the first revision after review comments from I. Schrock. Nothing in this filename has been uploaded. The document name and this filename are both `draft-kintzele-agentproto-lora-idempotent-mailbox-01`.

---

# Crash-Safe Idempotent Agent Mailbox Receipts over Sub-200-Byte Lossy RF Links (`MBX-RECEIPT-v1`)

## Abstract

This document specifies a deterministic, fail-closed agent mailbox retry and receipt recovery protocol (`MBX-RECEIPT-v1` / binary wire format `MB1`) for autonomous agents and human-to-agent terminals operating over ultra-low-bandwidth, high-packet-loss, air-gapped radio links (such as 915 MHz ISM LoRa / Meshtastic `LongFast` with a strict `<= 200-byte` payload MTU) without Internet or DNS availability.

The gateway claims each operation durably (`IN_FLIGHT`) before invoking the execution handler. A later copy of the same request returns one of six statuses: `EXECUTED_ONCE`, `REFUSED`, `OUTCOME_UNKNOWN`, `IN_PROGRESS`, `EFFECT_UNCONFIRMED`, or `OWNER_LIVENESS_UNDETERMINED`. When the executor cannot observe the endpoint, the receipt makes no claim about the physical device.

## Requirements Language

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in BCP 14 [RFC2119] [RFC8174] when, and only when, they appear in all capitals, as shown here.

This document is an Internet-Draft. Internet-Drafts are working documents valid for a maximum of six months and may be updated, replaced, or obsoleted by other documents at any time. It is inappropriate to use Internet-Drafts as reference material or to cite them other than as "work in progress."

## 1. Live Single-Mesh 915 MHz LoRa Baseline and Worked Example

Over a 915 MHz LoRa mesh (`SF11` / `BW 250 kHz`, `LongFast`), effective payload MTU is constrained to about 200 bytes per frame. Half-duplex airtime collisions routinely drop return packets after the target gateway has already executed the requested operation.

### 1.1 Production Single-Mesh Trace

Captured live on **2026-11-22T19:27:37Z** between an enrolled handheld radio (`!f670183c`, Curve25519 PKC Direct Message) and the Watchtower gateway via WeedStation (`!f66f23e0`, 915 MHz LoRa base bridge over LAN TCP `:4403`):

```json
{"ts": "2026-11-22T19:27:37.426469+00:00", "direction": "rx", "from_id": "!f670183c", "to_id": "!f66f23e0", "pki": true, "auth": "AUTHORIZED_PKI_DM", "snr": 3.75, "rssi": -83, "text": "!garden"}
{"ts": "2026-11-22T19:27:37.439222+00:00", "direction": "tx", "tier": "tier1_garden", "to_id": "!f670183c", "text": "Garden: Night Tent 68F VPD 1.05 | Fan A1=ON Flood A7=OFF"}
```

- Ingress authentication is a Curve25519 public-key encrypted direct message (`pki=true`). Unencrypted public Channel-0 broadcasts (`to_id="^all"`) fail closed with `BROADCAST_IGNORED`.
- Gateway turnaround in this trace is **12.75 ms** (`19:27:37.426469Z` to `19:27:37.439222Z`), with no Internet dependency.
- The telemetry text is **56 bytes** of UTF-8. Wrapped as a signed `MB1` receipt inside an `InterMeshFrame`, the terminal frame in the worked example is **189 bytes** (`16` byte transport header + `173` byte signed receipt).

## 2. Claim, Execute, and Reconcile

### 2.1 The Crash-Window Hazard

If a gateway executes a handler before writing a durable idempotency record, a power loss between the handler and the ledger lets a later retry execute the handler again.

If a gateway rejects every previously seen nonce with a generic replay error, a client whose return frame was dropped cannot recover the receipt and cannot learn whether an outcome was recorded.

### 2.2 Durable Claim

For every accepted signed request:

- `nonce_digest = SHA-256(UTF-8(nonce))`
- `request_digest = SHA-256(canonical JSON of {caller_id, action, params, nonce})`

After the caller's Ed25519 signature is verified, including the RFC 8032 small-order and `S < L` checks, the gateway MUST create `ledger/{nonce_digest}.json` with `O_CREAT|O_EXCL` and `fsync` before `handler()` is invoked. The new record's state is `IN_FLIGHT`. The same create carries the owner identity in Section 2.3. A claim without an owner MUST NOT be written.

`REFUSED` (status `2`) is reserved for a pre-invocation refusal. This revision does not define an emission path for status `2`. Implementations MUST NOT reuse status `2` for another meaning. A replay of a stored `REFUSED` returns that same refusal. A corrected request requires a new nonce. Because status `2` means the handler was not called, submitting the effect again is possible only under that new nonce.

### 2.3 Owner Liveness

A non-terminal claim MUST carry an owner identity sufficient to distinguish a live owner from an abandoned claim across a restart. The identity MUST bind at least:

1. a machine-instance identifier that changes across a reboot of that machine,
2. a process identifier, and
3. a process-start discriminator that defeats reuse of the process identifier.

On an existing non-terminal claim, the executor MUST determine liveness and MUST take exactly one branch:

| Condition | Verdict | Next status |
|---|---|---|
| Machine-instance identifier differs from the executor now running | DEAD | Reconciliation, Section 2.4 |
| Same machine, process identifier is not a live process | DEAD | Reconciliation, Section 2.4 |
| Same machine, process identifier is live, start discriminator differs | DEAD | Reconciliation, Section 2.4 |
| Same machine, process identifier is live, start discriminator matches | LIVE | `IN_PROGRESS` (status `4`) |
| The probe cannot be performed, or it returns an error | UNDETERMINED | `OWNER_LIVENESS_UNDETERMINED` (status `6`) |

The liveness determination itself is evidence and MUST be recorded, including when it could not be performed. Status `6` records that failure in `unestablished`. The executor MUST NOT guess that an owner is dead when the probe failed.

A LIVE result is not a receipt and is not a terminal ledger state. The executor MUST NOT invoke `handler()` again, MUST NOT write status `4` as a terminal record, and MUST NOT put a result string on the wire (`result_len` MUST be `0`). The JSON form, when produced, carries `unestablished` containing `outcome` and `device_state` and is not persisted. Re-submitting the identical request is how a client polls past `IN_PROGRESS`.

A process that has exited is not a live owner, whether or not its old identifier is still observable. The concrete operating-system probe is an implementation detail. It MUST NOT be required by the normative rules in this section. One implementation is described in Appendix A.

### 2.4 Retry, Reconciliation, and the Six Statuses

`status_code` is one octet in `MB1`. It is the coarse projection of the outcome. `retry_safe` is not a wire field. It is derived: the value is true only for status `2`. Every other status forbids invoking the effect again under a new nonce. A carried boolean in the transport header would be unauthenticated, and the inner payload has no spare octet for it.

Re-submitting the identical request — the same nonce and the same payload — is always permitted and is idempotent. `retry_safe = false` does not tell the client to go silent. It forbids a new nonce for the same effect. A lost return frame is recovered by sending the same request again.

| Code | Name | Terminal | Meaning | Effect under a new nonce |
|---|---|---|---|---|
| `1` | `EXECUTED_ONCE` | yes | The handler ran once, or a dead owner's claim was reconciled to a confirmed result. The signed outcome is retained and replayed. | Do not invoke the handler again. |
| `2` | `REFUSED` | yes | Reserved. Pre-invocation refusal. The handler was not called. | Only after a new nonce, once the refusal cause is fixed. |
| `3` | `OUTCOME_UNKNOWN` | yes | The owner is dead and no reconciliation probe is configured. Whether the effect occurred cannot be established. | Forbidden. |
| `4` | `IN_PROGRESS` | no | The claim is owned by a live executor. No outcome exists. The status carries no device claim. | Forbidden. Poll with the same nonce. |
| `5` | `EFFECT_UNCONFIRMED` | yes | The owner is dead. A reconciliation probe was attempted and did not confirm (empty result, exception, or timeout). | Forbidden. |
| `6` | `OWNER_LIVENESS_UNDETERMINED` | yes | The executor could not determine whether the claiming owner is alive. | Forbidden. |

A digest mismatch on any stored state fails closed with `NONCE_CONFLICT`. The handler is not called.

On DEAD, `reconcile_fn` is authoritative only when it returns a confirmed result. That result promotes the record to `COMPLETED` with status `1` and `policy_outcome = "RECONCILED_AFTER_RESTART"`. A probe that returns no result, raises, or times out becomes status `5`. The probe exception MUST NOT escape to the caller. Status `3` is used only when no probe is configured. Reconciliation MUST NOT run on a LIVE or UNDETERMINED verdict.

`IN_PROGRESS` uses a fixed empty result. The other non-confirming statuses use short fixed tokens that name the deficiency (`indeterminate`, `effect unconfirmed`, `owner liveness undetermined`). None of those tokens states the endpoint's physical condition.

### 2.5 What Could Not Be Established

Every `MBX-RECEIPT-v1` JSON record contains `unestablished`, a list of strings from this closed vocabulary:

| Token | Meaning |
|---|---|
| `owner_liveness` | Could not establish whether the claiming executor is alive |
| `device_state` | Could not observe the endpoint |
| `outcome` | Could not establish whether the effect landed |
| `receipt_retained` | A prior receipt existed but could not be read back |
| `reconciliation` | A probe was attempted and did not confirm |

The field is always present. On status `1` it is an empty list. It is never omitted. Absence of the field MUST fail verification with a contract error. A missing list MUST NOT be read as "every constraint was established."

Status `3` MUST include `outcome`. Status `5` MUST include `reconciliation` and `device_state`. Status `6` MUST include `owner_liveness`. Status `4` MUST include `outcome` and `device_state` in the JSON form.

`MB1` cannot carry the list. A verifier holding only the compact `MB1` form MUST NOT conclude that any specific constraint was established. The status octet is the coarse projection. The named list lives in the JSON record.

### 2.6 Offline Verification

With no Internet or DNS, the client verifies the receipt against the gateway's pinned 32-byte Ed25519 public key:

1. Reject a 32-byte public key or signature `R` encoding that is one of the ten `y < p` encodings of the Ed25519 8-torsion subgroup. Those ten are the eight canonical encodings plus the two non-canonical `x = 0` encodings whose sign bit is set (RFC 8032, Section 5.1.3). Also reject an encoding whose `y` coordinate is greater than or equal to `p`. Require `0 <= S < L` (RFC 8032).
2. Verify the 64-byte Ed25519 signature over the `MB1` body, or over the canonical `MBX-RECEIPT-v1` JSON with the signature member removed.
3. Verify `nonce_digest` and `request_digest` against the request that was sent.
4. On the JSON form, require `unestablished` to be present as a list before treating the record as well-formed.
5. Read `status_code` and require a recognized status value (`1` through `6`). Derive `retry_safe` from that signed `status_code`. If the JSON record also carries `retry_safe`, require a Boolean value consistent with that derivation and fail verification otherwise. Do not accept a transport-header bit as a substitute.

## 3. `MBX-RECEIPT-v1` Wire Format

Gateway mailbox receipts use **`MBX-RECEIPT-v1`** in JSON and **`MB1`** on the wire so they do not collide with EMILIA's `EP-RECEIPT-v1` authorization envelope.

### 3.1 Outer Header and Inner Payload

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|   Ver/Flags   |      TTL      |            seq_id             |  outer
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+  InterMeshFrame
|                          origin_hash                          |  16 bytes
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+  (!BBHIII)
|                         src_zone_hash                         |  seq_id is
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+  octets 2 and 3
|                         dst_zone_hash                         |
+---------------+---------------+---------------+---------------+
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

The inner field widths are `3 + 1 + 4 + 4 + 16 + 16 + 1 = 45` bytes before `result_text`, then `result_text`, then a 64-byte signature. Those widths match the `struct` packing in the reference harness.

Worked terminal receipt, 64-byte result text `"Garden: Night Tent 68F VPD 1.05 | Fan A1=ON Flood A7=09:00,17:00"`:

- Outer `InterMeshFrame` header: **16 bytes**
- Inner fixed fields: **45 bytes**
- Inner result text: **64 bytes**
- Inner Ed25519 signature: **64 bytes**
- Inner signed payload: `45 + 64 + 64 =` **173 bytes**, byte-identical across retransmission of the same outcome
- Total frame: `16 + 173 =` **189 bytes**, 11 bytes under the 200-byte MTU ceiling

On retransmission the inner 173-byte payload is unchanged. Octets 2 and 3 of the outer header carry the new `seq_id`.

Non-terminal `IN_PROGRESS` sets `result_len` to 0. The inner payload is `45 + 0 + 64 =` **109 bytes**. The total frame is `16 + 109 =` **125 bytes**. That smaller frame is not a terminal receipt and does not replace the 189 / 173 terminal budget.

## 4. Conformance to GRACE Section 7

`draft-schrock-kintzele-grid-curtailment-00`, Section 7, states:

> If invocation begins and the result is lost, malformed, or raises an exception, the executor MUST return execution_indeterminate, preserve or burn the reservation, set retry_safe to false, and MUST NOT blindly invoke the effect again. Authenticated reconciliation is required.

> Pre-invocation failures use a mechanism-named refusal such as refuse_action, refuse_action_not_active, refuse_outside_envelope, refuse_outcome_policy, refuse_authorization, or refuse_adapter_unavailable. Post-invocation evidence failures use effect_unconfirmed and are not retry authorization.

The same section requires the execution idempotency key to bind the action identifier and the action digest, and it requires the shared store to be durable, atomic, and ownership-fenced.

| GRACE Section 7 | `MBX-RECEIPT-v1` |
|---|---|
| Execution idempotency key binding action id + digest | `request_digest` + `nonce_digest` pair |
| Durable, atomic, ownership-fenced store | `O_CREAT\|O_EXCL` + `fsync` claim carrying `owner` |
| `execution_indeterminate` | status `3` or status `5`, distinguished by whether a probe was attempted |
| `effect_unconfirmed` | status `5` |
| Mechanism-named pre-invocation refusals (`refuse_action`, `refuse_authorization`, etc.) | status `2` (`REFUSED`, reserved — no emission path in this revision). Single signed pre-invocation status on the wire; the gateway MUST emit it only before invocation and retain the specific refusal reason locally. |
| `retry_safe = false` | derived, not carried: every non-`2` status forbids re-invoking the effect |
| Authenticated reconciliation | `reconcile_fn` on the DEAD path only |

The rule is the same and the domain is not. GRACE bounds a grid-curtailment action that has a human authorization and a settlement effect. This document bounds one agent mailbox operation on a lossy link whose entire frame must stay under 200 bytes and which has no separate back-channel. The evidence surface is smaller. That is why the named `unestablished` list exists: a missing observation has to stay visible instead of collapsing into a positive claim.

`retry_safe` is derived from `status_code` rather than carried as its own field. One octet is already the entire deficiency channel inside the signed body. A boolean placed in the unsigned transport header would not be covered by the `MB1` signature.

## 5. Relation to Existing Work

`draft-lee-orprg-permit-receipts-00` (Y. B. Lee, Meridian Verity Group, 4 June 2026, expires 6 December 2026, intended status Standards Track) covers permit-before-commit authorization: whether an effect is allowed to happen. This document covers a different question: whether a claimed mailbox operation ran once, and what the endpoint can state after a crash or a dropped return frame. The two failure modes are complementary. They do not overlap. Lee's draft expires on 6 December 2026; this citation is bounded by that date and does not treat the draft as work that remains current after its expiry.

`draft-madaras-preauth-receipts-00` (T. Madaras, P. Estis, 3 December 2025, expired 6 June 2026, intended status Experimental) specifies a pre-execution authorization receipt. It is cited here as Informative prior art only. It is expired. It is not a normative reference and it is not current work.

Both of those documents are Individual Submissions. Neither is adopted by a working group. Neither is superseded by this document.

This document does not claim to be the first to distinguish authorization from execution. The two citations above are earlier statements of the authorization side of that distinction.

## 6. Security Considerations

An `IN_FLIGHT` record that carries no owner is not ownership-fenced. A live handler and a crashed handler would then be the same bytes, and a retry could report a deficiency while the handler is still running. Implementations MUST write the owner in the same exclusive create as the claim.

A compact-only verifier that treats "no deficiency list" as success will hide the cases this format cannot carry. Verifiers that need the named list MUST use the JSON record. The status octet alone is not a list of established constraints.

PID-namespace mismatch is an implementation hazard. If the liveness probe cannot observe the claimer's process namespace, a still-running owner can look absent. The probe MUST run where the claiming executor is visible. A start-time discriminator prevents a recycled process identifier in the same namespace from being accepted as the original owner. It does not repair a probe pointed at the wrong namespace.

Status `4`, `3`, `5`, and `6` do not describe an unobserved physical condition. A receipt may repeat what a probe returned and may name what could not be established. It MUST NOT assert an unobserved physical state.

A client that mints a new nonce after status `3`, `4`, `5`, or `6` can invoke the effect a second time. Implementations and clients MUST treat those statuses as forbidding that new nonce. The allowed recovery is retransmission of the identical request.

## 7. Companion and Future Work

1. **Multi-mesh zone-border handoff.** The route-less 3-part address (`name.system.suffix`) and a dual-homed zone-border gateway between disjoint radio meshes are outside this document.
2. **Semantic voice terminals.** Pairing `MBX-RECEIPT-v1` with local speech tools can carry a short spoken request inside the same MTU. That pairing is not specified here.

## Appendix A. Non-Normative Implementation Note

This appendix is not a normative requirement. A Linux implementation can read the machine-instance identifier from the kernel boot identifier and the process-start discriminator from field 22 of the process stat file, parsing the command field from its last closing parenthesis so an embedded parenthesis does not shift later fields. A Windows implementation can use the boot time reported by the system and the process creation time as the start discriminator, and it can treat a process whose exit code is already set as not live.

Any error, a missing proc interface, an unreadable boot identifier, or an unparseable stat line returns UNDETERMINED. The same helper returns DEAD when the process is gone, has exited, or is still listed with a different start discriminator.

## Acknowledgments

I. Schrock (EMILIA Protocol, Inc.) identified the owner-liveness requirement, the `IN_PROGRESS` state, and the rule that an indeterminate outcome sets `retry_safe` to false.

A. Akhtanin (Radiolaria) identified the offline JSON verifier semantic-consistency requirement binding a carried `retry_safe` field to the signed `status_code`.

## Normative References

[RFC2119] Bradner, S., "Key words for use in RFCs to Indicate Requirement Levels", BCP 14, RFC 2119, March 1997.

[RFC8174] Leiba, B., "Ambiguity of Uppercase vs Lowercase in RFC 2119 Key Words", BCP 14, RFC 8174, May 2017.

[RFC8032] Josefsson, S. and I. Liusvaara, "Edwards-Curve Digital Signature Algorithm (EdDSA)", RFC 8032, January 2017.

## Informative References

[GRACE] Schrock, I. and J. D. Kintzele, "GRACE: Evidence-Bound Grid Curtailment Admission, Observation, and Single-Use Settlement", Work in Progress, Internet-Draft, draft-schrock-kintzele-grid-curtailment-00, 21 August 2026, expires 22 February 2027.

[LEE] Lee, Y. B., "Permit Receipts for Permit-Before-Commit Authorization of AI-Agent and Workload External Effects", Work in Progress, Internet-Draft, draft-lee-orprg-permit-receipts-00, 4 June 2026, expires 6 December 2026. Intended status: Standards Track.

[MADARAS] Madaras, T. and P. Estis, "PRE-RCT: Pre-Execution Authorization Receipt Format", Internet-Draft, draft-madaras-preauth-receipts-00, 3 December 2025, expired 6 June 2026. Intended status: Experimental. Informative prior art.
