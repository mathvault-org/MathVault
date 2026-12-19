"""Tests for multi-kernel verification runner and axiom/disproof audit."""

import json
import subprocess
from pathlib import Path

from mathvault.kernels import audit_extracted_graph, run_all_kernels
from mathvault.models import MathVaultConfig


def test_run_all_kernels_success(tmp_path: Path):
    cfg = MathVaultConfig()
    extracted = tmp_path / "extracted.json"
    extracted.write_text(
        json.dumps(
            {
                "lean_version": "4.14.0",
                "propositions": [
                    {
                        "name": "Vault.Ok",
                        "module": "Vault.Basic",
                        "type_pretty": "True",
                        "dependencies": [],
                        "axioms": ["propext"],
                        "has_direct_sorry": False,
                        "disproof_of": None,
                        "disproof_type_valid": None,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    calls: list[list[str]] = []

    def fake_exec(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="exported", stderr="")

    report = run_all_kernels(
        config=cfg,
        modules=["Vault"],
        cwd=tmp_path,
        extracted_output=extracted,
        run_extract=True,
        executor=fake_exec,
    )

    assert report.passed is True
    assert report.audit_errors == []
    assert [r.name for r in report.results] == ["lean4", "nanoda", "lean4lean", "mv-extract"]
    assert len(calls) == 5  # lean4, lean4export, nanoda, lean4lean, mv-extract


def test_run_all_kernels_fails_when_nanoda_fails(tmp_path: Path):
    cfg = MathVaultConfig()

    def fake_exec(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        code = 1 if cmd[0] == "nanoda" else 0
        return subprocess.CompletedProcess(cmd, code, stdout="", stderr="kernel error")

    report = run_all_kernels(
        config=cfg,
        modules=["Vault"],
        cwd=tmp_path,
        run_extract=False,
        executor=fake_exec,
    )
    assert report.passed is False
    assert report.results[1].name == "nanoda"
    assert report.results[1].passed is False


def test_optional_lean4lean_retries_139_and_allows_pass(tmp_path: Path):
    cfg = MathVaultConfig()
    lean4lean_calls = 0

    def fake_exec(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        nonlocal lean4lean_calls
        if "lean4lean" in cmd:
            lean4lean_calls += 1
            return subprocess.CompletedProcess(cmd, 139, stdout="", stderr="segfault")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    report = run_all_kernels(
        config=cfg,
        modules=["Vault"],
        cwd=tmp_path,
        run_extract=False,
        executor=fake_exec,
    )
    assert lean4lean_calls == 2
    assert report.passed is True
    assert report.results[2].name == "lean4lean"
    assert report.results[2].optional is True
    assert report.results[2].passed is False


def test_audit_flags_unauthorized_axiom_and_invalid_disproof(tmp_path: Path):
    cfg = MathVaultConfig()
    extracted = tmp_path / "bad.json"
    extracted.write_text(
        json.dumps(
            {
                "propositions": [
                    {
                        "name": "Vault.BadAx",
                        "axioms": ["propext", "MyFakeAxiom"],
                    },
                    {
                        "name": "Vault.BadDisproof",
                        "axioms": [],
                        "disproof_of": "Vault.Target",
                        "disproof_type_valid": False,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    errors = audit_extracted_graph(extracted, cfg)
    assert len(errors) == 2
    assert "MyFakeAxiom" in errors[0]
    assert "does not prove" in errors[1]
