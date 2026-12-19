namespace Vault.NumberTheory.Collatz

/-- Collatz 写像の 1 ステップ: 偶数なら n / 2、奇数なら 3n + 1。 -/
def collatzStep (n : Nat) : Nat :=
  if n % 2 = 0 then n / 2 else 3 * n + 1

/-- Collatz 写像を k 回適用した結果。 -/
def collatzIter : Nat → Nat → Nat
  | 0, n => n
  | k + 1, n => collatzIter k (collatzStep n)

/-- 自然数 n が有限ステップで 1 に到達すること。 -/
def ReachesOne (n : Nat) : Prop :=
  ∃ k : Nat, collatzIter k n = 1

/-- 【Verified】1 は 0 ステップで 1 に到達する。 -/
theorem reachesOne_one : ReachesOne 1 :=
  ⟨0, rfl⟩

/-- 【Verified】1 ステップ進んだ先が 1 に到達するなら、元の数も 1 に到達する。 -/
theorem reachesOne_of_step (n : Nat) (h : ReachesOne (collatzStep n)) : ReachesOne n := by
  rcases h with ⟨k, hk⟩
  exact ⟨k + 1, hk⟩

/-- 【Verified】n が 1 に到達するなら、2 * n も 1 に到達する。 -/
theorem reachesOne_two_mul (n : Nat) (h : ReachesOne n) : ReachesOne (2 * n) := by
  apply reachesOne_of_step
  have hstep : collatzStep (2 * n) = n := by
    unfold collatzStep
    have hmod : (2 * n) % 2 = 0 := by omega
    rw [if_pos hmod]
    omega
  rw [hstep]
  exact h

/-- 【Verified】すべての 2 のべき乗 2^m は 1 に到達する。 -/
theorem reachesOne_pow_two (m : Nat) : ReachesOne (2 ^ m) := by
  induction m with
  | zero => exact reachesOne_one
  | succ m ih =>
    have hpow : 2 ^ (m + 1) = 2 * 2 ^ m := by
      rw [Nat.pow_succ, Nat.mul_comm]
    rw [hpow]
    exact reachesOne_two_mul (2 ^ m) ih

/--
【Hypothesis・入門チャレンジ】4k + 1 の帰着補題:
3k + 1 が 1 に到達するなら 4k + 1 も 1 に到達する（4k+1 → 12k+4 → 6k+2 → 3k+1 の 3 ステップ）。
これを証明すると `reachesOne_five` が即座に `Verified` に解放される（Direct Domino = 1）。
-/
theorem reachesOne_four_mul_add_one (k : Nat) (h : ReachesOne (3 * k + 1)) :
    ReachesOne (4 * k + 1) := by
  sorry

/--
【Hypothesis・本物の未解決問題】すべての奇数 2k + 1 は 1 に到達する。
これを証明すると `collatz_conjecture` が即座に `Verified` になる（Direct Domino = 1）。
-/
theorem collatz_odd (k : Nat) : ReachesOne (2 * k + 1) := by
  sorry

/-- 【Conditional】5 は 1 に到達する（`reachesOne_four_mul_add_one` が解けると自動解放）。 -/
theorem reachesOne_five : ReachesOne 5 :=
  reachesOne_four_mul_add_one 1 (reachesOne_pow_two 2)

/--
【Conditional】Collatz 予想（すべての正の整数 n ≥ 1 は 1 に到達する）:
偶数は 2 で割り続け、奇数ケース `collatz_odd` に帰着する。
-/
theorem collatz_conjecture (n : Nat) (hn : n ≥ 1) : ReachesOne n := by
  by_cases heven : n % 2 = 0
  · have hpos : n / 2 ≥ 1 := by omega
    have h2 : n = 2 * (n / 2) := by omega
    rw [h2]
    exact reachesOne_two_mul (n / 2) (collatz_conjecture (n / 2) hpos)
  · have hodd : n = 2 * (n / 2) + 1 := by omega
    rw [hodd]
    exact collatz_odd (n / 2)
termination_by n

end Vault.NumberTheory.Collatz
