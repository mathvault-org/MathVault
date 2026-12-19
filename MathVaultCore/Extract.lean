import Lean

namespace MathVaultCore.Extract

open Lean

/-- JSON として出力する 1 命題分のレコード。 -/
structure PropRecord where
  name : String
  module : String
  type_pretty : String
  dependencies : Array String
  axioms : Array String
  has_direct_sorry : Bool
  disproof_of : Option String
  disproof_type_valid : Option Bool
  deriving ToJson

/-- `mv-extract` のルート JSON 構造。 -/
structure ExtractOutput where
  lean_version : String
  vault_prefix : String
  propositions : Array PropRecord
  deriving ToJson

def hasSubstr (s sub : String) : Bool :=
  (s.splitOn sub).length > 1

/-- `Vault.` 配下の公開 `theorem` のみを追跡対象とする（`private` やタクティク生成 `._proof_*` は除外）。 -/
def isTrackedTheorem (prefixStr : String) (name : Name) (info : ConstantInfo) : Bool :=
  match info with
  | .thmInfo _ =>
    let s := name.toString
    s.startsWith prefixStr &&
      !hasSubstr s "_private" &&
      !hasSubstr s "._"
  | _ => false

/-- `<TargetName>_disproof` という命名規則から反証対象命題名を推測する。
    `Vault/` 側が `import Lean` に依存せずに済むため、外部カーネル（`lean4lean` / `nanoda`）が
    Lean コンパイラ内部まで型チェックしてクラッシュする問題を回避できる。 -/
def disproofCandidateName (env : Environment) (name : Name) : Option Name :=
  match name with
  | .str parent component =>
    let suffix := "_disproof"
    if component.endsWith suffix then
      let parts := component.splitOn suffix
      if parts.length == 2 && parts[1]! == "" then
        let candidate := Name.str parent parts[0]!
        if env.contains candidate then some candidate else none
      else
        none
    else
      none
  | _ => none

/-- `ConstantInfo` から証明項・本体式を取り出す（`thmInfo` / `defnInfo` / `opaqueInfo` すべてに対応）。 -/
def constantValue? (info : ConstantInfo) : Option Expr :=
  match info with
  | .thmInfo v => some v.value
  | .defnInfo v => some v.value
  | .opaqueInfo v => some v.value
  | _ => none

/-- 対象定理の証明項を辿り、
    1) 直接依存している他の追跡対象 `Vault.*` 定理一覧
    2) 自身の証明（または非追跡の内部補助定義／`._proof_*`）に `sorryAx` が含まれるか
    を同時に抽出する。他の追跡対象定理の中の `sorry` には踏み込まないため、
    `Hypothesis` と `Conditional` を正確に区別できる。 -/
partial def collectDirectSorryAndDeps (env : Environment) (prefixStr : String) (root : Name) :
    Array Name × Bool :=
  let rec go (todo : List Name) (visited : NameSet) (depsSet : NameSet) (depsArr : Array Name)
      (hasSorry : Bool) : Array Name × Bool :=
    match todo with
    | [] => (depsArr, hasSorry)
    | c :: rest =>
      if visited.contains c then
        go rest visited depsSet depsArr hasSorry
      else
        let visited := visited.insert c
        if c == ``sorryAx then
          go rest visited depsSet depsArr true
        else if c != root && c.toString.startsWith prefixStr then
          match env.find? c with
          | some info =>
            if isTrackedTheorem prefixStr c info then
              -- 追跡対象定理はここで展開を止め、依存辺として記録する
              if depsSet.contains c then
                go rest visited depsSet depsArr hasSorry
              else
                go rest visited (depsSet.insert c) (depsArr.push c) hasSorry
            else
              -- `._proof_*` や補助 `def` は中を展開して隠れた `sorryAx` を検査する
              let used := match constantValue? info with
                | some v => v.getUsedConstants.toList
                | none => []
              go (used ++ rest) visited depsSet depsArr hasSorry
          | none => go rest visited depsSet depsArr hasSorry
        else
          -- 同一パッケージ（`Vault` / `MathVaultCore`）内のローカル補助定義も展開して検査する
          let isLocal := match env.getModuleIdxFor? c with
            | some modIdx =>
              let modName := env.allImportedModuleNames[modIdx.toNat]?.getD Name.anonymous
              modName.toString.startsWith "Vault" || modName.toString.startsWith "MathVaultCore"
            | none => true
          if c != root && isLocal then
            let used := match env.find? c with
              | some info =>
                match constantValue? info with
                | some v => v.getUsedConstants.toList
                | none => []
              | none => []
            go (used ++ rest) visited depsSet depsArr hasSorry
          else
            go rest visited depsSet depsArr hasSorry
  let initialUsed := match env.find? root with
    | some (.thmInfo tv) => tv.value.getUsedConstants.toList
    | _ => []
  let (depsArr, hasSorry) := go initialUsed (NameSet.empty.insert root) NameSet.empty #[] false
  (depsArr.qsort (fun a b => a.toString < b.toString), hasSorry)

