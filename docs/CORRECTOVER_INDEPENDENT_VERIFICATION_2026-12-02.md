# Independent Verification & Vector Contribution — Correctover Corpora (2026-12-02)

- **Independent Verifier:** Justin D. Kintzele (J Diesel NY) — `aix-core` (`MBX-RECEIPT-v1` @ `1bfd668` + `GRACE-00`)
- **Date:** `2026-12-02`
- **Reproducible Harness:** `scripts/correctover_cross_check.py` + `tests/test_correctover_cross_check.py`
- **Hash-Locked Receipt JSON:** `docs/correctover_cross_check_receipt_2026-12-02.json`
- **CC0 1.0 Vector Contribution (`DATA-LICENSE` compatible):** `docs/correctover_verifier_divergence_rows_contribution.json` (`sha256:8755a663...46df`, original `5604dad` cut) and `docs/correctover_rows_contributed_v1.json` (`sha256:95192b7d4cc397aecf29f5100671a9792b204ea63efa3cc8f871b902bb48b8a9`, drop-in `rows.json`-schema cut for `34158b8`)

---

## 1. Pinned Upstream Coordinates (SHA-256 Verified, LF-Normalized)

| Repository | Commit | File | SHA-256 |
|---|---|---|---|
| `DSHCorrectover/verifier-divergence-corpus` | `5a67313` (superseded by `34158b8`) | `vectors.json` | `0c5174620a193e172937fe278ea84cbc14d89129d1d58c2503020c6cb9600a04` (historical pre-erratum lock) |
| `DSHCorrectover/verifier-divergence-corpus` | `5a67313` (superseded by `34158b8`) | `rows.json` | `c1de781c39e86fef0b44ef7772ab134a4f55cfbb67b45fe724757b7083255691` (historical pre-erratum lock) |
| `DSHCorrectover/verifier-divergence-corpus` | `5a67313` (superseded by `34158b8`) | `corpus-build.mjs` | `981ccb1d7e8b0f7c291f68b524fbf621e9f62ae54d509cddee9af2b74936071b` |
| `DSHCorrectover/verifier-divergence-corpus` | `34158b8` (v1.1 erratum, active) | `vectors.json` | `da9b75c282df76d737a0ada7d0eeb7df49f4480ab123e917eeac13d91a48df15` (matches `manifest.sha256`) |
| `DSHCorrectover/verifier-divergence-corpus` | `34158b8` (v1.1 erratum, active) | `rows.json` | `097176b2a9c8bd8b110b7d538914b12f90e50be5cfe7f16a09e476eb8cd04b96` (matches `manifest.sha256`) |
| `DSHCorrectover/correctover-recovery-admission` | `edae114` | `recovery-admission-v3-vectors.json` | `be82c7f79b104f0befd16e7e174cff616998fa9bf501d3cb5cf7e4e8e1e14eda` |
| `DSHCorrectover/correctover-recovery-admission` | `edae114` | `ecr/ecr-vectors-v1.json` | `6d1e9462c7d48f071c8701fdb95c4b33b17505be1211bd9d615bb68fb0d834ec` |
| `DSHCorrectover/correctover-recovery-admission` | `edae114` | `ecr/verify-binding.py` | `498f1fb8fcd9c882a49df909dcc8cd50efe3cf0515f9547175030bb2e15d79c6` |
| `DSHCorrectover/correctover-recovery-admission` | `edae114` | `verify-recovery.py` | `2506cac8ba2309ebcd6a935276b50b331af054c5171a40bfb3c41871db638d02` |

---

## 2. Part A — `DSHCorrectover/verifier-divergence-corpus` (`5a67313`)

### 2.1 Finding: Group-Order Constant Typo in `corpus-build.mjs:17`

`corpus-build.mjs` line 17 defines:
- `l = 2^252 + 27742317777372353535854737965820589843`

The true RFC 8032 Ed25519 group order is:
- `L = 2^252 + 27742317777372353535851937790883648493` (`diff = +2,800,174,936,941,350`).

Because `corpus-build.mjs` reduced `k = H(R || A || M) mod l_wrong`, `k_true mod ord(A)` was **non-zero** on 7 of the 11 rows in `rows.json` (`order2`, `order4 00..00`, all four `order8` rows, and `order4-noncanon edff..ff`). Additionally, `corpus-build.mjs:60,67` passed unmodified `MSG` instead of `Mv` to `noble` and `node:crypto`, and `SIG_ZERO = 00*64` uses `R = 00..00` (an order-4 point) rather than the identity `0100..00` (`SIG_ID_ZERO`).

