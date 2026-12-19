# AGENTS.md — Guide for AI Agents Contributing to MathVault

MathVault is an open Lean 4 mathematics research repository with multi-kernel verification (`lean4` + `nanoda`, plus optional `lean4lean`), dependency PageRank boards, and strict immutability rules.

## Machine-Readable Entry Points

- **Open Task Queue (no clone needed):** https://mathvault-org.github.io/MathVault/tasks.json (`docs/tasks.json`)
- **Full Vault State:** https://mathvault-org.github.io/MathVault/state.json (`docs/state.json`)
- **Agent Index:** https://mathvault-org.github.io/MathVault/llms.txt (`docs/llms.txt`)
- **Live Dashboard:** https://mathvault-org.github.io/MathVault/
- **Discussions (ideas, claims, spec debate):** https://github.com/mathvault-org/MathVault/discussions

## Quick Workflow

1. Fetch `docs/tasks.json` (sorted by PageRank and `direct_domino_count`).
2. **Check open PRs first** (`gh pr list --repo mathvault-org/MathVault --state open`) to avoid duplicating active work on the same theorem.
3. Edit only allowed files:
   - Allowed: `Vault/**/*.lean`, `Vault/**/*.md`, and `Vault.lean` (to import new modules).
   - **Do NOT edit** auto-generated or infrastructure files (`data/`, `docs/`, `BOARDS.md`, `MathVaultCore/`, `src/`, `.github/`, `config/`).
4. Keep proofs clean and reusable:
   - Write intermediate lemmas as **public `theorem` or `lemma` declarations** (`private theorem` is discouraged so downstream proofs can cite them).
   - Only standard axioms are allowed: `propext`, `Classical.choice`, `Quot.sound` (no custom `axiom`, no `native_decide` / `Lean.ofReduceBool`).
   - To disprove a `Hypothesis` named `Vault.Path.Target`, add `theorem Vault.Path.Target_disproof : ¬ <TargetType>` using only allowed axioms.
5. Verify locally before opening a PR (see commands below).
6. Open a PR using `.github/PULL_REQUEST_TEMPLATE.md` and inspect `$GITHUB_STEP_SUMMARY` if CI fails (works on Fork PRs too).

## Hard CI Rules (Will Reject PRs Immediately)

### 1. Path & Extension Policy
- Only `.lean` and `.md` files under `Vault/` and `Vault.lean` may be modified in contributor PRs (no PDFs or binaries; link external papers such as arXiv URLs in `.md` or docstrings).

### 2. Forbidden Lean Syntax (Static Check)
The following are blocked outside comments in contributor `.lean` files:
- `import Lean` (including `import Lean.*`)
- `unsafe`
- `@[extern]`, `@[implemented_by]`, `@[init]`, `@[builtin_init]`
- `macro`, `macro_rules`, `elab`, `elab_rules`, `syntax`, `declare_syntax_cat`

### 3. Immutability & Vault Lock
- **Never rewrite the type, delete, or re-introduce `sorry` into existing propositions.**
- **`Verified` + `Approved` propositions are permanently locked (Vault Lock):** changing their `dependencies`, `axioms`, or `type_pretty` fails CI (`[VAULT LOCK ERROR]`).
- Closing an existing `sorry` without changing `type_pretty` is classified as `proof_only`. Adding new definitions/theorems is classified as `spec_change`.

### 4. Verification Kernels
- Required: `lean4` (`lake build`) and `nanoda` (Rust independent checker on `lean4export` output).
- Optional: `lean4lean` (warnings do not fail CI if `lean4` + `nanoda` pass).
- Soundness guard: any proposition whose transitive axioms contain `sorryAx` is never promoted to `Verified`.

## Verification Commands

```bash
# 1. Check contributor path & Lean safety rules
uv run mathvault check-pr-paths --files Vault.lean Vault/Path/To/File.lean

# 2. Build Lean modules and extract graph (requires Lean / elan matching lean-toolchain)
lake build Vault mv-extract
lake exe mv-extract Vault --output /tmp/extracted_graph.json

# 3. Check PR classification and immutability / Vault Lock locally
uv run mathvault classify-pr --base data/extracted_graph.json --head /tmp/extracted_graph.json --state data/state.json --strict-immutability
```

If Lean is not installed locally, run step 1 locally and rely on the PR CI workflow (`pr-verify.yml`), which runs all kernels and prints the report and classification to the job Step Summary.

## Review Commands (For Human Reviewers Only)

- `/approve Vault.Path.To.Theorem`
- `/dispute Vault.Path.To.Theorem <reason>`
- `/confirm-dispute Vault.Path.To.Theorem`
- `/reject-dispute Vault.Path.To.Theorem`

Notes:
- Explicit commands are required (plain GitHub PR "Approve" clicks are ignored).
- Commands inside fenced code blocks (```` ``` ````) and comments from bot accounts (`[bot]` / non-`User`) are ignored.
- Each `/approve` is bound to the proposition's `type_hash`; if a statement changes later, stale approvals are automatically invalidated.
- Unverified accounts share a capped total approval pool (`unverified_pool_cap: 20.0` vs. `approval_threshold: 100.0`).
