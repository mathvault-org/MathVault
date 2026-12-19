"""依存関係グラフの構築・機械検証ステータス判定・PageRank・ドミノ効果の計算。"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from mathvault.models import ExtractedProposition, MachineStatus, MathVaultConfig


@dataclass
class GraphAnalysisResult:
    """グラフ解析の出力一式。"""

    graph: nx.DiGraph
    edges: list[tuple[str, str]]
    machine_statuses: dict[str, MachineStatus]
    pageranks: dict[str, float]
    dependents: dict[str, list[str]]
    unresolved_hypotheses: dict[str, list[str]]
    disproved_dependencies: dict[str, list[str]]
    disproved_by: dict[str, str]
    unauthorized_axioms: dict[str, list[str]]
    direct_domino_counts: dict[str, int]
    total_downstream_counts: dict[str, int]


def _compute_pagerank(
    graph: nx.DiGraph,
    alpha: float,
    max_iter: int,
    tol: float,
) -> dict[str, float]:
    """べき乗法（Power Iteration）によるシンプルな PageRank 計算。

    NumPy / SciPy などの重い数値計算ライブラリに依存せず、純粋な Python だけで計算する。
    グラフの辺は「依存元 -> 依存先」に向いているため、多くの定理から引用される
    基盤定理や重要な Hypothesis ほど高い PageRank スコアを得る。
    """
    node_count = graph.number_of_nodes()
    if node_count == 0:
        return {}
    if graph.number_of_edges() == 0:
        uniform = 1.0 / node_count
        return {node: uniform for node in graph.nodes}

    nodes = list(graph.nodes)
    scores: dict[str, float] = {node: 1.0 / node_count for node in nodes}
    dangling_nodes = [node for node in nodes if graph.out_degree(node) == 0]
    out_degree = {node: graph.out_degree(node) for node in nodes}

    for _ in range(max_iter):
        prev_scores = scores
        # 全ノードへ均等に配られるランダムジャンプ分（1 - alpha）を初期化
        base = (1.0 - alpha) / node_count
        scores = {node: base for node in nodes}

        # 出次数が 0 のノード（どこにも依存していない基礎定理）が持つスコアは全ノードに均等分配
        dangling_sum = 0.0
        for node in dangling_nodes:
            dangling_sum += prev_scores[node]
        dangling_share = alpha * dangling_sum / node_count
        for node in nodes:
            scores[node] += dangling_share

        # 各ノードのスコアを依存先（successors）へ分配する
        for src in nodes:
            deg = out_degree[src]
            if deg == 0:
                continue
            share = alpha * prev_scores[src] / deg
            for dst in graph.successors(src):
                scores[dst] += share

        # 変化量の合計が許容誤差（tol）未満になったら収束とみなして終了
        diff = sum(abs(scores[node] - prev_scores[node]) for node in nodes)
        if diff < node_count * tol:
            return scores

    return scores


def analyze_graph(
    propositions: list[ExtractedProposition],
    config: MathVaultConfig,
) -> GraphAnalysisResult:
    """命題リストから依存グラフを構築し、各種メトリクスを算出する。"""
    by_name = {prop.name: prop for prop in propositions}
    allowed_axioms = set(config.lean.allowed_axioms)

    # 1. 有向グラフを構築（辺の向き：定理 -> 依存している定理）
    graph = nx.DiGraph()
    for prop in propositions:
        graph.add_node(prop.name)

    edges: list[tuple[str, str]] = []
    dependents: dict[str, list[str]] = {prop.name: [] for prop in propositions}

    for prop in propositions:
        for dep in prop.dependencies:
            if dep in by_name and dep != prop.name:
                graph.add_edge(prop.name, dep)
                edges.append((prop.name, dep))
                dependents[dep].append(prop.name)

    for dep_list in dependents.values():
        dep_list.sort()

    # 2. 不許可の独自 axiom が使われていないか監査する（sorryAx は仮説として別扱い）
    unauthorized_axioms: dict[str, list[str]] = {}
    for prop in propositions:
        bad = []
        for ax in prop.axioms:
            if ax != "sorryAx" and ax not in allowed_axioms:
                bad.append(ax)
        unauthorized_axioms[prop.name] = sorted(bad)

    # 各命題が推移的に依存している全ノードをあらかじめ求める
    trans_deps: dict[str, set[str]] = {}
    for name in by_name:
        trans_deps[name] = nx.descendants(graph, name)

    # 3. 有効な反証（Disproof）を検出する
    # 反証自体に sorry や不正な axiom が残っていてはならないため、依存鎖全体を確認する
    disproved_by: dict[str, str] = {}
    for prop in propositions:
        if not prop.disproof_of or not prop.disproof_type_valid:
            continue
        target = prop.disproof_of
        if target not in by_name:
            continue

        chain = {prop.name} | trans_deps[prop.name]
        chain_is_clean = True
        for node_name in chain:
            node = by_name[node_name]
            if node.has_direct_sorry or "sorryAx" in node.axioms or unauthorized_axioms[node_name]:
                chain_is_clean = False
                break
        if chain_is_clean:
            disproved_by[target] = prop.name

    # 反証されていない「直接 sorry を持つ命題」を未解決仮説（Hypothesis）集合とする
    raw_hypotheses: set[str] = set()
    for prop in propositions:
        if prop.has_direct_sorry and prop.name not in disproved_by:
            raw_hypotheses.add(prop.name)

    # 4. 機械検証ステータス（Hypothesis / Conditional / Verified / Disproved）を判定
    machine_statuses: dict[str, MachineStatus] = {}
    unresolved_hypotheses: dict[str, list[str]] = {prop.name: [] for prop in propositions}
    disproved_dependencies: dict[str, list[str]] = {prop.name: [] for prop in propositions}

    for prop in propositions:
        name = prop.name
        if name in disproved_by:
            machine_statuses[name] = MachineStatus.DISPROVED
            continue
        if prop.has_direct_sorry:
            machine_statuses[name] = MachineStatus.HYPOTHESIS
            continue
        if unauthorized_axioms[name]:
            # 不正公理を含む場合は Verified に昇格させず Conditional 扱いにとどめる
            machine_statuses[name] = MachineStatus.CONDITIONAL
            continue

        dep_hyps = sorted(d for d in trans_deps[name] if d in raw_hypotheses)
        dep_disproved = sorted(d for d in trans_deps[name] if d in disproved_by)
        unresolved_hypotheses[name] = dep_hyps
        disproved_dependencies[name] = dep_disproved

        # 内部補助定義などで依存辺が隠れても sorryAx を含む命題は Verified にしない
        if dep_hyps or dep_disproved or "sorryAx" in prop.axioms:
            machine_statuses[name] = MachineStatus.CONDITIONAL
        else:
            machine_statuses[name] = MachineStatus.VERIFIED

    # 5. PageRank を算出する
    pageranks = _compute_pagerank(
        graph,
        alpha=config.pagerank.alpha,
        max_iter=config.pagerank.max_iter,
        tol=config.pagerank.tol,
    )

    # 6. 各 Hypothesis のドミノ効果（解決した瞬間に Verified になる下流定理数）を算出
    direct_domino_counts: dict[str, int] = {prop.name: 0 for prop in propositions}
    total_downstream_counts: dict[str, int] = {prop.name: 0 for prop in propositions}

    for hyp in raw_hypotheses:
        downstream = []
        for name, status in machine_statuses.items():
            if status == MachineStatus.CONDITIONAL and hyp in unresolved_hypotheses[name]:
                downstream.append(name)

        total_downstream_counts[hyp] = len(downstream)

        # 「残りの未解決仮説が hyp のみ」かつ「反証済み依存がない」定理だけが即座に Verified になる
        direct_count = 0
        for name in downstream:
            if unresolved_hypotheses[name] == [hyp] and not disproved_dependencies[name]:
                direct_count += 1
        direct_domino_counts[hyp] = direct_count

    return GraphAnalysisResult(
        graph=graph,
        edges=sorted(edges),
        machine_statuses=machine_statuses,
        pageranks=pageranks,
        dependents=dependents,
        unresolved_hypotheses=unresolved_hypotheses,
        disproved_dependencies=disproved_dependencies,
        disproved_by=disproved_by,
        unauthorized_axioms=unauthorized_axioms,
        direct_domino_counts=direct_domino_counts,
        total_downstream_counts=total_downstream_counts,
    )