### 2.2 Fixed-`L`, Fixed-Message (`S`-Swept) Exact-Equation Forgery Matrix (`11/11`)

Sweeping scalar `S = (S0 + n) mod L_TRUE` with `R = [S]B` until `k_true mod ord(A) == 0` keeps the base message **100% unmodified** (`msg_variant = null`, zero message tampering) and satisfies the exact uncofactored equation `[S]B == R + [k]A` for all 8 canonical torsion encodings and all 3 non-canonical `y >= p` encodings.

Measured verdicts across 6 verifiers on all 11 fixed-`L` `S`-swept vectors (`docs/correctover_verifier_divergence_rows_contribution.json`, CC0 1.0):

| Verifier | Accepted / 11 | Verdict Summary |
|---|---:|---|
| `@noble/curves` `2.4.0` (`default` / `zip215: true`) | **11 / 11** | Accepts all 8 canonical + all 3 non-canonical |
| `tweetnacl` | **11 / 11** | Accepts all 8 canonical + all 3 non-canonical (was `4/11` under wrong `l`) |
| `node:crypto` (Node `v24.14.1`, OpenSSL `3.5.5`) | **11 / 11** | Accepts all 8 canonical + all 3 non-canonical (was `0/11` in `rows.json`) |
| `openssl pkeyutl` CLI (Ubuntu, OpenSSL `3.0.13`) | **11 / 11** | Accepts all 8 canonical + all 3 non-canonical (was `2/8` + `3 null`) |
| `pyca/cryptography` `50.0.0` | **11 / 11** | Accepts all 8 canonical + all 3 non-canonical (was `2/8` + `3 null`) |
| `@noble/curves` `2.4.0` (`zip215: false`) | **0 / 11** | Rejects all 11 |
| `aix-core` `MBX-RECEIPT-v1` (`1bfd668`, RFC 8032 §8.8) | **0 / 11** | Rejects all 11 (`RSB`, `SIG_ID_ZERO`, `SIG_ZERO_00`); accepts honest prime-order signatures |

### 2.3 Erratum Replay (`34158b8`) & Drop-In `rows-contributed-v1`

- Upstream `DSHCorrectover/verifier-divergence-corpus @ 34158b8` confirmed and fixed all three findings (true RFC 8032 `L`, uniform `Mv` verification across `noble`/`node:crypto`/`openssl`, and identity-`R` `SIG_ZERO`).
- Independent replay of `node verify.mjs` on `34158b8` (LF-normalized checkout): **`HARD CHECKS ALL PASS`** (`manifest.sha256` matches `vectors.json` `da9b75c2...` and `rows.json` `097176b2...`, 8/8 `8P=I`, 8/8 cofactored equation, 8/8 `noble` + `tweetnacl` verdict replay). Recorded soft divergence datum: **`node:crypto` on Node `v24.14.1` / OpenSSL `3.5.5` accepts 8/8** where the recorded OpenSSL `3.5.8` environment rejects 8/8.
- **`docs/correctover_rows_contributed_v1.json`** (`sha256:95192b7d4cc397aecf29f5100671a9792b204ea63efa3cc8f871b902bb48b8a9`, CC0 1.0) packages the 11 fixed-`L` scalar-swept rows (rows `0..7` canonical + rows `8..10` non-canonical `y >= p`) in **100% drop-in `rows.json` schema**: exact 7 core keys (`cls`, `encoding`, `order`, `math_eq_rsb`, `msg_variant: null`, `enum_tries`, `sig_rsb_variant_hex`), `:ZERO` suffix matching `34158b8` identity-`R` `SIG_ZERO`, and live-measured verdict columns for `noble-2.4.0` (`default`, `zip215_false`, `zip215_true`), `tweetnacl`, `node-crypto(OpenSSL3.5.5)`, `pyca-50.0.0`, and `aix-core:mbx-receipt-v1(1bfd668)`. The earlier `5604dad` file (`docs/correctover_verifier_divergence_rows_contribution.json`, `8755a663...46df`) is retained unmodified so cited hashes remain valid.

---

## 3. Part B — `DSHCorrectover/correctover-recovery-admission` (`edae114`)

### 3.1 Independent Replay of Upstream Suites
- `verify-recovery.py recovery-admission-v3-vectors.json`: **576/576 PASS** (`14 ALLOW`, `550 REFUSES`, `6 HOLD`, `2 DOWNGRADE`, `4 ESCALATE`).
- `ecr/verify-binding.py`: **8/8 binding suite PASS**, **9/9 disposition suite PASS**; `--tamper` CAUGHT; `--tamper-disposition` CAUGHT; `--mutation-no-disposition` RED (load-bearing).

