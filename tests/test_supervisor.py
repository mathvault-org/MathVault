"""Tests for neutral graph metrics and Supervisor Watchlist anomaly detection."""

import json
from pathlib import Path

import yaml

from mathvault.boards import aggregate_vault
from mathvault.models import MathVaultConfig, ReviewAction, ReviewEvent
from mathvault.supervisor import inspect_vault_state, render_supervisor_report


def test_neutral_metrics_and_supervisor_watchlist(tmp_path: Path):
    # 1 つのターゲット定理に 4 つの葉ノード（同一 Author）だけが依存する星型スパム構造
    extracted = tmp_path / "extracted.json"
    extracted.write_text(
        json.dumps(
            {
                "lean_version": "4.36.0",
                "propositions": [
                    {
                        "name": "Vault.Spam.Target",
                        "module": "Vault.Spam",
                        "type_pretty": "True",
                        "dependencies": [],
                        "axioms": [],
                        "has_direct_sorry": False,
                    },
                    *[
                        {
                            "name": f"Vault.Spam.Leaf{i}",
                            "module": "Vault.Spam",
                            "type_pretty": "True",
                            "dependencies": ["Vault.Spam.Target"],
                            "axioms": [],
                            "has_direct_sorry": False,
                        }
                        for i in range(4)
                    ],
                    {
                        "name": "Vault.Clean.Base",
                        "module": "Vault.Clean",
                        "type_pretty": "True",
                        "dependencies": [],
                        "axioms": [],
                        "has_direct_sorry": False,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    attributions = tmp_path / "attributions.yaml"
    attributions.write_text(
        yaml.safe_dump(
            {
                "propositions": {
                    "Vault.Spam.Target": {"author": "sybil_1", "solver": "sybil_1"},
                    **{
                        f"Vault.Spam.Leaf{i}": {"author": "sybil_1", "solver": "sybil_1"}
                        for i in range(4)
                    },
                    "Vault.Clean.Base": {"author": "alice", "solver": "alice"},
                }
            }
        ),
        encoding="utf-8",
    )
    reviews = tmp_path / "reviews.jsonl"
    reviews.write_text("", encoding="utf-8")

    state = aggregate_vault(extracted, reviews, None, attributions, MathVaultConfig())

    target = state.propositions["Vault.Spam.Target"]
    assert target.dependent_count == 4
    assert target.leaf_dependent_ratio == 1.0
    assert target.unique_dependent_authors == 1
    assert target.has_approved_in_component is False

    findings = inspect_vault_state(state)
    assert len(findings) == 1
    assert findings[0].proposition == "Vault.Spam.Target"
    assert findings[0].severity == "alert"
    assert len(findings[0].signals) == 3

    md = render_supervisor_report(findings, state)
    assert "ALERT" in md
    assert "Vault.Spam.Target" in md


def test_supervisor_skips_approved_propositions(tmp_path: Path):
    extracted = tmp_path / "extracted.json"
    extracted.write_text(
        json.dumps(
            {
                "lean_version": "4.36.0",
                "propositions": [
                    {
                        "name": "Vault.Core.Hub",
                        "module": "Vault.Core",
                        "type_pretty": "True",
                        "dependencies": [],
                        "axioms": [],
                        "has_direct_sorry": False,
                    },
                    *[
                        {
                            "name": f"Vault.Core.Cor{i}",
                            "module": "Vault.Core",
                            "type_pretty": "True",
                            "dependencies": ["Vault.Core.Hub"],
                            "axioms": [],
                            "has_direct_sorry": False,
                        }
                        for i in range(3)
                    ],
                ],
            }
        ),
        encoding="utf-8",
    )
    attributions = tmp_path / "attributions.yaml"
    attributions.write_text(
        yaml.safe_dump(
            {
                "propositions": {
                    "Vault.Core.Hub": {"author": "alice", "solver": "alice"},
                    **{
                        f"Vault.Core.Cor{i}": {"author": "alice", "solver": "alice"}
                        for i in range(3)
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    reviewers = tmp_path / "reviewers.yaml"
    reviewers.write_text(
        yaml.safe_dump(
            {
                "reviewers": {
                    "rev1": {"external_boost": 30.0},
                    "rev2": {"external_boost": 30.0},
                    "rev3": {"external_boost": 30.0},
                }
            }
        ),
        encoding="utf-8",
    )
    reviews = tmp_path / "reviews.jsonl"
    evs = [
        ReviewEvent(
            event_id=f"ev-{idx}",
            timestamp=f"2026-12-10T0{idx}:00:00Z",
            actor=actor,
            proposition="Vault.Core.Hub",
            action=ReviewAction.APPROVE,
        ).to_dict()
        for idx, actor in enumerate(("rev1", "rev2", "rev3"), start=1)
    ]
    reviews.write_text("\n".join(json.dumps(e) for e in evs) + "\n", encoding="utf-8")

    state = aggregate_vault(extracted, reviews, reviewers, attributions, MathVaultConfig())
    assert state.propositions["Vault.Core.Hub"].has_approved_in_component is True
    assert inspect_vault_state(state) == []
