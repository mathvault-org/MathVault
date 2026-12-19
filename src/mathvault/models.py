"""MathVault のデータ型定義と設定ファイル（config/mathvault.yaml）の読み込み。"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml


def compute_type_hash(type_pretty: str) -> str:
    """命題の型文字列（`type_pretty`）から改ざん検知用の短縮 SHA-256 ハッシュを算出する。"""
    return hashlib.sha256(type_pretty.strip().encode("utf-8")).hexdigest()[:16]

# =============================================================================
# 設定クラス群（config/mathvault.yaml に対応）
# =============================================================================


@dataclass
class LeanConfig:
    """Lean 4 側の検証・抽出に関する設定。"""

    # Lean 標準で許容される基礎公理のみを許可し、独自 axiom の混入を防ぐ
    allowed_axioms: tuple[str, ...] = ("propext", "Classical.choice", "Quot.sound")
    vault_prefix: str = "Vault."
    default_module: str = "Vault"


@dataclass
class KernelsConfig:
    """多重カーネル検証（Lean 4 / lean4lean / nanoda）の実行設定。"""

    required: tuple[str, ...] = ("lean4", "nanoda")
    optional: tuple[str, ...] = ("lean4lean",)
    timeout_seconds: int = 600
    lean4_command: tuple[str, ...] = ("lake", "build")
    lean4lean_command: tuple[str, ...] = ("lake", "exe", "lean4lean")
    lean4export_command: tuple[str, ...] = ("lake", "exe", "lean4export")
    nanoda_command: tuple[str, ...] = ("nanoda",)


@dataclass
class PageRankConfig:
    """PageRank 計算のハイパーパラメータ。"""

    alpha: float = 0.85
    max_iter: int = 100
    tol: float = 1.0e-6


@dataclass
class ReviewConfig:
    """外部承認（Approved / Disputed）の閾値と 1 人あたり上限キャップ。"""

    # 承認に必要な合計ポイント（上限 40pt なら最低 3 人以上の合意が必須になる）
    approval_threshold: float = 100.0
    dispute_confirm_threshold: float = 100.0
    dispute_reject_threshold: float = 100.0
    per_reviewer_cap: float = 40.0
    # 1 名で即時 Disputed ブレーキを踏める最低 Reviewer スコア
    min_reviewer_score_to_dispute: float = 20.0
    # 新規ユーザーにも初期スコアを与え、立ち上げ初期のデッドロックを防ぐ
    base_reviewer_score: float = 10.0
    # 実績ゼロ（external_boost=0 かつ community_delta<=0）アカウント群の合計寄与上限（Sybil 対策）
    unverified_pool_cap: float = 20.0


@dataclass
class ScoringConfig:
    """Reviewer スコアの加点・減点ルール。"""

    approved_hypothesis_bonus: float = 5.0
    accurate_approval_bonus: float = 2.0
    confirmed_dispute_initiator_bonus: float = 15.0
    confirmed_dispute_confirmer_bonus: float = 5.0
    faulty_approval_penalty: float = 25.0
    rejected_dispute_initiator_penalty: float = 15.0
    rejected_dispute_confirmer_penalty: float = 5.0
    min_reviewer_score: float = 0.0
    # 同じ定理内で複数人が sorry を埋めた場合、完遂者に優先配分する割合（0.5 = 50%）
    finisher_share: float = 0.5


@dataclass
class SecurityConfig:
    """コントリビュータ PR が変更してよいファイルの制限設定。"""

    allowed_pr_prefixes: tuple[str, ...] = ("Vault/",)
    allowed_pr_files: tuple[str, ...] = ("Vault.lean",)
    # Vault/ 配下でも PDF 等のバイナリ混入を防ぐため .lean と .md のみ許可する
    allowed_pr_extensions: tuple[str, ...] = (".lean", ".md")
    bypass_labels: tuple[str, ...] = ("maintainer-infra",)


@dataclass
class MathVaultConfig:
    """MathVault 全体の設定をまとめるルートオブジェクト。"""

    lean: LeanConfig = field(default_factory=LeanConfig)
    kernels: KernelsConfig = field(default_factory=KernelsConfig)
    pagerank: PageRankConfig = field(default_factory=PageRankConfig)
    review: ReviewConfig = field(default_factory=ReviewConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)


def _str_tuple(raw_value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
    """YAML のリストを文字列タプルに変換する。未指定なら既定値を返す。"""
    if raw_value is None:
        return default
    return tuple(str(item) for item in raw_value)


def load_config(path: Path | str | None = None) -> MathVaultConfig:
    """YAML ファイルから設定を読み込む。ファイルが無ければ既定値を返す。"""
    if path is None:
        return MathVaultConfig()
    cfg_path = Path(path)
    if not cfg_path.exists():
        return MathVaultConfig()

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    lean_raw = raw.get("lean", {})
    kern_raw = raw.get("kernels", {})
    pr_raw = raw.get("pagerank", {})
    rev_raw = raw.get("review", {})
    score_raw = raw.get("scoring", {})
    sec_raw = raw.get("security", {})

    return MathVaultConfig(
        lean=LeanConfig(
            allowed_axioms=_str_tuple(
                lean_raw.get("allowed_axioms"), LeanConfig.allowed_axioms
            ),
            vault_prefix=str(lean_raw.get("vault_prefix", LeanConfig.vault_prefix)),
            default_module=str(
                lean_raw.get("default_module", LeanConfig.default_module)
            ),
        ),
        kernels=KernelsConfig(
            required=_str_tuple(kern_raw.get("required"), KernelsConfig.required),
            optional=_str_tuple(kern_raw.get("optional"), KernelsConfig.optional),
            timeout_seconds=int(
                kern_raw.get("timeout_seconds", KernelsConfig.timeout_seconds)
            ),
            lean4_command=_str_tuple(
                kern_raw.get("lean4_command"), KernelsConfig.lean4_command
            ),
            lean4lean_command=_str_tuple(
                kern_raw.get("lean4lean_command"), KernelsConfig.lean4lean_command
            ),
            lean4export_command=_str_tuple(
                kern_raw.get("lean4export_command"), KernelsConfig.lean4export_command
            ),
            nanoda_command=_str_tuple(
                kern_raw.get("nanoda_command"), KernelsConfig.nanoda_command
            ),
        ),
        pagerank=PageRankConfig(
            alpha=float(pr_raw.get("alpha", PageRankConfig.alpha)),
            max_iter=int(pr_raw.get("max_iter", PageRankConfig.max_iter)),
            tol=float(pr_raw.get("tol", PageRankConfig.tol)),
        ),
        review=ReviewConfig(
            approval_threshold=float(
                rev_raw.get("approval_threshold", ReviewConfig.approval_threshold)
            ),
            dispute_confirm_threshold=float(
                rev_raw.get(
                    "dispute_confirm_threshold", ReviewConfig.dispute_confirm_threshold
                )
            ),
            dispute_reject_threshold=float(
                rev_raw.get(
                    "dispute_reject_threshold", ReviewConfig.dispute_reject_threshold
                )
            ),
            per_reviewer_cap=float(
                rev_raw.get("per_reviewer_cap", ReviewConfig.per_reviewer_cap)
            ),
            min_reviewer_score_to_dispute=float(
                rev_raw.get(
                    "min_reviewer_score_to_dispute",
                    ReviewConfig.min_reviewer_score_to_dispute,
                )
            ),
            base_reviewer_score=float(
                rev_raw.get("base_reviewer_score", ReviewConfig.base_reviewer_score)
            ),
            unverified_pool_cap=float(
                rev_raw.get("unverified_pool_cap", ReviewConfig.unverified_pool_cap)
            ),
        ),
        scoring=ScoringConfig(
            approved_hypothesis_bonus=float(
                score_raw.get(
                    "approved_hypothesis_bonus", ScoringConfig.approved_hypothesis_bonus
                )
            ),
            accurate_approval_bonus=float(
                score_raw.get(
                    "accurate_approval_bonus", ScoringConfig.accurate_approval_bonus
                )
            ),
            confirmed_dispute_initiator_bonus=float(
                score_raw.get(
                    "confirmed_dispute_initiator_bonus",
                    ScoringConfig.confirmed_dispute_initiator_bonus,
                )
            ),
            confirmed_dispute_confirmer_bonus=float(
                score_raw.get(
                    "confirmed_dispute_confirmer_bonus",
                    ScoringConfig.confirmed_dispute_confirmer_bonus,
                )
            ),
            faulty_approval_penalty=float(
                score_raw.get(
                    "faulty_approval_penalty", ScoringConfig.faulty_approval_penalty
                )
            ),
            rejected_dispute_initiator_penalty=float(
                score_raw.get(
                    "rejected_dispute_initiator_penalty",
                    ScoringConfig.rejected_dispute_initiator_penalty,
                )
            ),
            rejected_dispute_confirmer_penalty=float(
                score_raw.get(
                    "rejected_dispute_confirmer_penalty",
                    ScoringConfig.rejected_dispute_confirmer_penalty,
                )
            ),
            min_reviewer_score=float(
                score_raw.get("min_reviewer_score", ScoringConfig.min_reviewer_score)
            ),
            finisher_share=float(
                score_raw.get("finisher_share", ScoringConfig.finisher_share)
            ),
        ),
        security=SecurityConfig(
            allowed_pr_prefixes=_str_tuple(
                sec_raw.get("allowed_pr_prefixes"), SecurityConfig.allowed_pr_prefixes
            ),
            allowed_pr_files=_str_tuple(
                sec_raw.get("allowed_pr_files"), SecurityConfig.allowed_pr_files
            ),
            allowed_pr_extensions=_str_tuple(
                sec_raw.get("allowed_pr_extensions"),
                SecurityConfig.allowed_pr_extensions,
            ),
            bypass_labels=_str_tuple(
                sec_raw.get("bypass_labels"), SecurityConfig.bypass_labels
            ),
        ),
    )


# =============================================================================
# 2軸ステータス・命題・レビュー・ユーザーランクのドメインモデル
# =============================================================================


class MachineStatus(StrEnum):
    """軸①：機械検証ステータス（Lean カーネルによる自動判定）。"""

    HYPOTHESIS = "Hypothesis"
    CONDITIONAL = "Conditional"
    VERIFIED = "Verified"
    DISPROVED = "Disproved"


class ReviewStatus(StrEnum):
    """軸②：外部承認ステータス（人間による仕様妥当性の合議判定）。"""

    UNREVIEWED = "Unreviewed"
    APPROVED = "Approved"
    DISPUTED = "Disputed"


class DisputeState(StrEnum):
    """異議申し立て（Dispute）の進行状態。"""

    NONE = "none"
    OPEN = "open"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class ReviewAction(StrEnum):
    """台帳（reviews.jsonl）に記録されるレビュー操作種別。"""

    APPROVE = "approve"
    DISPUTE = "dispute"
    CONFIRM_DISPUTE = "confirm_dispute"
    REJECT_DISPUTE = "reject_dispute"


@dataclass
class ExtractedProposition:
    """Lean の `mv-extract` が抽出した 1 命題分の生データ。"""

    name: str
    module: str
    type_pretty: str
    dependencies: list[str] = field(default_factory=list)
    axioms: list[str] = field(default_factory=list)
    has_direct_sorry: bool = False
    disproof_of: str | None = None
    disproof_type_valid: bool | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExtractedProposition:
        return cls(
            name=str(data["name"]),
            module=str(data.get("module", "")),
            type_pretty=str(data.get("type_pretty", "")),
            dependencies=[str(d) for d in data.get("dependencies", [])],
            axioms=[str(a) for a in data.get("axioms", [])],
            has_direct_sorry=bool(data.get("has_direct_sorry", False)),
            disproof_of=data.get("disproof_of"),
            disproof_type_valid=data.get("disproof_type_valid"),
        )


@dataclass
class ReviewEvent:
    """追記専用台帳 `data/reviews.jsonl` の 1 行に対応するイベント。"""

    event_id: str
    timestamp: str
    actor: str
    proposition: str
    action: ReviewAction
    reason: str = ""
    source: str = ""
    # /approve 時点の命題型ハッシュ（後から型が書き換わった場合に古い承認を失効させる）
    type_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "proposition": self.proposition,
            "action": self.action.value,
            "reason": self.reason,
            "source": self.source,
            "type_hash": self.type_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReviewEvent:
        return cls(
            event_id=str(data["event_id"]),
            timestamp=str(data["timestamp"]),
            actor=str(data["actor"]),
            proposition=str(data["proposition"]),
            action=ReviewAction(str(data["action"])),
            reason=str(data.get("reason", "")),
            source=str(data.get("source", "")),
            type_hash=str(data.get("type_hash", "")),
        )


@dataclass
class PropositionState:
    """集計後の命題状態（2軸ステータス・PageRank・ドミノ数・承認進捗）。"""

    name: str
    module: str
    type_pretty: str
    author: str
    solver: str | None
    machine_status: MachineStatus
    review_status: ReviewStatus
    solvers: list[str] = field(default_factory=list)
    # 歴史的大定理等で人間の合議により寄与比率を明示上書きしたい場合の任意マップ
    solver_weights: dict[str, float] = field(default_factory=dict)
    dispute_state: DisputeState = DisputeState.NONE
    pagerank: float = 0.0
    dependencies: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)
    unresolved_hypotheses: list[str] = field(default_factory=list)
    has_disproved_dependency: bool = False
    disproved_dependencies: list[str] = field(default_factory=list)
    disproof_of: str | None = None
    disproved_by: str | None = None
    unauthorized_axioms: list[str] = field(default_factory=list)
    direct_domino_count: int = 0
    total_downstream_count: int = 0
    # Supervisor 監視用の中立なグラフ構造指標（スパム断定はここで行わない）
    dependent_count: int = 0
    leaf_dependent_ratio: float = 0.0
    unique_dependent_authors: int = 0
    has_approved_in_component: bool = False
    approval_points: float = 0.0
    approval_threshold: float = 100.0
    approvers: dict[str, float] = field(default_factory=dict)
    dispute_initiator: str | None = None
    dispute_reason: str = ""
    dispute_confirm_points: float = 0.0
    dispute_reject_points: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["machine_status"] = self.machine_status.value
        d["review_status"] = self.review_status.value
        d["dispute_state"] = self.dispute_state.value
        return d

    @classmethod
    def from_dict(cls, p: dict[str, Any]) -> PropositionState:
        return cls(
            name=str(p["name"]),
            module=str(p.get("module", "")),
            type_pretty=str(p.get("type_pretty", "")),
            author=str(p.get("author", "unknown")),
            solver=p.get("solver"),
            solvers=list(p.get("solvers", [])),
            solver_weights={
                k: float(v) for k, v in (p.get("solver_weights") or {}).items()
            },
            machine_status=MachineStatus(p["machine_status"]),
            review_status=ReviewStatus(p["review_status"]),
            dispute_state=DisputeState(p.get("dispute_state", "none")),
            pagerank=float(p.get("pagerank", 0.0)),
            dependencies=list(p.get("dependencies", [])),
            dependents=list(p.get("dependents", [])),
            unresolved_hypotheses=list(p.get("unresolved_hypotheses", [])),
            has_disproved_dependency=bool(p.get("has_disproved_dependency", False)),
            disproved_dependencies=list(p.get("disproved_dependencies", [])),
            disproof_of=p.get("disproof_of"),
            disproved_by=p.get("disproved_by"),
            unauthorized_axioms=list(p.get("unauthorized_axioms", [])),
            direct_domino_count=int(p.get("direct_domino_count", 0)),
            total_downstream_count=int(p.get("total_downstream_count", 0)),
            dependent_count=int(p.get("dependent_count", 0)),
            leaf_dependent_ratio=float(p.get("leaf_dependent_ratio", 0.0)),
            unique_dependent_authors=int(p.get("unique_dependent_authors", 0)),
            has_approved_in_component=bool(p.get("has_approved_in_component", False)),
            approval_points=float(p.get("approval_points", 0.0)),
            approval_threshold=float(p.get("approval_threshold", 100.0)),
            approvers={k: float(v) for k, v in p.get("approvers", {}).items()},
            dispute_initiator=p.get("dispute_initiator"),
            dispute_reason=str(p.get("dispute_reason", "")),
            dispute_confirm_points=float(p.get("dispute_confirm_points", 0.0)),
            dispute_reject_points=float(p.get("dispute_reject_points", 0.0)),
        )


@dataclass
class UserRank:
    """ユーザーの 2 軸ランク（Solver スコア と Reviewer スコア）。"""

    username: str
    solver_score: float = 0.0
    verified_count: int = 0
    verified_propositions: list[str] = field(default_factory=list)
    reviewer_score: float = 0.0
    base_score: float = 0.0
    external_boost: float = 0.0
    community_delta: float = 0.0
    penalties: float = 0.0
    credentials: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, u: dict[str, Any]) -> UserRank:
        return cls(
            username=str(u["username"]),
            solver_score=float(u.get("solver_score", 0.0)),
            verified_count=int(u.get("verified_count", 0)),
            verified_propositions=list(u.get("verified_propositions", [])),
            reviewer_score=float(u.get("reviewer_score", 0.0)),
            base_score=float(u.get("base_score", 0.0)),
            external_boost=float(u.get("external_boost", 0.0)),
            community_delta=float(u.get("community_delta", 0.0)),
            penalties=float(u.get("penalties", 0.0)),
            credentials=list(u.get("credentials", [])),
        )


@dataclass
class VaultState:
    """`data/state.json` および `docs/state.json` に保存される全体スナップショット。"""

    generated_at: str
    lean_version: str
    propositions: dict[str, PropositionState]
    edges: list[tuple[str, str]]
    users: dict[str, UserRank]
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "lean_version": self.lean_version,
            "summary": self.summary,
            "propositions": {k: v.to_dict() for k, v in self.propositions.items()},
            "edges": [list(e) for e in self.edges],
            "users": {k: v.to_dict() for k, v in self.users.items()},
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> VaultState:
        props: dict[str, PropositionState] = {}
        for name, p in raw.get("propositions", {}).items():
            props[name] = PropositionState.from_dict(p)

        users: dict[str, UserRank] = {}
        for uname, u in raw.get("users", {}).items():
            users[uname] = UserRank.from_dict(u)

        edges = [(str(e[0]), str(e[1])) for e in raw.get("edges", [])]
        return cls(
            generated_at=str(raw.get("generated_at", "")),
            lean_version=str(raw.get("lean_version", "unknown")),
            propositions=props,
            edges=edges,
            users=users,
            summary=dict(raw.get("summary", {})),
        )
