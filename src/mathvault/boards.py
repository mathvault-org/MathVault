"""集計パイプライン（グラフ・PageRank・レビュー）とボード出力（BOARDS.md / docs/state.json）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from mathvault.github_sync import load_review_events
from mathvault.graph import analyze_graph
from mathvault.models import (
    ExtractedProposition,
    MachineStatus,
    MathVaultConfig,
    PropositionState,
    ReviewStatus,
    VaultState,
    compute_type_hash,
)
from mathvault.reviews import (
    ExternalReviewerProfile,
    compute_user_rankings,
    evaluate_reviews,
    sorted_reviewer_leaderboard,
    sorted_solver_leaderboard,
)

# =============================================================================
# 入力ファイル読み込み ＆ 全体集計パイプライン
# =============================================================================


def load_external_profiles(path: Path | None) -> dict[str, ExternalReviewerProfile]:
    """`data/reviewers.yaml` から外部学術実績・Mathlib 実績による基礎ブーストを読み込む。"""
    if path is None or not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    profiles: dict[str, ExternalReviewerProfile] = {}
    for username, entry in (raw.get("reviewers") or {}).items():
        entry = entry or {}
        profiles[str(username)] = ExternalReviewerProfile(
            username=str(username),
            external_boost=float(entry.get("external_boost", 0.0)),
            credentials=[str(c) for c in entry.get("credentials", [])],
        )
    return profiles


def load_attributions(path: Path | None) -> dict[str, dict[str, Any]]:
    """`data/attributions.yaml` から命題ごとの作者（author）と解決者（solver / solvers）を読む。"""
    if path is None or not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    attributions: dict[str, dict[str, Any]] = {}
    for prop_name, entry in (raw.get("propositions") or {}).items():
        entry = entry or {}
        solvers_list = [str(s) for s in entry.get("solvers", []) if s]
        weights_raw = entry.get("solver_weights") or {}
        solver_weights = {str(k): float(v) for k, v in weights_raw.items() if float(v) > 0}
        attributions[str(prop_name)] = {
            "author": str(entry.get("author", "unknown")),
            "solver": str(entry["solver"]) if entry.get("solver") else "",
            "solvers": solvers_list,
            "solver_weights": solver_weights,
        }
    return attributions


def aggregate_vault(
    extracted_path: Path,
    reviews_path: Path | None,
    reviewers_path: Path | None,
    attributions_path: Path | None,
    config: MathVaultConfig,
    generated_at: str | None = None,
) -> VaultState:
    """抽出結果・レビュー台帳・外部実績を統合し、Vault 全体の最新状態を生成する。"""
    raw_extract: dict[str, Any] = json.loads(extracted_path.read_text(encoding="utf-8"))
    extracted = [
        ExtractedProposition.from_dict(p) for p in raw_extract.get("propositions", [])
    ]
    lean_version = str(raw_extract.get("lean_version", "unknown"))

    # 1. 依存関係グラフ解析・機械検証ステータス・PageRank・ドミノ数を算出
    graph_res = analyze_graph(extracted, config)

    # 2. 作者・解決者・外部実績・レビュー履歴を読み込む
    attributions = load_attributions(attributions_path)
    external_profiles = load_external_profiles(reviewers_path)
    events = load_review_events(reviews_path) if reviews_path else []

    authors: dict[str, str] = {}
    solvers: dict[str, str | None] = {}
    solver_lists: dict[str, list[str]] = {}
    solver_weights_map: dict[str, dict[str, float]] = {}
    for prop in extracted:
        attr = attributions.get(prop.name, {})
        author = str(attr.get("author") or "unknown")
        # 初期投稿時点で証明済み（Verified）なら作者をそのまま solver とみなす
        solver = str(attr.get("solver") or "") or (
            author if graph_res.machine_statuses[prop.name] == MachineStatus.VERIFIED else None
        )
        prop_solvers = list(attr.get("solvers") or [])
        if solver and solver != "unknown" and solver not in prop_solvers:
            prop_solvers.append(solver)
        authors[prop.name] = author
        solvers[prop.name] = solver
        solver_lists[prop.name] = prop_solvers
        solver_weights_map[prop.name] = dict(attr.get("solver_weights") or {})

    # 3. レビュー台帳を時系列リプレイし、第2軸ステータスと Reviewer スコアを算出
    current_type_hashes = {p.name: compute_type_hash(p.type_pretty) for p in extracted}
    review_res = evaluate_reviews(
        proposition_names=[p.name for p in extracted],
        machine_statuses=graph_res.machine_statuses,
        authors=authors,
        events=events,
        external_profiles=external_profiles,
        config=config,
        current_type_hashes=current_type_hashes,
    )

    # 3.5. Supervisor 監視用の中立なグラフ構造指標（連結成分内の Approved 有無など）を算出
    all_names = [p.name for p in extracted]
    undirected: dict[str, set[str]] = {n: set() for n in all_names}
    for src_name, dst_name in graph_res.edges:
        undirected[src_name].add(dst_name)
        undirected[dst_name].add(src_name)

    comp_id: dict[str, int] = {}
    comp_has_approved: dict[int, bool] = {}
    for start in all_names:
        if start in comp_id:
            continue
        cid = len(comp_has_approved)
        has_app = False
        stack = [start]
        comp_id[start] = cid
        while stack:
            cur = stack.pop()
            if review_res.proposition_reviews[cur].review_status == ReviewStatus.APPROVED:
                has_app = True
            for nxt in undirected[cur]:
                if nxt not in comp_id:
                    comp_id[nxt] = cid
                    stack.append(nxt)
        comp_has_approved[cid] = has_app

    # 4. 各命題の 2 軸ステータスと各種指標を 1 つの辞書にまとめる
    propositions: dict[str, PropositionState] = {}
    for prop in extracted:
        name = prop.name
        rev = review_res.proposition_reviews[name]
        disproved_deps = graph_res.disproved_dependencies[name]
        deps_on_me = graph_res.dependents[name]
        dep_count = len(deps_on_me)
        leaf_count = sum(1 for d in deps_on_me if len(graph_res.dependents[d]) == 0)
        leaf_ratio = round(leaf_count / dep_count, 4) if dep_count > 0 else 0.0
        unique_authors = len(
            {authors[d] for d in deps_on_me if authors.get(d) and authors[d] != "unknown"}
        )

        propositions[name] = PropositionState(
            name=name,
            module=prop.module,
            type_pretty=prop.type_pretty,
            author=authors[name],
            solver=solvers[name],
            solvers=solver_lists[name],
            solver_weights=solver_weights_map[name],
            machine_status=graph_res.machine_statuses[name],
            review_status=rev.review_status,
            dispute_state=rev.dispute_state,
            pagerank=round(graph_res.pageranks.get(name, 0.0), 6),
            dependencies=sorted(
                d for d in prop.dependencies if d in graph_res.machine_statuses
            ),
            dependents=deps_on_me,
            unresolved_hypotheses=graph_res.unresolved_hypotheses[name],
            has_disproved_dependency=len(disproved_deps) > 0,
            disproved_dependencies=disproved_deps,
            disproof_of=prop.disproof_of,
            disproved_by=graph_res.disproved_by.get(name),
            unauthorized_axioms=graph_res.unauthorized_axioms[name],
            direct_domino_count=graph_res.direct_domino_counts[name],
            total_downstream_count=graph_res.total_downstream_counts[name],
            dependent_count=dep_count,
            leaf_dependent_ratio=leaf_ratio,
            unique_dependent_authors=unique_authors,
            has_approved_in_component=comp_has_approved[comp_id[name]],
            approval_points=round(rev.approval_points, 2),
            approval_threshold=config.review.approval_threshold,
            approvers={k: round(v, 2) for k, v in rev.approvers.items()},
            dispute_initiator=rev.dispute_initiator,
            dispute_reason=rev.dispute_reason,
            dispute_confirm_points=round(rev.dispute_confirm_points, 2),
            dispute_reject_points=round(rev.dispute_reject_points, 2),
        )

    # 5. 2 軸ユーザーランキングと全体サマリを生成
    users = compute_user_rankings(propositions, review_res.user_ledgers, config)
    summary = {
        "total_propositions": len(propositions),
        "machine_counts": {
            status.value: sum(1 for p in propositions.values() if p.machine_status == status)
            for status in MachineStatus
        },
        "review_counts": {
            status.value: sum(1 for p in propositions.values() if p.review_status == status)
            for status in ReviewStatus
        },
        "disproved_dependency_warnings": sum(
            1 for p in propositions.values() if p.has_disproved_dependency
        ),
        "total_users": len(users),
    }

    timestamp = generated_at or datetime.now(UTC).isoformat(timespec="seconds")
    return VaultState(
        generated_at=timestamp,
        lean_version=lean_version,
        propositions=propositions,
        edges=graph_res.edges,
        users=users,
        summary=summary,
    )


# =============================================================================
# Markdown ボード（BOARDS.md）＆ 静的ダッシュボード用 JSON 出力
# =============================================================================


def render_markdown_boards(state: VaultState) -> str:
    """`BOARDS.md` 用の Markdown 文字列（2つのボード＋警告＋2軸ランキング）を生成する。"""
    mc = state.summary.get("machine_counts", {})
    rc = state.summary.get("review_counts", {})

    lines: list[str] = [
        "# MathVault Boards",
        "",
        f"> Generated at `{state.generated_at}` | Lean `{state.lean_version}` | "
        f"Total Propositions: **{state.summary.get('total_propositions', 0)}**",
        "",
        "## Overview",
        "",
        "| Machine Status | Count | External Review Status | Count |",
        "| :--- | :---: | :--- | :---: |",
        f"| `Verified` | {mc.get('Verified', 0)} | `Approved` | {rc.get('Approved', 0)} |",
        f"| `Conditional` | {mc.get('Conditional', 0)} | "
        f"`Unreviewed` | {rc.get('Unreviewed', 0)} |",
        f"| `Hypothesis` | {mc.get('Hypothesis', 0)} | `Disputed` | {rc.get('Disputed', 0)} |",
        f"| `Disproved` | {mc.get('Disproved', 0)} | Warnings (Disproved Dep) | "
        f"{state.summary.get('disproved_dependency_warnings', 0)} |",
        "",
    ]

    # ボード①：未解決ボード（Hypothesis を PageRank 降順に表示）
    hypotheses = sorted(
        [p for p in state.propositions.values() if p.machine_status == MachineStatus.HYPOTHESIS],
        key=lambda p: (-p.pagerank, -p.direct_domino_count, p.name),
    )
    lines.extend([
        "## 1. Unsolved Board (`Hypothesis` — Sorted by PageRank)",
        "",
        "Solving higher-ranked hypotheses unlocks downstream `Conditional` "
        "theorems into `Verified`.",
        "",
    ])
    if hypotheses:
        lines.extend([
            "| Rank | Proposition | Status | PageRank | Direct Domino | Downstream | Author |",
            "| :---: | :--- | :--- | :---: | :---: | :---: | :--- |",
        ])
        for idx, prop in enumerate(hypotheses, start=1):
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            lines.append(
                f"| {idx} | `{prop.name}` | {badge} | "
                f"{prop.pagerank:.4f} | {prop.direct_domino_count} | "
                f"{prop.total_downstream_count} | `{prop.author}` |"
            )
    else:
        lines.append("_No open hypotheses._")
    lines.append("")

    # ボード②：承認待ちボード（Unreviewed を PageRank 降順に表示）
    unreviewed = sorted(
        [p for p in state.propositions.values() if p.review_status == ReviewStatus.UNREVIEWED],
        key=lambda p: (-p.pagerank, p.name),
    )
    lines.extend([
        "## 2. Review Queue Board (`Unreviewed` — Sorted by PageRank)",
        "",
        "Propositions awaiting specification review (`Approved` requires "
        "multi-reviewer consensus).",
        "",
    ])
    if unreviewed:
        lines.extend([
            "| Rank | Proposition | Status | PageRank | Approval Progress | Author |",
            "| :---: | :--- | :--- | :---: | :---: | :--- |",
        ])
        for idx, prop in enumerate(unreviewed, start=1):
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            warn = " ⚠️" if prop.has_disproved_dependency else ""
            progress = f"{prop.approval_points:.0f} / {prop.approval_threshold:.0f} pt"
            lines.append(
                f"| {idx} | `{prop.name}`{warn} | {badge} | "
                f"{prop.pagerank:.4f} | {progress} | `{prop.author}` |"
            )
    else:
        lines.append("_No propositions awaiting review._")
    lines.append("")

    # 反証済み（Disproved）・疑義あり（Disputed）・反証依存警告の一覧
    alerts = sorted(
        [
            p
            for p in state.propositions.values()
            if p.review_status == ReviewStatus.DISPUTED
            or p.machine_status == MachineStatus.DISPROVED
            or p.has_disproved_dependency
        ],
        key=lambda p: (-p.pagerank, p.name),
    )
    if alerts:
        lines.extend([
            "## Alerts: Disproved & Disputed Propositions",
            "",
            "| Proposition | Status | Details |",
            "| :--- | :--- | :--- |",
        ])
        for prop in alerts:
            details: list[str] = []
            if prop.disproved_by:
                details.append(f"Disproved by `{prop.disproved_by}`")
            if prop.has_disproved_dependency:
                deps = ", ".join(f"`{d}`" for d in prop.disproved_dependencies)
                details.append(f"⚠️ Depends on disproved proposition: {deps}")
            if prop.review_status == ReviewStatus.DISPUTED:
                details.append(
                    f"Dispute ({prop.dispute_state.value}) by `{prop.dispute_initiator}`: "
                    f"{prop.dispute_reason}"
                )
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            lines.append(f"| `{prop.name}` | {badge} | {'; '.join(details)} |")
        lines.append("")

    # 2 軸ユーザーランキング
    solvers = sorted_solver_leaderboard(state.users)
    reviewers = sorted_reviewer_leaderboard(state.users)

    lines.extend([
        "## 2-Axis User Leaderboard",
        "",
        "### Solver Rank (Sum of Verified PageRank)",
        "",
    ])
    if solvers:
        lines.extend([
            "| Rank | User | Solver Score | Verified Theorems |",
            "| :---: | :--- | :---: | :---: |",
        ])
        for idx, u in enumerate(solvers, start=1):
            lines.append(f"| {idx} | `{u.username}` | {u.solver_score:.4f} | {u.verified_count} |")
    else:
        lines.append("_No verified theorems attributed yet._")
    lines.append("")

    lines.extend([
        "### Reviewer Rank (Specification Audit Weight)",
        "",
        "| Rank | User | Reviewer Score | Base | External Boost | Community Delta | Penalties |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for idx, u in enumerate(reviewers, start=1):
        lines.append(
            f"| {idx} | `{u.username}` | {u.reviewer_score:.1f} | "
            f"{u.base_score:.1f} | {u.external_boost:.1f} | "
            f"{u.community_delta:+.1f} | -{u.penalties:.1f} |"
        )
    lines.append("")

    return "\n".join(lines)


def build_agent_tasks(
    state: VaultState,
    allowed_axioms: tuple[str, ...] = ("propext", "Classical.choice", "Quot.sound"),
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """AI エージェント向けに未解決 `Hypothesis` を優先度順のタスク JSON へ整形する。"""
    root = repo_root or Path(".")
    hypotheses = sorted(
        [p for p in state.propositions.values() if p.machine_status == MachineStatus.HYPOTHESIS],
        key=lambda p: (-p.pagerank, -p.direct_domino_count, p.name),
    )

    tasks: list[dict[str, Any]] = []
    for idx, prop in enumerate(hypotheses, start=1):
        mod_rel = prop.module.replace(".", "/") if prop.module else ""
        file_path = f"{mod_rel}.lean" if mod_rel else ""
        doc_rel = f"{mod_rel}.md" if mod_rel else ""
        related_doc = doc_rel if (doc_rel and (root / doc_rel).is_file()) else None
        tasks.append({
            "rank": idx,
            "name": prop.name,
            "module": prop.module,
            "file_path": file_path,
            "related_doc": related_doc,
            "type_pretty": prop.type_pretty,
            "review_status": prop.review_status.value,
            "pagerank": prop.pagerank,
            "direct_domino_count": prop.direct_domino_count,
            "total_downstream_count": prop.total_downstream_count,
            "author": prop.author,
            "disproof_name": f"{prop.name}_disproof",
            "allowed_axioms": list(allowed_axioms),
        })

    return {
        "generated_at": state.generated_at,
        "lean_version": state.lean_version,
        "repository": "https://github.com/mathvault-org/MathVault",
        "dashboard": "https://mathvault-org.github.io/MathVault/",
        "agents_guide": "https://github.com/mathvault-org/MathVault/blob/main/AGENTS.md",
        "rules": {
            "allowed_pr_prefixes": ["Vault/"],
            "allowed_pr_files": ["Vault.lean"],
            "allowed_pr_extensions": [".lean", ".md"],
            "forbidden_syntax": [
                "import Lean",
                "unsafe",
                "@[extern]",
                "@[implemented_by]",
                "@[init]",
                "@[builtin_init]",
                "macro/macro_rules/elab/elab_rules/syntax/declare_syntax_cat",
            ],
            "immutability": (
                "Do not rewrite, delete, or re-introduce sorry into existing propositions; "
                "Verified+Approved propositions are permanently locked (Vault Lock)."
            ),
            "check_before_pr": (
                "Run `uv run mathvault check-pr-paths --files <changed_files>` "
                "and check open PRs to avoid duplicate work."
            ),
        },
        "total_open_tasks": len(tasks),
        "tasks": tasks,
    }


def write_outputs(
    state: VaultState,
    state_path: Path | None = None,
    markdown_path: Path | None = None,
    docs_dir: Path | None = None,
    allowed_axioms: tuple[str, ...] = ("propext", "Classical.choice", "Quot.sound"),
    repo_root: Path | None = None,
) -> None:
    """`data/state.json`・`BOARDS.md`・`docs/state.json`・`docs/tasks.json` を書き出す。"""
    payload = json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if state_path is not None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(payload, encoding="utf-8")

    if markdown_path is not None:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown_boards(state), encoding="utf-8")

    if docs_dir is not None:
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / "state.json").write_text(payload, encoding="utf-8")
        tasks_data = build_agent_tasks(state, allowed_axioms=allowed_axioms, repo_root=repo_root)
        tasks_payload = json.dumps(tasks_data, indent=2, ensure_ascii=False) + "\n"
        (docs_dir / "tasks.json").write_text(tasks_payload, encoding="utf-8")
