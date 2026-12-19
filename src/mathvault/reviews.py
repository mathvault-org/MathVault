"""重み付き外部承認システム（コマンド解析・時系列リプレイ）および 2 軸ユーザーランク計算。"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from mathvault.models import (
    DisputeState,
    MachineStatus,
    MathVaultConfig,
    PropositionState,
    ReviewAction,
    ReviewEvent,
    ReviewStatus,
    UserRank,
)

# コメント中の `/approve ...` などのコマンド行を検出する正規表現
_COMMAND_RE = re.compile(
    r"^\s*/(approve|dispute|confirm-dispute|reject-dispute)(?:\s+(.*))?$",
    re.IGNORECASE,
)

_COMMAND_TO_ACTION = {
    "approve": ReviewAction.APPROVE,
    "dispute": ReviewAction.DISPUTE,
    "confirm-dispute": ReviewAction.CONFIRM_DISPUTE,
    "reject-dispute": ReviewAction.REJECT_DISPUTE,
}


@dataclass
class ExternalReviewerProfile:
    """`data/reviewers.yaml` に登録された外部実績（学術実績・Mathlib 実績等）。"""

    username: str
    external_boost: float = 0.0
    credentials: list[str] = field(default_factory=list)


@dataclass
class PropositionReviewSummary:
    """1 命題あたりの外部承認・異議申し立ての集計状態。"""

    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    dispute_state: DisputeState = DisputeState.NONE
    approval_points: float = 0.0
    approvers: dict[str, float] = field(default_factory=dict)
    dispute_initiator: str | None = None
    dispute_reason: str = ""
    dispute_confirm_points: float = 0.0
    dispute_reject_points: float = 0.0
    confirmers: dict[str, float] = field(default_factory=dict)
    rejecters: dict[str, float] = field(default_factory=dict)


@dataclass
class UserReviewerLedger:
    """1 ユーザーあたりの Reviewer スコア内訳（リプレイ中に動的に更新される）。"""

    username: str
    base_score: float
    external_boost: float
    community_delta: float = 0.0
    penalties: float = 0.0
    credentials: list[str] = field(default_factory=list)

    def current_score(self, min_score: float) -> float:
        raw = self.base_score + self.external_boost + self.community_delta - self.penalties
        if raw < min_score:
            return min_score
        return raw


@dataclass
class ReviewEvaluationResult:
    """`evaluate_reviews` の戻り値。"""

    proposition_reviews: dict[str, PropositionReviewSummary]
    user_ledgers: dict[str, UserReviewerLedger]


def parse_review_commands(
    text: str,
    actor: str,
    timestamp: str,
    source: str,
    default_proposition: str | None = None,
    event_id_prefix: str = "cmd",
) -> list[ReviewEvent]:
    """PR レビューや Issue コメント本文から `/approve` 等を抽出して正規化する。"""
    events: list[ReviewEvent] = []
    in_code_block = False
    for idx, line in enumerate(text.splitlines()):
        # Markdown のコードブロック（```）内のコマンド例は誤爆防止のため無視する
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        match = _COMMAND_RE.match(line)
        if not match:
            continue

        cmd = match.group(1).lower()
        rest = (match.group(2) or "").strip()
        action = _COMMAND_TO_ACTION[cmd]

        proposition = ""
        reason = ""
        if rest:
            parts = rest.split(None, 1)
            # 先頭トークンが `Vault.xxx` ならそれを対象命題とし、残りを理由文とする
            if parts[0].startswith("Vault.") or default_proposition is None:
                proposition = parts[0]
                if len(parts) > 1:
                    reason = parts[1].strip()
            else:
                proposition = default_proposition
                reason = rest
        elif default_proposition:
            proposition = default_proposition

        if not proposition:
            continue

        raw_key = f"{event_id_prefix}:{idx}:{actor}:{timestamp}:{action.value}:{proposition}"
        digest = hashlib.sha256(raw_key.encode()).hexdigest()[:12]
        events.append(
            ReviewEvent(
                event_id=f"{event_id_prefix}-{digest}",
                timestamp=timestamp,
                actor=actor,
                proposition=proposition,
                action=action,
                reason=reason,
                source=source,
            )
        )
    return events


def _effective_points(
    votes: dict[str, float],
    ledgers: dict[str, UserReviewerLedger],
    unverified_pool_cap: float,
) -> float:
    """実績あるレビュアーの合計と、未実績アカウント群（上限キャップ付き）の合計を返す。"""
    established = 0.0
    unverified = 0.0
    for voter, weight in votes.items():
        ledger = ledgers.get(voter)
        is_established = ledger is not None and (
            ledger.external_boost > 0.0 or ledger.community_delta > 0.0
        )
        if is_established:
            established += weight
        else:
            unverified += weight
    return established + min(unverified, unverified_pool_cap)


def evaluate_reviews(
    proposition_names: list[str],
    machine_statuses: dict[str, MachineStatus],
    authors: dict[str, str],
    events: list[ReviewEvent],
    external_profiles: dict[str, ExternalReviewerProfile],
    config: MathVaultConfig,
    current_type_hashes: dict[str, str] | None = None,
) -> ReviewEvaluationResult:
    """レビュー台帳を時系列にリプレイし、第2軸ステータスと Reviewer スコアを算出する。"""
    min_score = config.scoring.min_reviewer_score
    base_score = config.review.base_reviewer_score
    cap = config.review.per_reviewer_cap

    ledgers: dict[str, UserReviewerLedger] = {}

    def get_ledger(username: str) -> UserReviewerLedger:
        if username not in ledgers:
            prof = external_profiles.get(username)
            ledgers[username] = UserReviewerLedger(
                username=username,
                base_score=base_score,
                external_boost=prof.external_boost if prof else 0.0,
                credentials=list(prof.credentials) if prof else [],
            )
        return ledgers[username]

    # 外部実績が登録されているレビュアーと命題の作者を初期登録しておく
    for username in external_profiles:
        get_ledger(username)
    for author in authors.values():
        if author and author != "unknown":
            get_ledger(author)

    summaries: dict[str, PropositionReviewSummary] = {}
    for name in proposition_names:
        summaries[name] = PropositionReviewSummary()

    # 過去から順に1件ずつ処理するため、時刻とイベントIDで安定ソートする
    ordered_events = sorted(events, key=lambda e: (e.timestamp, e.event_id))

    for ev in ordered_events:
        if ev.proposition not in summaries:
            continue

        summary = summaries[ev.proposition]
        actor = ev.actor
        actor_score = get_ledger(actor).current_score(min_score)
        # 1人上限キャップ（例：40pt）により、高ランク者でも単独承認できない
        vote_weight = min(actor_score, cap)
        prop_author = authors.get(ev.proposition, "")

        if ev.action == ReviewAction.APPROVE:
            # 自分の命題への自己承認は禁止
            if actor == prop_author or vote_weight <= 0:
                continue
            # 承認時と現在の命題型ハッシュが異なる場合（型のすり替え）は古い承認を無効化
            if ev.type_hash and current_type_hashes is not None:
                if current_type_hashes.get(ev.proposition) != ev.type_hash:
                    continue
            # 同じ人の重複投票は上書き（最新の重み1回分のみ有効）
            summary.approvers[actor] = vote_weight
            summary.approval_points = _effective_points(
                summary.approvers, ledgers, config.review.unverified_pool_cap
            )

            can_approve = summary.dispute_state in (DisputeState.NONE, DisputeState.REJECTED)
            if can_approve and summary.approval_points >= config.review.approval_threshold:
                summary.review_status = ReviewStatus.APPROVED

        elif ev.action == ReviewAction.DISPUTE:
            # 非対称な即時ブレーキ：一定ランク以上の1名が理由付きで異議を出せば即 Disputed
            if actor_score < config.review.min_reviewer_score_to_dispute:
                continue
            if not ev.reason.strip():
                continue
            if summary.dispute_state in (DisputeState.OPEN, DisputeState.CONFIRMED):
                continue

            summary.review_status = ReviewStatus.DISPUTED
            summary.dispute_state = DisputeState.OPEN
            summary.dispute_initiator = actor
            summary.dispute_reason = ev.reason.strip()
            summary.confirmers = {}
            summary.rejecters = {}
            summary.dispute_confirm_points = 0.0
            summary.dispute_reject_points = 0.0

        elif ev.action == ReviewAction.CONFIRM_DISPUTE:
            # 異議申し立てを複数人合議で「確定」し、誤承認者へペナルティを課す
            if summary.dispute_state != DisputeState.OPEN:
                continue
            if actor == summary.dispute_initiator or vote_weight <= 0:
                continue

            summary.confirmers[actor] = vote_weight
            summary.dispute_confirm_points = _effective_points(
                summary.confirmers, ledgers, config.review.unverified_pool_cap
            )
            if summary.dispute_confirm_points >= config.review.dispute_confirm_threshold:
                summary.dispute_state = DisputeState.CONFIRMED
                summary.review_status = ReviewStatus.DISPUTED

                for approver in summary.approvers:
                    get_ledger(approver).penalties += config.scoring.faulty_approval_penalty
                if summary.dispute_initiator:
                    get_ledger(summary.dispute_initiator).community_delta += (
                        config.scoring.confirmed_dispute_initiator_bonus
                    )
                for confirmer in summary.confirmers:
                    get_ledger(confirmer).community_delta += (
                        config.scoring.confirmed_dispute_confirmer_bonus
                    )

        elif ev.action == ReviewAction.REJECT_DISPUTE:
            # 異議申し立てが不当だった場合は合議で「却下」し、異議側へペナルティを課す
            if summary.dispute_state != DisputeState.OPEN:
                continue
            if actor == prop_author or actor == summary.dispute_initiator or vote_weight <= 0:
                continue

            summary.rejecters[actor] = vote_weight
            summary.dispute_reject_points = _effective_points(
                summary.rejecters, ledgers, config.review.unverified_pool_cap
            )
            if summary.dispute_reject_points >= config.review.dispute_reject_threshold:
                summary.dispute_state = DisputeState.REJECTED
                if summary.approval_points >= config.review.approval_threshold:
                    summary.review_status = ReviewStatus.APPROVED
                else:
                    summary.review_status = ReviewStatus.UNREVIEWED

                if summary.dispute_initiator:
                    get_ledger(summary.dispute_initiator).penalties += (
                        config.scoring.rejected_dispute_initiator_penalty
                    )
                for confirmer in summary.confirmers:
                    get_ledger(confirmer).penalties += (
                        config.scoring.rejected_dispute_confirmer_penalty
                    )

    # リプレイ完了後、問題なく Approved 状態を維持している命題について実績ボーナスを加算
    for name, summary in summaries.items():
        if summary.review_status != ReviewStatus.APPROVED:
            continue
        if machine_statuses.get(name) == MachineStatus.HYPOTHESIS:
            author = authors.get(name, "")
            if author and author != "unknown":
                get_ledger(author).community_delta += config.scoring.approved_hypothesis_bonus
        for approver in summary.approvers:
            get_ledger(approver).community_delta += config.scoring.accurate_approval_bonus

    return ReviewEvaluationResult(
        proposition_reviews=summaries,
        user_ledgers=ledgers,
    )


# =============================================================================
# 2軸ユーザーランキング（Solver ランク と Reviewer ランク）
# =============================================================================


def compute_user_rankings(
    propositions: dict[str, PropositionState],
    ledgers: dict[str, UserReviewerLedger],
    config: MathVaultConfig,
) -> dict[str, UserRank]:
    """全参加者の Solver ランク（証明貢献）と Reviewer ランク（審美眼）を集計する。"""
    min_score = config.scoring.min_reviewer_score
    users: dict[str, UserRank] = {}

    def ensure_user(username: str) -> UserRank:
        if username not in users:
            ledger = ledgers.get(username)
            if ledger is not None:
                users[username] = UserRank(
                    username=username,
                    reviewer_score=round(ledger.current_score(min_score), 4),
                    base_score=ledger.base_score,
                    external_boost=ledger.external_boost,
                    community_delta=round(ledger.community_delta, 4),
                    penalties=round(ledger.penalties, 4),
                    credentials=list(ledger.credentials),
                )
            else:
                users[username] = UserRank(
                    username=username,
                    reviewer_score=config.review.base_reviewer_score,
                    base_score=config.review.base_reviewer_score,
                )
        return users[username]

    for username in ledgers:
        ensure_user(username)

    for prop in propositions.values():
        if prop.author and prop.author != "unknown":
            ensure_user(prop.author)
        if prop.solver and prop.solver != "unknown":
            ensure_user(prop.solver)
        for s in prop.solvers:
            if s and s != "unknown":
                ensure_user(s)
        for s in prop.solver_weights:
            if s and s != "unknown":
                ensure_user(s)

        # Solver スコア：Verified になった定理の PageRank を配分する
        if prop.machine_status == MachineStatus.VERIFIED:
            # 1) solver_weights が明示されている場合はその比率（正規化）で配分する
            positive_weights = {
                k: v for k, v in prop.solver_weights.items() if k and k != "unknown" and v > 0
            }
            if positive_weights:
                total_w = sum(positive_weights.values())
                for name, w in positive_weights.items():
                    user = ensure_user(name)
                    user.solver_score += prop.pagerank * (w / total_w)
                    user.verified_count += 1
                    user.verified_propositions.append(prop.name)
                continue

            # 2) 通常時は自動計算：完遂者（finisher_share）＋途中前進者で均等割り
            finisher = prop.solver or prop.author
            if not finisher or finisher == "unknown":
                finisher = None

            contributors: list[str] = []
            for name in [*prop.solvers, finisher or ""]:
                if name and name != "unknown" and name not in contributors:
                    contributors.append(name)

            if not contributors:
                continue

            finisher_share = config.scoring.finisher_share
            shared_pool = prop.pagerank * (1.0 - finisher_share)
            per_contributor = shared_pool / len(contributors)

            for name in contributors:
                user = ensure_user(name)
                share = per_contributor
                if name == finisher:
                    share += prop.pagerank * finisher_share
                user.solver_score += share
                user.verified_count += 1
                user.verified_propositions.append(prop.name)

    for user in users.values():
        user.solver_score = round(user.solver_score, 6)
        user.verified_propositions.sort()

    return users


def sorted_solver_leaderboard(users: dict[str, UserRank]) -> list[UserRank]:
    """Solver スコア降順のリーダーボードを返す。"""
    solvers = [u for u in users.values() if u.verified_count > 0 or u.solver_score > 0]
    return sorted(solvers, key=lambda u: (-u.solver_score, -u.verified_count, u.username))


def sorted_reviewer_leaderboard(users: dict[str, UserRank]) -> list[UserRank]:
    """Reviewer スコア降順のリーダーボードを返す。"""
    return sorted(
        users.values(),
        key=lambda u: (-u.reviewer_score, -u.external_boost, u.username),
    )
