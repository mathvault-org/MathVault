namespace Vault.Init

/-- 初期検証用の基本定理（自然数の加法と乗法）。 -/
theorem add_comm_self (n : Nat) : n + n = 2 * n := by
  omega

end Vault.Init