/-- 反証定理の型が、対象命題 `P` の否定 `¬ P` と定義的に等しいか（`Meta.isDefEq`）を検証する。 -/
def checkDisproofType (env : Environment) (disproofName targetName : Name) : IO Bool := do
  match env.find? disproofName, env.find? targetName with
  | some dInfo, some tInfo =>
    let ctx : Core.Context := { fileName := "<mv-extract>", fileMap := default }
    let state : Core.State := { env := env }
    let metaAction : Meta.MetaM Bool := do
      let expectedNeg ← Meta.mkAppM ``Not #[tInfo.type]
      Meta.isDefEq dInfo.type expectedNeg
    let (res, _) ← (metaAction.run').toIO ctx state
    return res
  | _, _ => return false

/-- 定理の型を人間が読みやすい文字列へ整形する。 -/
def formatTypePretty (env : Environment) (typeExpr : Expr) : IO String := do
  let ctx : Core.Context := { fileName := "<mv-extract>", fileMap := default }
  let state : Core.State := { env := env }
  let action : Meta.MetaM String := do
    let fmt ← Meta.ppExpr typeExpr
    return fmt.pretty
  let (res, _) ← (action.run').toIO ctx state
  return res

/-- 指定した定理が推移的に使用している公理一覧（`propext`, `sorryAx` 等）を収集する。 -/
def getAxiomsFor (env : Environment) (declName : Name) : IO (Array String) := do
  let ctx : Core.Context := { fileName := "<mv-extract>", fileMap := default }
  let state : Core.State := { env := env }
  let action : Core.CoreM (Array Name) := Lean.collectAxioms declName
  let (axNames, _) ← action.toIO ctx state
  return (axNames.map Name.toString).qsort (· < ·)

def parseArgs (args : List String) : IO (Array Name × Option System.FilePath × String) := do
  let mut mods : Array Name := #[]
  let mut outPath : Option System.FilePath := none
  let mut prefixStr : String := "Vault."
  let mut rest := args
  while !rest.isEmpty do
    match rest with
    | "--output" :: path :: tail =>
      outPath := some ⟨path⟩
      rest := tail
    | "--prefix" :: p :: tail =>
      prefixStr := p
      rest := tail
    | modStr :: tail =>
      mods := mods.push modStr.toName
      rest := tail
    | [] => break
  if mods.isEmpty then
    mods := #[`Vault]
  return (mods, outPath, prefixStr)

def runExtract (args : List String) : IO UInt32 := do
  initSearchPath (← findSysroot)
  let (mods, outPath, prefixStr) ← parseArgs args
  let imports := mods.map fun m => { module := m : Import }
  let env ← importModules imports {} (trustLevel := 1024)

  let mut records : Array PropRecord := #[]
  for (name, info) in env.constants.toList do
    if isTrackedTheorem prefixStr name info then
      let modName := match env.getModuleIdxFor? name with
        | some idx => env.allImportedModuleNames[idx.toNat]?.getD Name.anonymous
        | none => Name.anonymous
      let (deps, hasDirectSorry) := collectDirectSorryAndDeps env prefixStr name
      let axioms ← getAxiomsFor env name
      let typePretty ← formatTypePretty env info.type
      let disproofTarget := disproofCandidateName env name
      let disproofValid ← match disproofTarget with
        | some target =>
          let ok ← checkDisproofType env name target
          pure (some ok)
        | none => pure none
      records := records.push {
        name := name.toString
        module := modName.toString
        type_pretty := typePretty
        dependencies := deps.map Name.toString
        axioms := axioms
        has_direct_sorry := hasDirectSorry
        disproof_of := disproofTarget.map Name.toString
        disproof_type_valid := disproofValid
      }

  let sortedRecords := records.qsort (fun a b => a.name < b.name)
  let payload : ExtractOutput := {
    lean_version := Lean.versionString
    vault_prefix := prefixStr
    propositions := sortedRecords
  }
  let jsonStr := (toJson payload).pretty
  match outPath with
  | some path =>
    if let some parent := path.parent then
      IO.FS.createDirAll parent
    IO.FS.writeFile path (jsonStr ++ "\n")
  | none =>
    IO.println jsonStr
  return 0

end MathVaultCore.Extract

def main (args : List String) : IO UInt32 :=
  MathVaultCore.Extract.runExtract args
