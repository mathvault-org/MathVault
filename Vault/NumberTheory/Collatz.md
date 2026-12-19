# Collatz Conjecture (`Vault.NumberTheory.Collatz`)

## 概要 / Overview

**Collatz 予想**（$3n + 1$ 問題、1937年）は、任意の正の整数 $n \ge 1$ に対して次の操作を繰り返すと必ず $1$ に到達するという未解決問題です。

$$T(n) = \begin{cases} n / 2 & (n \text{ が偶数}) \\ 3n + 1 & (n \text{ が奇数}) \end{cases}$$

[Collatz.lean](Collatz.lean) では、1 ステップ写像 `collatzStep`、反復関数 `collatzIter`、到達述語 `ReachesOne n` を Lean 4 標準ライブラリのみで定義しています。

---

## 定理・予想の構成 / Structure

### 1. Verified（証明済み基盤）
- `reachesOne_one`: $1$ は $0$ ステップで $1$ に到達する。
- `reachesOne_of_step`: 1 ステップ先が $1$ に到達すれば元の数も $1$ に到達する。
- `reachesOne_two_mul`: $n$ が $1$ に到達すれば $2n$ も $1$ に到達する。
- `reachesOne_pow_two`: すべての $2$ のべき乗 $2^m$ は $1$ に到達する。

### 2. Open Hypotheses（挑戦受付中・PR 歓迎）
- **入門チャレンジ**: `reachesOne_four_mul_add_one`（$3k + 1$ が $1$ に到達するなら $4k + 1$ も $1$ に到達する）
  - 3 ステップの計算 $4k+1 \to 12k+4 \to 6k+2 \to 3k+1$ を示すことで証明できます。
  - **これを解くと `reachesOne_five` ($5 \to 16 \to 8 \to 4 \to 2 \to 1$) が即座に `Verified` に解放されます（Direct Domino = 1）**。
- **本物の未解決問題**: `collatz_odd`（すべての奇数 $2k + 1$ は $1$ に到達する）
  - **これを解くと `collatz_conjecture` が即座に `Verified` に解放されます（Direct Domino = 1）**。

### 3. Conditional（依存先が解けると自動ドミノ解放）
- `reachesOne_five`: $5$ は $1$ に到達する（`reachesOne_four_mul_add_one` と `reachesOne_pow_two` に依存）。
- `collatz_conjecture`: すべての $n \ge 1$ に対する一般予想（`reachesOne_two_mul` と `collatz_odd` に依存）。
