# WO-178 completion report

## 1. Status

COMPLETE

## 2. Files changed

| Path | Action | Lines added / removed |
|---|---|---|
| `docs/draft-kintzele-agentproto-lora-idempotent-mailbox-01.md` | CREATE | +262 / -0 |
| `scripts/agentproto_lora_idempotent_demo.py` | MODIFY | +751 / -95 (`git diff --numstat`) |
| `tests/test_agentproto_lora_idempotent.py` | MODIFY | +411 / -40 (`git diff --numstat`) |
| `tests/test_agentproto_draft_contract.py` | CREATE | +96 / -0 |
| `docs/WO-178_COMPLETION_REPORT.md` | CREATE | +227 / -0 |
| `README.md` | APPEND | +4 / -0 (`git diff --numstat`) |

`docs/draft-kintzele-agentproto-lora-idempotent-mailbox-00.md` was not modified.

## 3. `git status --porcelain` output

`out.json`, `out2.json`, `scripts/__pycache__/`, and `tests/__pycache__/` were removed before this command. They are not source.

```
 M README.md
 M scripts/agentproto_lora_idempotent_demo.py
 M tests/test_agentproto_lora_idempotent.py
?? docs/WO-178_COMPLETION_REPORT.md
?? docs/draft-kintzele-agentproto-lora-idempotent-mailbox-01.md
?? tests/test_agentproto_draft_contract.py
```

## 4. G1–G6 output

Commands run from `C:\Users\jkintzele\Documents\aix-core-cleanroom` with `PYTHONDONTWRITEBYTECODE=1`. `python` was Python 3.14.5 at `C:\Users\jkintzele\AppData\Local\Python\pythoncore-3.14-64\python.exe`.

### G1

```
..............................................................           [100%]
62 passed in 45.51s
```

Command: `python -m pytest tests -q --tb=line`

### G2

```
['byte_budget', 'inner_signed_payload_bytes', 'inner_signed_payloads_byte_identical', 'intermesh_frame_total_bytes', 'intermesh_header_bytes', 'internet_connected', 'live_claim_test', 'lora_mtu_limit_bytes', 'offline_json_verification', 'offline_wire_verification', 'outer_frames_differ_only_in_seq_id', 'probe_failure_test', 'protocol', 'receipt_format', 'restart_test', 'sample_signed_receipt', 'tx1_executed_once', 'tx1_outer_seq_id', 'tx1_receipt_dropped_in_rf', 'tx1_side_effect_count', 'tx2_outer_seq_id', 'tx2_retransmit_replayed_from_ledger', 'tx2_side_effect_count', 'tx3_conflict_detail', 'tx3_mutated_nonce_conflict_blocked', 'tx3_side_effect_count_after_conflict', 'wire_magic']
{'inner_signed_payload_bytes': 173, 'intermesh_frame_total_bytes': 189, 'in_progress_inner_bytes': 109, 'in_progress_total_bytes': 125, 'mtu_limit_bytes': 200}
{'child_exit_code': 86, 'owner_pid_reused': False, 'liveness_verdict': 'dead', 'status_code': 3, 'policy_outcome': 'OUTCOME_UNKNOWN', 'unestablished': ['outcome'], 'handler_reexecuted_after_crash': False, 'verified_offline': True}
```

`crash_recovery_test` is not present. The in-process key was removed. The updated test reads `restart_test`.

### G3

```
stable True
```

### G4

```
budget OK
```

### G5

`out.json`, `out2.json`, and `__pycache__` directories were removed before this command.

```
 M README.md
 M scripts/agentproto_lora_idempotent_demo.py
 M tests/test_agentproto_lora_idempotent.py
?? docs/WO-178_COMPLETION_REPORT.md
?? docs/draft-kintzele-agentproto-lora-idempotent-mailbox-01.md
?? tests/test_agentproto_draft_contract.py
```

### G6

```
```

Command: `git diff --stat -- docs/draft-kintzele-agentproto-lora-idempotent-mailbox-00.md`

The command printed no lines.

