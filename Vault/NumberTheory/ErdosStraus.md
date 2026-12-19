# Erdős–Straus Conjecture (`Vault.NumberTheory.ErdosStraus`)

## 概要 / Overview

**Erdős–Straus 予想**（1948年）は、すべての整数 $n \ge 2$ に対して、単位分数の和として次の表現が存在するという未解決問題です。

$$\frac{4}{n} = \frac{1}{x} + \frac{1}{y} + \frac{1}{z} \quad (x, y, z \in \mathbb{Z}_{>0})$$

[ErdosStraus.lean](ErdosStraus.lean) では分母を払った自然数版 $4xyz = n(yz + xz + xy)$ (`ErdosStrausHolds n`) として定式化しています。

---

## 定理・予想の構成 / Structure

### 1. Verified（証明済み基盤）
- `erdos_straus_even`: 偶数 $n = 2k \ (k \ge 1)$ のケース。$x = k,\ y = 2k,\ z = 2k$ で成立。
- `erdos_straus_mul_of_holds`: $n$ で成り立てば任意の倍数 $m \cdot n \ (m \ge 1)$ でも成り立つ拡張補題。

### 2. Open Hypotheses（挑戦受付中・PR 歓迎）
- **入門チャレンジ**: `erdos_straus_mod4_eq3` ($n = 4k + 3$)
  - 具体的な $x, y, z$ の構成式を与えれば証明できます。
  - **これを解くと `erdos_straus_mod4_ne1` が即座に `Verified` になります（Direct Domino = 1）**。
- **入門チャレンジ**: `erdos_straus_mod8_eq5` ($n = 8k + 5$)
  - こちらも構成的な証明で解決できる部分ケースです。
- **本物の未解決問題**: `erdos_straus_mod8_eq1` ($n = 8k + 1,\ k \ge 1$)
  - 予想の本丸となる未解決ケースです。

### 3. Conditional（依存先が解けると自動ドミノ解放）
- `erdos_straus_mod4_ne1`: $n \not\equiv 1 \pmod 4$ の全ケース（`erdos_straus_even` と `erdos_straus_mod4_eq3` に依存）。
- `erdos_straus_conjecture`: すべての $n \ge 2$ についての一般予想（`erdos_straus_mod4_ne1`, `erdos_straus_mod8_eq5`, `erdos_straus_mod8_eq1` に依存）。
- `erdos_straus_all_odd_ge_three`: すべての奇数 $n = 2k + 1 \ (k \ge 1)$ への帰結（`erdos_straus_conjecture` に依存）。
