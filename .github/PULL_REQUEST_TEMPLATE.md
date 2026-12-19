## Target Proposition(s)

- `Vault.` <!-- e.g. Vault.NumberTheory.ErdosStraus.erdos_straus_mod4_eq3 -->

## PR Kind

- [ ] `Proof-Only` — closes existing `sorry` without changing proposition types
- [ ] `Spec Change` — adds new definition(s) or theorem(s) (specification review required)
- [ ] `Disproof` — adds `<Target>_disproof : ¬ <TargetType>`

## Summary / Proof Strategy

<!-- Briefly explain the proof idea, new helper lemmas, or external reference links (e.g. arXiv URLs). -->

## Checklist

- [ ] Only files under `Vault/` (`.lean` / `.md`) and `Vault.lean` are modified (no binaries/PDFs, no `data/` or `docs/` edits).
- [ ] Checked existing open PRs to avoid duplicate work on the same theorem.
- [ ] No forbidden syntax (`import Lean`, `unsafe`, `@[extern]`, `@[implemented_by]`, `@[init]`, `macro`/`elab`/`syntax`), no custom `axiom`, and no `native_decide`.
- [ ] Reusable helper lemmas are public `theorem` / `lemma` declarations (avoid `private theorem`).
- [ ] Existing propositions are not rewritten, deleted, or regressed to `sorry`.
- [ ] Ran `uv run mathvault check-pr-paths --files <changed_files>` (and `lake build` if Lean is installed locally).
