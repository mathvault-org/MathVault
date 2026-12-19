"""高 PageRank 定理の不自然な引用偏りを検知する Supervisor（監視レイヤー）。

重要度の高い未承認定理に対してスパム的引用（葉ノード集中・単一 Author 集中・孤立 Unreviewed 島）
の兆候を抽出し、人間や巡回エージェントが `/approve` / `/dispute` 判断するための監視リストを出す。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mathvault.models import ReviewStatus, VaultState


@dataclass
class SupervisorFinding:
    """Supervisor が抽出した 1 件分の監視対象命題と検知シグナル。"""

    proposition: str
    pagerank: float
    severity: str  # "watch" | "alert"
    signals: list[str]
    metrics: dict[str, Any]


def inspect_vault_state(
    state: VaultState,
    *,
    min_dependents: int = 2,
    top_pagerank_ratio: float = 1.25,
) -> list[SupervisorFinding]:
    """`state.json` の中立なグラフ指標を点検し、優先監査すべき高 PageRank 命題を抽出する。"""
    if not state.propositions:
        return []

    avg_pr = 1.0 / len(state.propositions)
    pr_threshold = avg_pr * top_pagerank_ratio
    findings: list[SupervisorFinding] = []

    for prop in state.propositions.values():
        if prop.review_status == ReviewStatus.APPROVED or prop.pagerank < pr_threshold:
            continue

        signals: list[str] = []
        if prop.dependent_count >= min_dependents and prop.leaf_dependent_ratio >= 0.8:
            signals.append("leaf_fan_in: 被引用の大部分が葉ノード（低PageRank）に集中")
        if prop.dependent_count >= min_dependents and prop.unique_dependent_authors <= 1:
            signals.append("single_author_citations: 引用元が単一 Author に集中")
        if not prop.has_approved_in_component and prop.dependent_count >= 1:
            signals.append("unreviewed_island: 連結成分内に Approved 命題が 0 件")

        if signals:
            severity = "alert" if (len(signals) >= 2 and prop.dependent_count >= 3) else "watch"
            findings.append(
                SupervisorFinding(
                    proposition=prop.name,
                    pagerank=prop.pagerank,
                    severity=severity,
                    signals=signals,
                    metrics={
                        "dependent_count": prop.dependent_count,
                        "leaf_dependent_ratio": prop.leaf_dependent_ratio,
                        "unique_dependent_authors": prop.unique_dependent_authors,
                        "has_approved_in_component": prop.has_approved_in_component,
                    },
                )
            )

    findings.sort(key=lambda f: (0 if f.severity == "alert" else 1, -f.pagerank, f.proposition))
    return findings


def render_supervisor_report(findings: list[SupervisorFinding], state: VaultState) -> str:
    """Supervisor の監視結果を Markdown 形式の Watchlist へ整形する。"""
    lines = [
        "## MathVault Supervisor Watchlist",
        "",
        f"> Total Propositions: **{len(state.propositions)}** | Flagged: **{len(findings)}**",
        "",
    ]
    if not findings:
        lines.append("No anomalous high-PageRank unreviewed propositions detected.")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Severity | Proposition | PageRank | Deps (Leaf%) | Unique Authors | Signals |",
            "| :---: | :--- | :---: | :---: | :---: | :--- |",
        ]
    )
    for f in findings:
        badge = "ALERT" if f.severity == "alert" else "WATCH"
        dep_cnt = f.metrics["dependent_count"]
        leaf_pct = round(float(f.metrics["leaf_dependent_ratio"]) * 100)
        uniq_auth = f.metrics["unique_dependent_authors"]
        sig_text = " / ".join(f.signals)
        lines.append(
            f"| `{badge}` | `{f.proposition}` | {f.pagerank:.4f} | "
            f"{dep_cnt} ({leaf_pct}%) | {uniq_auth} | {sig_text} |"
        )

    lines.extend(
        [
            "",
            "*Note: Supervisor findings are advisory only (no auto-penalty). "
            "Reviewers should inspect listed statements and issue `/approve` or `/dispute`.*",
        ]
    )
    return "\n".join(lines) + "\n"