## 5. Byte budget

From G2 / G4, re-derived by the harness, not copied from `-00` prose:

- `45 + 64 + 64 = 173` inner signed terminal payload
- `16 + 173 = 189` terminal frame
- `45 + 0 + 64 = 109` inner `IN_PROGRESS` payload (`result_len = 0`)
- `16 + 109 = 125` `IN_PROGRESS` frame

`mtu_limit_bytes` is 200. Inner fixed prefix is 45 bytes: `MB1` (3) + status (1) + `execution_seq` (4) + `issued_at_epoch` (4) + nonce prefix (16) + request prefix (16) + `result_len` (1). Signature is 64 bytes. The 64-byte garden result is `Garden: Night Tent 68F VPD 1.05 | Fan A1=ON Flood A7=09:00,17:00`.

## 6. Status decision table

| Code | How a path reaches it | Test |
|---|---|---|
| `1` `EXECUTED_ONCE` | New nonce, no ledger row, handler returns. Also: owner verdict `dead` and `reconcile_fn` returns a string. Promoted state is `COMPLETED`. Replayed later from the ledger. | `test_lost_receipt_retransmit_and_crash_recovery_invariants` (first transmission); `test_subprocess_restart_with_probe_confirming_promotes_to_completed`; `test_crash_after_claim_with_read_only_device_reconciliation`; `test_in_progress_is_non_terminal_and_wire_smaller` (retry after the handler returns) |
| `2` `REFUSED` | RESERVED — no code path; must not be invented. | none |
| `3` `OUTCOME_UNKNOWN` | Existing `IN_FLIGHT`, verdict `dead`, `reconcile_fn` is `None`. | `test_subprocess_restart_reports_indeterminate_without_device_claim`; `restart_test` inside `run_demo()`; `test_reused_pid_is_not_mistaken_for_live_owner` |
| `4` `IN_PROGRESS` | Existing `IN_FLIGHT`, verdict `live`. JSON is returned. Ledger stays `IN_FLIGHT` with no receipt. | `test_live_claim_returns_in_progress_and_never_claims_device_state`; `test_in_progress_is_non_terminal_and_wire_smaller`; `live_claim_test` inside `run_demo()` |
| `5` `EFFECT_UNCONFIRMED` | Existing `IN_FLIGHT`, verdict `dead`, and the probe raises, times out by raising, or returns `None`. The exception does not leave `process_request`. | `test_restart_with_failing_probe_reports_effect_unconfirmed` (raise); `test_restart_with_none_probe_reports_effect_unconfirmed` (`None`) |
| `6` `OWNER_LIVENESS_UNDETERMINED` | Existing `IN_FLIGHT`, probe returns `undetermined` or raises. | `test_liveness_undetermined_when_probe_unavailable`; `probe_failure_test` inside `run_demo()` (raising probe, `exception_escaped` false) |

Other cells: no ledger row runs the handler once (status `1`). A terminal row with a receipt is replayed and does not call the handler (`tx2` in `run_demo()`). A terminal row missing `receipt` or `compact_wire_hex` raises `OfflineVerificationError` and does not emit `receipt_retained`. A non-`IN_FLIGHT` non-terminal state raises `OfflineVerificationError`. `LIVE` and `UNDETERMINED` do not call `reconcile_fn`.

## 7. Mutation evidence

Each edit was one textual change in `scripts/agentproto_lora_idempotent_demo.py`, then `python -m pytest <node ids> -q --tb=line`. The file was restored afterward (`source bytes equal to the pre-mutation bytes`). Pid values and epochs in M3 vary per process and are not repeated here.