### 3.2 `RA3-0019` End-to-End Runtime Cross-Check (`IdempotentLoRaMailboxBridge`)
Using the exact `RA3-0019` `effective_args` (`{"amount":100,"op":"irreversible","to":"acct/main"}`, `args_digest = 6321040494e31371a2455df1f4af8309059841a9ba73f954ca6cd778de43e082`):
1. **Two distinct purchases with identical `args_digest`:** both execute cleanly (`side_effect_count = 2`) under distinct caller-bound `nonce_digest`s; replaying purchase 1 returns the retained `EXECUTED_ONCE` receipt (`retry_safe = false`) without a 3rd execution; widening `amount: 500` under purchase 1's nonce fails closed (`NONCE_CONFLICT`).
2. **Live owner window (`IN_PROGRESS`, status `4`):** fresh authorization during an active handler returns non-terminal `IN_PROGRESS` (`retry_safe = false`, `unestablished = ["device_state", "outcome"]`), `side_effect_count = 1`.
3. **Subprocess crash (`--claim-and-die`, `os._exit(86)`):** fresh authorization after a dead owner never re-executes `handler()`; yields `OUTCOME_UNKNOWN` (status `3`) without a probe, `EFFECT_UNCONFIRMED` (status `5`) on inconclusive probe, `OWNER_LIVENESS_UNDETERMINED` (status `6`) on probe error, and `EXECUTED_ONCE` (status `1`, `retry_safe = false`) when read-only reconciliation confirms the prior effect.

### 3.3 Orthogonal Two-Axis Cross-Check (`ECR-1..8` + `DISP-1..9`) — 3 Intentional Fail-Closed Divergences

Running all 17 ECR anchors through `evaluate_ecr_under_mbx_grace` (keeping **retained executor disposition** separate from **verifier check outcome**): **14/17 agree**, and **3 fail closed under `MBX-RECEIPT-v1` / `GRACE` where `ecr/verify-binding.py @ edae114` returns `IN_SCOPE`**:

1. **`DISP-5` (`executor_disposition: "reconciled"` admits unconditionally):**
   - `ecr/verify-binding.py:76` returns `True` (`IN_SCOPE`) on bare `"reconciled"` with no `reconciliation_outcome`.
   - Under `GRACE` (§10–11) and `MBX-RECEIPT-v1` (§2.4), external reconciliation confirming the effect occurred promotes to `EXECUTED_ONCE` (`retry_safe = false` -> `OUT_OF_SCOPE`), and inconclusive reconciliation stays `EFFECT_UNCONFIRMED` (`OUT_OF_SCOPE`). Only positive `reconciliation_outcome = "proven_not_committed"` clears the prior attempt. Bare `"reconciled"` fails closed (`unestablished: ["reconciliation_outcome"]`).
2. **`DISP-1` and `ECR-8` (`"absent"` / omitted `executor_disposition` admits without `completeness_scope` or non-omissible `unestablished`):**
   - `ecr/verify-binding.py:61-66` defaults omitted `executor_disposition` (when `already_executed` and `crash_window` are absent/false) to `"absent"` -> `IN_SCOPE`, and `DISP-1` admits `"absent"` without `completeness_scope = "single_domain_authoritative"` or `unestablished = []`.
   - Under `GRACE` (§12) and `MBX-RECEIPT-v1` (§2.5), omitted disposition and unscoped absence fail closed (`unestablished: ["completeness_scope", ...]`).
3. **Unconsumed `owner_alive` field (label-vs-raw contradiction probe):**
   - `DISP-2..4` carry `"owner_alive"`, but `ecr/verify-binding.py` never inspects it. Mutating `DISP-1` (`"absent"`) or `DISP-5` (`"reconciled"`) to carry `"owner_alive": true` still yields `IN_SCOPE` in `verify-binding.py`, whereas `evaluate_ecr_under_mbx_grace` fails closed with `owner-liveness-vs-disposition-mismatch`.

---

## 4. Reproduce Offline

```bash
# Self-contained offline run (fixed-L S-swept vectors + RA3-0019 runtime)
python3 scripts/correctover_cross_check.py

# Full 17-anchor ECR cross-check + verifier-divergence-corpus v1.1 replay with observed input provenance
# (exits non-zero if any read file hash differs from UPSTREAM_PINS)
python3 scripts/correctover_cross_check.py \
  --ra-dir /path/to/correctover-recovery-admission \
  --vdc-dir /path/to/verifier-divergence-corpus

python3 -m unittest tests/test_correctover_cross_check.py tests/test_agentproto_lora_idempotent.py tests/test_agentproto_draft_contract.py -v
```
