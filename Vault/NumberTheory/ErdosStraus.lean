namespace Vault.NumberTheory.ErdosStraus

/--
Erdős–Straus 予想（分母を払った自然数版）:
n ≥ 2 に対して 4 / n = 1 / x + 1 / y + 1 / z を満たす正の整数 x, y, z が存在する。
分母を払うと 4 * x * y * z = n * (y * z + x * z + x * y) となる。
-/
def ErdosStrausHolds (n : Nat) : Prop :=
  ∃ x y z : Nat, x > 0 ∧ y > 0 ∧ z > 0 ∧ 4 * x * y * z = n * (y * z + x * z + x * y)

/--
【Verified】偶数のケース（n = 2k, k ≥ 1）:
x = k, y = 2k, z = 2k とおくと 1/k + 1/(2k) + 1/(2k) = 2/k = 4/(2k) が成り立つ。
-/
theorem erdos_straus_even (k : Nat) (hk : k ≥ 1) : ErdosStrausHolds (2 * k) := by
  refine ⟨k, 2 * k, 2 * k, by omega, by omega, by omega, ?_⟩
  have hsum : 2 * k * (2 * k) + k * (2 * k) + k * (2 * k) = 4 * k * (2 * k) := by
    calc
      2 * k * (2 * k) + k * (2 * k) + k * (2 * k)
          = (2 * k + k) * (2 * k) + k * (2 * k) := by rw [← Nat.add_mul]
      _   = (2 * k + k + k) * (2 * k) := by rw [← Nat.add_mul]
      _   = 4 * k * (2 * k) := by
            have h4 : 2 * k + k + k = 4 * k := by omega
            rw [h4]
  rw [hsum, Nat.mul_comm (2 * k) (4 * k * (2 * k))]

/--
【Verified】倍数への拡張補題:
n で成り立てば、任意の m ≥ 1 に対して m * n でも成り立つ（x, y, z をそれぞれ m 倍すればよい）。
-/
theorem erdos_straus_mul_of_holds (n m : Nat) (hm : m ≥ 1) (h : ErdosStrausHolds n) :
    ErdosStrausHolds (m * n) := by
  rcases h with ⟨x, y, z, hx, hy, hz, heq⟩
  refine ⟨m * x, m * y, m * z,
    Nat.mul_pos (by omega) hx,
    Nat.mul_pos (by omega) hy,
    Nat.mul_pos (by omega) hz, ?_⟩
  have hmul (a b : Nat) : m * a * (m * b) = m * m * (a * b) := by
    calc
      m * a * (m * b) = m * (a * (m * b)) := by rw [Nat.mul_assoc]
      _ = m * (m * (a * b)) := by rw [Nat.mul_left_comm a m b]
      _ = m * m * (a * b) := by rw [← Nat.mul_assoc]
  have hL : 4 * (m * x) * (m * y) * (m * z) = m * (m * m) * (4 * x * y * z) := by
    calc
      4 * (m * x) * (m * y) * (m * z)
          = m * (4 * x) * (m * y) * (m * z) := by rw [Nat.mul_left_comm 4 m x]
      _   = m * (4 * x) * (m * m * (y * z)) := by rw [Nat.mul_assoc, hmul y z]
      _   = m * (m * m) * (4 * x * (y * z)) := by
            rw [Nat.mul_assoc m (4 * x), Nat.mul_left_comm (4 * x) (m * m) (y * z), ← Nat.mul_assoc]
      _   = m * (m * m) * (4 * x * y * z) := by rw [← Nat.mul_assoc (4 * x) y z]
  have hR : m * n * (m * y * (m * z) + m * x * (m * z) + m * x * (m * y))
      = m * (m * m) * (n * (y * z + x * z + x * y)) := by
    rw [hmul y z, hmul x z, hmul x y, ← Nat.mul_add, ← Nat.mul_add]
    rw [Nat.mul_assoc m n, Nat.mul_left_comm n (m * m), ← Nat.mul_assoc]
  rw [hL, hR, heq]

/--
【Hypothesis・入門チャレンジ】n ≡ 3 (mod 4) のケース:
具体的な x, y, z の構成式を与えれば証明できる（これを解くと erdos_straus_mod4_ne1 が即座に Verified になる）。
-/
theorem erdos_straus_mod4_eq3 (k : Nat) : ErdosStrausHolds (4 * k + 3) := by
  sorry

/--
【Hypothesis・入門チャレンジ】n ≡ 5 (mod 8) のケース:
こちらも具体的な構成式を与えれば証明できる。
-/
theorem erdos_straus_mod8_eq5 (k : Nat) : ErdosStrausHolds (8 * k + 5) := by
  sorry

/--
【Hypothesis・本物の未解決問題】n ≡ 1 (mod 8) のケース（k ≥ 1）:
Erdős–Straus 予想の本丸となる未解決ケース。
-/
theorem erdos_straus_mod8_eq1 (k : Nat) (hk : k ≥ 1) : ErdosStrausHolds (8 * k + 1) := by
  sorry

/--
【Conditional】n ≢ 1 (mod 4) のすべてのケース:
erdos_straus_even（Verified）と erdos_straus_mod4_eq3（Hypothesis）から従う。
-/
theorem erdos_straus_mod4_ne1 (n : Nat) (hn : n ≥ 2) (h : n % 4 ≠ 1) : ErdosStrausHolds n := by
  by_cases heven : n % 2 = 0
  · have h2 : n = 2 * (n / 2) := by omega
    rw [h2]
    exact erdos_straus_even (n / 2) (by omega)
  · have h3 : n = 4 * (n / 4) + 3 := by omega
    rw [h3]
    exact erdos_straus_mod4_eq3 (n / 4)

/--
【Conditional】Erdős–Straus 予想（すべての n ≥ 2）:
上の部分ケース（mod 4 ≢ 1, mod 8 = 5, mod 8 = 1）を統合したもの。
-/
theorem erdos_straus_conjecture (n : Nat) (hn : n ≥ 2) : ErdosStrausHolds n := by
  by_cases h4 : n % 4 ≠ 1
  · exact erdos_straus_mod4_ne1 n hn h4
  · by_cases h8 : n % 8 = 5
    · have h5 : n = 8 * (n / 8) + 5 := by omega
      rw [h5]
      exact erdos_straus_mod8_eq5 (n / 8)
    · have h1 : n = 8 * (n / 8) + 1 := by omega
      rw [h1]
      exact erdos_straus_mod8_eq1 (n / 8) (by omega)

/--
【Conditional】すべての奇数 n = 2k + 1 (k ≥ 1) に対する帰結。
-/
theorem erdos_straus_all_odd_ge_three (k : Nat) (hk : k ≥ 1) : ErdosStrausHolds (2 * k + 1) := by
  exact erdos_straus_conjecture (2 * k + 1) (by omega)

end Vault.NumberTheory.ErdosStraus