| # | Edit | Observed |
|---|---|---|
| M1 | `probe_owner_liveness` body replaced with `return "dead"` | exit 1. `test_live_claim_returns_in_progress_and_never_claims_device_state`. `AssertionError: 3 != 4` |
| M2 | same function replaced with `return "live"` | exit 1. `test_subprocess_restart_reports_indeterminate_without_device_claim` and `test_subprocess_restart_with_probe_confirming_promotes_to_completed`: `AssertionError: 'live' != 'dead'`. `test_restart_with_failing_probe_reports_effect_unconfirmed`: `AssertionError: 4 != 5` |
| M3 | deleted `owner["start_ticks"] = ticks if isinstance(ticks, int) else None` | exit 1. `test_reused_pid_is_not_mistaken_for_live_owner`. `AssertionError: 'start_ticks' not found in {host, boot_id, pid, claimed_at_epoch}` |
| M4 | deleted `"unestablished": list(unestablished)` from the JSON receipt builder | exit 1. `test_receipt_missing_unestablished_field_is_rejected`: `KeyError: 'unestablished'` at `del broken["unestablished"]`. `test_restart_with_failing_probe_reports_effect_unconfirmed`: `KeyError: 'unestablished'` |
| M5 | `RESULT_TEXT_OUTCOME_UNKNOWN = "device left alone"` | exit 1. `test_no_outcome_asserts_physical_device_state`. `AssertionError: 'device left alone' unexpectedly found` and the scanned status-3 receipt contains `"result_summary": "device left alone"`. The rest of that E-line is the scanned blob; its signatures change every run. |
| M6 | `persist_in_progress_as_terminal = True` | exit 1. `test_live_claim_returns_in_progress_and_never_claims_device_state`. `AssertionError: 'IN_PROGRESS' != 'IN_FLIGHT'` |

M4's T9 fails on the missing key before it reaches the verifier message. The required tests still fail. They are not vacuous: a builder that emits the field passes, and deleting the field fails both tests.

**Architect's note (out-of-band review, 2026-11-28).** M6 no longer maps to a code hook and cannot be re-run as written. The out-of-band review removed the `persist_in_progress_as_terminal` branch from `process_request` in its entirety, because a reference implementation that ships a switch capable of violating its own MUST is a defect in the artifact, not a useful mutation target. The same review removed `simulate_crash_after_claim`, a dead parameter on the public signature that no test used and that reproduced the original trap: an in-process "crash" leaves a LIVE owner, so a retry returns `IN_PROGRESS`. M1-M5 remain reproducible against the shipped source. The M6 row is retained as written because it records what the executor actually observed, not because the hook still exists. To confirm the removal did not weaken the suite, injecting a status-4 persistence at the same decision point still fails `test_live_claim_returns_in_progress_and_never_claims_device_state`.

## 8. Assertion changes

`189` / `173` assertions in `test_lost_receipt_retransmit_and_crash_recovery_invariants` were not edited.

### `test_lost_receipt_retransmit_and_crash_recovery_invariants`

Old:

```
self.assertEqual(cr["ledger_state_after_restart_retry"], "OUTCOME_UNKNOWN")
self.assertEqual(cr["policy_outcome"], "OUTCOME_UNKNOWN_LEAVE_DEVICE_ALONE")
self.assertEqual(cr["status_code"], STATUS_OUTCOME_UNKNOWN)
self.assertTrue(cr["side_effect_count_unchanged"])
self.assertTrue(cr["verified_offline"])
```

New: `restart_test["child_exit_code"] != 0`, `liveness_verdict == "dead"`, `status_code == STATUS_OUTCOME_UNKNOWN`, `unestablished` contains `outcome`, `handler_reexecuted_after_crash` is false, `verified_offline` is true, and the serialized restart record does not contain `device left alone`. The same test also checks `probe_failure_test` for status `6`, `owner_liveness`, and `exception_escaped == false`.

Why stronger: the old asserts accepted an in-process exception whose owner was still alive, and they required a policy string that states the device was left alone. The new asserts require a child process that actually exited, a dead verdict, a named outcome deficiency, and no physical-state phrase.

### `test_crash_after_claim_with_read_only_device_reconciliation`

Old: `assertRaises(RuntimeError)` around `simulate_crash_after_claim=True` on the same bridge, then that bridge's retry is `COMPLETED` / `RECONCILED_AFTER_RESTART` / status `1`, with `side_effect_count == 0` and offline verification succeeding.

