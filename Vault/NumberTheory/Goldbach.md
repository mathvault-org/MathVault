# Goldbach Conjecture (`Vault.NumberTheory.Goldbach`)

## 概要 / Overview

**Goldbach 予想**（1742年）は、4 以上のすべての偶数は 2 つの素数の和で表せるという数論の代表的な未解決問題です。

- **強い Goldbach 予想**: すべての偶数 $n \ge 4$ に対し、素数 $p, q$ が存在して $n = p + q$。
- **弱い Goldbach 予想**: すべての奇数 $n \ge 7$ に対し、素数 $p, q, r$ が存在して $n = p + q + r$（強い Goldbach 予想が解けると $n = (n - 3) + 3$ として即座に従います）。

[Goldbach.lean](Goldbach.lean) では Lean 4 標準ライブラリのみで素数性 `IsPrime` と両予想を定式化しています。

---

## 定理・予想の構成 / Structure

### 1. Verified（証明済み基盤）
- `isPrime_two`, `isPrime_three`: $2, 3$ が素数であることの基本補題。
- `goldbach_four` ($4 = 2 + 2$), `goldbach_six` ($6 = 3 + 3$): 最小の分解例。

### 2. Open Hypotheses（挑戦受付中・PR 歓迎）
- **入門チャレンジ**: `isPrime_five`（5 は素数である）
  - **これを解くと `goldbach_eight` ($8 = 3 + 5$) が即座に `Verified` に解放されます（Direct Domino = 1）**。
- **本物の未解決問題**: `goldbach_conjecture`（強い Goldbach 予想）
  - **これを解くと `weak_goldbach_conjecture` が即座に `Verified` に解放されます（Direct Domino = 1）**。

### 3. Conditional（依存先が解けると自動ドミノ解放）
- `goldbach_eight`: $8 = 3 + 5$（`isPrime_three` と `isPrime_five` に依存）。
- `weak_goldbach_conjecture`: 7 以上の奇数に対する 3 素数和予想（`goldbach_conjecture` と `isPrime_three` に依存）。
