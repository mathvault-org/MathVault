"""多重カーネル検証ランナー（Lean 4 / lean4lean / nanoda）および公理監査。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from mathvault.models import ExtractedProposition, MathVaultConfig


@dataclass
class KernelResult:
    """個別カーネル（または抽出ツール）の実行結果。"""

    name: str
    passed: bool
    duration_seconds: float
    command: list[str]
    message: str = ""
    stdout: str = ""
    stderr: str = ""
    optional: bool = False


@dataclass
class VerificationReport:
    """全カーネル＋公理監査の総合レポート。"""

    passed: bool
    results: list[KernelResult] = field(default_factory=list)
    extracted_path: str | None = None
    audit_errors: list[str] = field(default_factory=list)


CommandExecutor = Callable[[list[str], Path, int], subprocess.CompletedProcess[str]]


def default_executor(
    cmd: list[str], cwd: Path, timeout: int
) -> subprocess.CompletedProcess[str]:
    """外部コマンドをタイムアウト付きで同期実行する標準ランナー。"""
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _exec_command(
    name: str,
    cmd: list[str],
    cwd: Path,
    timeout: int,
    executor: CommandExecutor,
) -> KernelResult:
    """コマンドを実行し、例外や終了コードを KernelResult へ統一変換する。"""
    start = time.monotonic()
    try:
        proc = executor(cmd, cwd, timeout)
    except FileNotFoundError as exc:
        return KernelResult(
            name=name,
            passed=False,
            duration_seconds=time.monotonic() - start,
            command=cmd,
            message=f"Executable not found: {exc}",
        )
    except subprocess.TimeoutExpired:
        return KernelResult(
            name=name,
            passed=False,
            duration_seconds=time.monotonic() - start,
            command=cmd,
            message=f"Timed out after {timeout}s",
        )

    passed = proc.returncode == 0
    return KernelResult(
        name=name,
        passed=passed,
        duration_seconds=time.monotonic() - start,
        command=cmd,
        message="OK" if passed else f"Exited with code {proc.returncode}",
        stdout=proc.stdout[-4000:],
        stderr=proc.stderr[-4000:],
    )


def _run_lean4(
    config: MathVaultConfig, modules: list[str], cwd: Path, executor: CommandExecutor
) -> KernelResult:
    """カーネル①：公式 Lean 4 コンパイラ（`lake build`）。"""
    cmd = [*config.kernels.lean4_command, *modules]
    return _exec_command("lean4", cmd, cwd, config.kernels.timeout_seconds, executor)


def _run_lean4lean(
    config: MathVaultConfig, modules: list[str], cwd: Path, executor: CommandExecutor
) -> KernelResult:
    """カーネル②：Lean 製外部型チェッカー（`lean4lean`）。

    Lean 4.36 環境で稀に終了コード 139（SIGSEGV）が出る場合があるため 1 回だけリトライする。
    """
    cmd = [*config.kernels.lean4lean_command, *modules]
    res = _exec_command("lean4lean", cmd, cwd, config.kernels.timeout_seconds, executor)
    if not res.passed and "code 139" in res.message:
        retry = _exec_command("lean4lean", cmd, cwd, config.kernels.timeout_seconds, executor)
        retry.duration_seconds += res.duration_seconds
        return retry
    return res


def _run_nanoda(
    config: MathVaultConfig, modules: list[str], cwd: Path, executor: CommandExecutor
) -> KernelResult:
    """カーネル③：Rust 製独立型チェッカー（`lean4export` + `nanoda`）。

    `nanoda_bin` は設定 JSON ファイル経由でエクスポートファイルと許可公理を受け取る。
    Vault には未解決の Hypothesis（`sorryAx`）が含まれ得るため、`sorryAx` の可否や
    Hypothesis/Verified の区別は後段の `mv-extract` とグラフ解析に委ね、
    ここでは不正な独自 `axiom` の混入だけを厳しく遮断する。
    """
    timeout = config.kernels.timeout_seconds
    export_cmd = [*config.kernels.lean4export_command, *modules]
    start = time.monotonic()
    try:
        export_proc = executor(export_cmd, cwd, timeout)
    except FileNotFoundError as exc:
        return KernelResult(
            name="nanoda",
            passed=False,
            duration_seconds=time.monotonic() - start,
            command=export_cmd,
            message=f"lean4export executable not found: {exc}",
        )
    except subprocess.TimeoutExpired:
        return KernelResult(
            name="nanoda",
            passed=False,
            duration_seconds=time.monotonic() - start,
            command=export_cmd,
            message=f"lean4export timed out after {timeout}s",
        )

    export_elapsed = time.monotonic() - start
    if export_proc.returncode != 0:
        return KernelResult(
            name="nanoda",
            passed=False,
            duration_seconds=export_elapsed,
            command=export_cmd,
            message=f"lean4export failed with code {export_proc.returncode}",
            stdout=export_proc.stdout[-4000:],
            stderr=export_proc.stderr[-4000:],
        )

    # Lake の進捗出力等が混ざる場合に備え、NDJSON の行（'{' で始まる行）だけを抽出する
    ndjson_lines = [
        line for line in export_proc.stdout.splitlines() if line.lstrip().startswith("{")
    ]
    ndjson_text = "\n".join(ndjson_lines) + ("\n" if ndjson_lines else "")

    with tempfile.TemporaryDirectory(prefix="mathvault-nanoda-") as tmpdir:
        export_path = Path(tmpdir) / "vault.export"
        export_path.write_text(ndjson_text, encoding="utf-8")

        config_path = Path(tmpdir) / "nanoda_config.json"
        nanoda_cfg = {
            "export_file_path": str(export_path),
            "num_threads": 2,
            "stack_size_bytes": 33554432,
            "nat_extension": True,
            "string_extension": True,
            "unpermitted_axiom_hard_error": True,
            "permitted_axioms": [*config.lean.allowed_axioms, "sorryAx"],
        }
        config_path.write_text(json.dumps(nanoda_cfg), encoding="utf-8")

        nanoda_cmd = [*config.kernels.nanoda_command, str(config_path)]
        nanoda_res = _exec_command("nanoda", nanoda_cmd, cwd, timeout, executor)
        nanoda_res.duration_seconds += export_elapsed
        return nanoda_res


KERNELS = {
    "lean4": _run_lean4,
    "lean4lean": _run_lean4lean,
    "nanoda": _run_nanoda,
}


def audit_extracted_graph(
    extracted_path: Path,
    config: MathVaultConfig,
) -> list[str]:
    """`mv-extract` の出力 JSON を検査し、不許可公理や不正な反証型を検出する。"""
    data = json.loads(extracted_path.read_text(encoding="utf-8"))
    allowed = set(config.lean.allowed_axioms)
    errors: list[str] = []

    for raw in data.get("propositions", []):
        prop = ExtractedProposition.from_dict(raw)
        bad_axioms = [ax for ax in prop.axioms if ax != "sorryAx" and ax not in allowed]
        if bad_axioms:
            errors.append(
                f"{prop.name}: unauthorized axioms detected: {', '.join(bad_axioms)}"
            )
        if prop.disproof_of and prop.disproof_type_valid is False:
            errors.append(
                f"{prop.name}: @[mv_disproof {prop.disproof_of}] "
                f"does not prove ¬ {prop.disproof_of}"
            )
    return errors


def run_all_kernels(
    config: MathVaultConfig,
    modules: list[str] | None = None,
    cwd: Path | None = None,
    extracted_output: Path | None = None,
    run_extract: bool = True,
    executor: CommandExecutor = default_executor,
) -> VerificationReport:
    """設定された全カーネルを順次実行し、必要に応じて `mv-extract` 公理監査も行う。"""
    work_dir = cwd or Path.cwd()
    target_modules = modules or [config.lean.default_module]
    results: list[KernelResult] = []
    all_passed = True

    def _run_one(kernel_name: str, is_optional: bool) -> KernelResult:
        fn = KERNELS.get(kernel_name)
        if fn is None:
            res = KernelResult(
                name=kernel_name,
                passed=False,
                duration_seconds=0.0,
                command=[],
                message=f"Unknown kernel: {kernel_name}",
                optional=is_optional,
            )
        else:
            res = fn(config, target_modules, work_dir, executor)
            res.optional = is_optional
        return res

    for kernel_name in config.kernels.required:
        res = _run_one(kernel_name, is_optional=False)
        results.append(res)
        if not res.passed:
            all_passed = False

    for kernel_name in config.kernels.optional:
        res = _run_one(kernel_name, is_optional=True)
        results.append(res)

    audit_errors: list[str] = []
    out_path = extracted_output or (work_dir / "data" / "extracted_graph.json")
    if run_extract and all_passed:
        extract_cmd = ["lake", "exe", "mv-extract", *target_modules, "--output", str(out_path)]
        extract_res = _exec_command(
            "mv-extract", extract_cmd, work_dir, config.kernels.timeout_seconds, executor
        )
        results.append(extract_res)
        if not extract_res.passed:
            all_passed = False
        elif out_path.exists():
            audit_errors = audit_extracted_graph(out_path, config)
            if audit_errors:
                all_passed = False

    return VerificationReport(
        passed=all_passed,
        results=results,
        extracted_path=str(out_path) if out_path.exists() else None,
        audit_errors=audit_errors,
    )