New: a child process claims and exits `86`, the handler marker is absent, the parent verdict is `dead`, and the same promotion asserts hold, plus `unestablished == []`.

Why stronger: promotion is allowed only after the claiming process has exited. The old same-process path now correctly returns `IN_PROGRESS` and cannot reach `RECONCILED_AFTER_RESTART` unless liveness is forced.

## 9. Citation verification

Fetched with `urllib.request` on this sitting. HTTP status is the response status. Header lines are the first non-blank lines of the body.

### `draft-schrock-kintzele-grid-curtailment-00`

- URL: `https://www.ietf.org/archive/id/draft-schrock-kintzele-grid-curtailment-00.txt`
- HTTP status: `200`
- Header:

```
Network Working Group                                         I. Schrock
Internet-Draft                                     EMILIA Protocol, Inc.
Intended status: Informational                             J. D Kintzele
Expires: 22 February 2027                               J Diesel NY, LLC
                                                          21 August 2026
```

### `draft-lee-orprg-permit-receipts-00`

- URL: `https://www.ietf.org/archive/id/draft-lee-orprg-permit-receipts-00.txt`
- HTTP status: `200`
- Header:

```
Network Working Group                                          Y. B. Lee
Internet-Draft                                     Meridian Verity Group
Intended status: Standards Track                             4 June 2026
Expires: 6 December 2026
```

### `draft-madaras-preauth-receipts-00`

- URL: `https://www.ietf.org/archive/id/draft-madaras-preauth-receipts-00.txt`
- HTTP status: `200`
- Header:

```
Network Working Group                                         T. Madaras
Internet-Draft                                                  P. Estis
Intended status: Experimental                      GuardSuite, VXMSecure
Expires: 6 June 2026                                     3 December 2025
```

These match Appendix A of the workorder. Madaras shows the document name on the following lines: `PRE-RCT: Pre-Execution Authorization Receipt Format` / `draft-madaras-preauth-receipts-00`.

## 10. Covering-note line for Iman

The internal working revision I called -02 is this file, `draft-kintzele-agentproto-lora-idempotent-mailbox-01`: nothing has been uploaded, so the existing `-00` text stays the prior unreviewed copy and the wire revision is `-01`.

## 11. Objections

A handler exception inside a process that is still alive leaves the claim `IN_FLIGHT`. A retry then returns `IN_PROGRESS` rather than status `3`. The pinned table keys off liveness, and that process is live, so I did not close the claim from the exception. The retry does not call the handler again.

A reconciliation callable that never returns blocks `process_request`. `TimeoutError` and every other exception become status `5` and do not escape. I did not add a watchdog thread. The order allows `subprocess` and does not name a deadline argument.

On this Windows host, `NtQuerySystemInformation` class 3 returns `0xC0000004` for a buffer larger than 48 bytes and returns a stable boot FILETIME for a 48-byte buffer. That value is the machine-instance identifier. Linux `/proc` parsing is implemented, including a `comm` field that contains `)`, and an exited or zombie state is not treated as live. The normative draft does not name either operating system. A probe aimed at a different PID namespace can still classify a running owner as dead; the security section says the probe has to run where the claimer is visible. The start discriminator does not fix the wrong namespace.

`receipt_retained` is in the closed vocabulary. A terminal file that has no receipt raises `OfflineVerificationError` and is not overwritten. A JSON parse error still propagates from `json.loads`. I did not invent a status for a corrupt file.

Status `2` stays reserved. There is no refusal emitter.

## 12. Not done

Linux G1: `NOT RUN (no Linux host)`. The subprocess path uses `subprocess`, `os._exit`, and `O_EXCL` only. It was executed on Windows.

No commit, tag, push, or branch. Section 0.4 forbids them. The restart test is in the working tree. Iman asked for a commit; this seat did not make one.

No email, list post, or Datatracker upload.

`simulate_crash_after_claim` still raises inside the same process. A retry on that process is `IN_PROGRESS`. The public demo uses `--claim-and-die` instead.
