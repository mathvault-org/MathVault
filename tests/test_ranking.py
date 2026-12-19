"""Tests for 2-axis user rankings (Solver vs Reviewer)."""

from mathvault.models import MachineStatus, MathVaultConfig, PropositionState, ReviewStatus
from mathvault.reviews import (
    UserReviewerLedger,
    compute_user_rankings,
    sorted_reviewer_leaderboard,
    sorted_solver_leaderboard,
)


def test_two_axis_ranking_separation():
    cfg = MathVaultConfig()
    props = {
        "Vault.T1": PropositionState(
            name="Vault.T1",
            module="Vault.A",
            type_pretty="P",
            author="alice",
            solver="bob",
            machine_status=MachineStatus.VERIFIED,
            review_status=ReviewStatus.APPROVED,
            pagerank=0.3,
        ),
        "Vault.T2": PropositionState(
            name="Vault.T2",
            module="Vault.A",
            type_pretty="Q",
            author="bob",
            solver="bob",
            machine_status=MachineStatus.VERIFIED,
            review_status=ReviewStatus.UNREVIEWED,
            pagerank=0.2,
        ),
        "Vault.H1": PropositionState(
            name="Vault.H1",
            module="Vault.A",
            type_pretty="R",
            author="alice",
            solver=None,
            machine_status=MachineStatus.HYPOTHESIS,
            review_status=ReviewStatus.APPROVED,
            pagerank=0.5,
        ),
    }
    ledgers = {
        "alice": UserReviewerLedger(
            "alice", base_score=10.0, external_boost=40.0, community_delta=5.0
        ),
        "bob": UserReviewerLedger(
            "bob", base_score=10.0, external_boost=0.0, community_delta=0.0
        ),
    }

    users = compute_user_rankings(props, ledgers, cfg)
    solvers = sorted_solver_leaderboard(users)
    reviewers = sorted_reviewer_leaderboard(users)

    # Bob solved both Verified theorems (0.3 + 0.2 = 0.5), Alice has 0 Verified
    assert [u.username for u in solvers] == ["bob"]
    assert users["bob"].solver_score == 0.5
    assert users["bob"].verified_count == 2

    # Alice leads Reviewer Rank (55.0 vs 10.0)
    assert [u.username for u in reviewers] == ["alice", "bob"]
    assert users["alice"].reviewer_score == 55.0


def test_multi_solver_finisher_share_split():
    cfg = MathVaultConfig()  # default finisher_share = 0.5
    props = {
        "Vault.Shared": PropositionState(
            name="Vault.Shared",
            module="Vault.A",
            type_pretty="S",
            author="alice",
            solver="bob",
            solvers=["alice", "bob"],
            machine_status=MachineStatus.VERIFIED,
            review_status=ReviewStatus.APPROVED,
            pagerank=1.0,
        ),
    }
    users = compute_user_rankings(props, {}, cfg)
    # finisher bob gets 0.5 + (0.5 / 2) = 0.75; intermediate alice gets 0.5 / 2 = 0.25
    assert users["bob"].solver_score == 0.75
    assert users["alice"].solver_score == 0.25


def test_custom_solver_weights_override():
    cfg = MathVaultConfig()
    props = {
        "Vault.FLT": PropositionState(
            name="Vault.FLT",
            module="Vault.NumberTheory",
            type_pretty="FLT",
            author="wiles",
            solver="taylor",
            solvers=["wiles", "taylor"],
            solver_weights={"wiles": 0.85, "taylor": 0.15},
            machine_status=MachineStatus.VERIFIED,
            review_status=ReviewStatus.APPROVED,
            pagerank=1.0,
        ),
    }
    users = compute_user_rankings(props, {}, cfg)
    assert users["wiles"].solver_score == 0.85
    assert users["taylor"].solver_score == 0.15
