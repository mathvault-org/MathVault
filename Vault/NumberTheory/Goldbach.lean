namespace Vault.NumberTheory.Goldbach

/-- 自然数 p が素数であることの定義（p ≥ 2 かつ 1 と p 以外に約数を持たない）。 -/
def IsPrime (p : Nat) : Prop :=
  2 ≤ p ∧ ∀ d : Nat, d ∣ p → d = 1 ∨ d = p

/-- 偶数 n が 2 つの素数の和として表せること（強い Goldbach 分解）。 -/
def IsSumOfTwoPrimes (n : Nat) : Prop :=
  ∃ p q : Nat, IsPrime p ∧ IsPrime q ∧ p + q = n

/-- 奇数 n が 3 つの素数の和として表せること（弱い Goldbach 分解）。 -/
def IsSumOfThreePrimes (n : Nat) : Prop :=
  ∃ p q r : Nat, IsPrime p ∧ IsPrime q ∧ IsPrime r ∧ p + q + r = n

/-- 【Verified】2 は素数である。 -/
theorem isPrime_two : IsPrime 2 := by
  refine ⟨by omega, ?_⟩
  intro d hd
  have hle : d ≤ 2 := Nat.le_of_dvd (by omega) hd
  rcases hd with ⟨k, hk⟩
  match d with
  | 0 => simp at hk
  | 1 => exact Or.inl rfl
  | 2 => exact Or.inr rfl
  | _ + 3 => omega

/-- 【Verified】3 は素数である。 -/
theorem isPrime_three : IsPrime 3 := by
  refine ⟨by omega, ?_⟩
  intro d hd
  have hle : d ≤ 3 := Nat.le_of_dvd (by omega) hd
  rcases hd with ⟨k, hk⟩
  match d with
  | 0 => simp at hk
  | 1 => exact Or.inl rfl
  | 2 => omega
  | 3 => exact Or.inr rfl
  | _ + 4 => omega

/-- 【Verified】4 = 2 + 2（最小の Goldbach 分解）。 -/
theorem goldbach_four : IsSumOfTwoPrimes 4 :=
  ⟨2, 2, isPrime_two, isPrime_two, rfl⟩

/-- 【Verified】6 = 3 + 3。 -/
theorem goldbach_six : IsSumOfTwoPrimes 6 :=
  ⟨3, 3, isPrime_three, isPrime_three, rfl⟩

/--
【Hypothesis・入門チャレンジ】5 は素数である。
これを証明すると `goldbach_eight` が即座に `Verified` に解放される（Direct Domino = 1）。
-/
theorem isPrime_five : IsPrime 5 := by
  sorry

/--
【Hypothesis・本物の未解決問題】強い Goldbach 予想:
4 以上のすべての偶数は 2 つの素数の和として表せる。
これを証明すると `weak_goldbach_conjecture` が即座に `Verified` になる（Direct Domino = 1）。
-/
theorem goldbach_conjecture (n : Nat) (hn : n ≥ 4) (heven : n % 2 = 0) :
    IsSumOfTwoPrimes n := by
  sorry

/-- 【Conditional】8 = 3 + 5（`isPrime_five` が解けると自動解放）。 -/
theorem goldbach_eight : IsSumOfTwoPrimes 8 :=
  ⟨3, 5, isPrime_three, isPrime_five, rfl⟩

/--
【Conditional】弱い Goldbach 予想:
7 以上のすべての奇数は 3 つの素数の和として表せる。
強い Goldbach 予想から `n = (n - 3) + 3` として直接従う。
-/
theorem weak_goldbach_conjecture (n : Nat) (hn : n ≥ 7) (hodd : n % 2 = 1) :
    IsSumOfThreePrimes n := by
  rcases goldbach_conjecture (n - 3) (by omega) (by omega) with ⟨p, q, hp, hq, hpq⟩
  exact ⟨p, q, 3, hp, hq, isPrime_three, by omega⟩

end Vault.NumberTheory.Goldbach
