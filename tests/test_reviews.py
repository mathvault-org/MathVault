"""Tests for weighted external review, per-reviewer cap, disputes, and penalties."""

from mathvault.models import (
    DisputeState,
    MachineStatus,
    MathVaultConfig,
    ReviewAction,
    ReviewEvent,
    ReviewStatus,
    compute_type_hash,
)
from mathvault.reviews import ExternalReviewerProfile, evaluate_reviews, parse_review_commands


def test_parse_review_commands():
    text = """
    Looks solid!
    /approve Vault.Examples.add_comm_self
    /dispute Vault.Examples.all_primes_odd p = 2 is prime and even
    """
    events = parse_review_commands(
        text=text,
        actor="carol",
        timestamp="2026-12-01T00:00:00Z",
        source="pr:1",
    )
    assert len(events) == 2
    assert events[0].action == ReviewAction.APPROVE
    assert events[0].proposition == "Vault.Examples.add_comm_self"
    assert events[1].action == ReviewAction.DISPUTE
    assert events[1].proposition == "Vault.Examples.all_primes_odd"
    assert events[1].reason == "p = 2 is prime and even"


def test_cap_forces_three_reviewers_and_blocks_self_approval():
    cfg = MathVaultConfig()
    profiles = {
        "r1": ExternalReviewerProfile("r1", external_boost=90.0),
        "r2": ExternalReviewerProfile("r2", external_boost=90.0),
        "r3": ExternalReviewerProfile("r3", external_boost=90.0),
    }
    events = [
        # Author tries to self-approve -> ignored
        ReviewEvent("e0", "2026-12-01T01:00:00Z", "author1", "Vault.P", ReviewAction.APPROVE),
        # r1 approves -> capped at 40pt (< 100pt)
        ReviewEvent("e1", "2026-12-01T02:00:00Z", "r1", "Vault.P", ReviewAction.APPROVE),
        # r1 tries to approve again -> deduplicated, still 40pt
        ReviewEvent("e2", "2026-12-01T03:00:00Z", "r1", "Vault.P", ReviewAction.APPROVE),
        # r2 approves -> 80pt (< 100pt)
        ReviewEvent("e3", "2026-12-01T04:00:00Z", "r2", "Vault.P", ReviewAction.APPROVE),
    ]
    res_two = evaluate_reviews(
        ["Vault.P"],
        {"Vault.P": MachineStatus.HYPOTHESIS},
        {"Vault.P": "author1"},
        events,
        profiles,
        cfg,
    )
    assert res_two.proposition_reviews["Vault.P"].approval_points == 80.0
    assert res_two.proposition_reviews["Vault.P"].review_status == ReviewStatus.UNREVIEWED

    # Third reviewer pushes total to 120pt >= 100pt
    events.append(
        ReviewEvent("e4", "2026-12-01T05:00:00Z", "r3", "Vault.P", ReviewAction.APPROVE)
    )
    res_three = evaluate_reviews(
        ["Vault.P"],
        {"Vault.P": MachineStatus.HYPOTHESIS},
        {"Vault.P": "author1"},
        events,
        profiles,
        cfg,
    )
    assert res_three.proposition_reviews["Vault.P"].approval_points == 120.0
    assert res_three.proposition_reviews["Vault.P"].review_status == ReviewStatus.APPROVED


def test_immediate_dispute_and_confirmation_penalizes_approvers():
    cfg = MathVaultConfig()
    profiles = {
        "a1": ExternalReviewerProfile("a1", external_boost=40.0),
        "a2": ExternalReviewerProfile("a2", external_boost=40.0),
        "a3": ExternalReviewerProfile("a3", external_boost=40.0),
        "d1": ExternalReviewerProfile("d1", external_boost=40.0),
        "c1": ExternalReviewerProfile("c1", external_boost=40.0),
        "c2": ExternalReviewerProfile("c2", external_boost=40.0),
        "c3": ExternalReviewerProfile("c3", external_boost=40.0),
    }
    events = [
        ReviewEvent("e1", "2026-12-01T01:00:00Z", "a1", "Vault.Bad", ReviewAction.APPROVE),
        ReviewEvent("e2", "2026-12-01T02:00:00Z", "a2", "Vault.Bad", ReviewAction.APPROVE),
        ReviewEvent("e3", "2026-12-01T03:00:00Z", "a3", "Vault.Bad", ReviewAction.APPROVE),
        ReviewEvent(
            "e4",
            "2026-12-01T04:00:00Z",
            "d1",
            "Vault.Bad",
            ReviewAction.DISPUTE,
            reason="Hidden contradiction",
        ),
        ReviewEvent("e5", "2026-12-01T05:00:00Z", "c1", "Vault.Bad", ReviewAction.CONFIRM_DISPUTE),
        ReviewEvent("e6", "2026-12-01T06:00:00Z", "c2", "Vault.Bad", ReviewAction.CONFIRM_DISPUTE),
        ReviewEvent("e7", "2026-12-01T07:00:00Z", "c3", "Vault.Bad", ReviewAction.CONFIRM_DISPUTE),
    ]
    res = evaluate_reviews(
        ["Vault.Bad"],
        {"Vault.Bad": MachineStatus.VERIFIED},
        {"Vault.Bad": "author"},
        events,
        profiles,
        cfg,
    )
    summary = res.proposition_reviews["Vault.Bad"]
    assert summary.review_status == ReviewStatus.DISPUTED
    assert summary.dispute_state == DisputeState.CONFIRMED
    # a1 had base(10)+boost(40)=50, penalized by 25 -> 25
    assert res.user_ledgers["a1"].current_score(0.0) == 25.0
    # d1 gets +15 initiator bonus -> 65
    assert res.user_ledgers["d1"].current_score(0.0) == 65.0
    # c1 gets +5 confirmer bonus -> 55
    assert res.user_ledgers["c1"].current_score(0.0) == 55.0


def test_dispute_rejection_restores_approved_and_penalizes_initiator():
    cfg = MathVaultConfig()
    profiles = {
        "a1": ExternalReviewerProfile("a1", external_boost=40.0),
        "a2": ExternalReviewerProfile("a2", external_boost=40.0),
        "a3": ExternalReviewerProfile("a3", external_boost=40.0),
        "d1": ExternalReviewerProfile("d1", external_boost=40.0),
        "r1": ExternalReviewerProfile("r1", external_boost=40.0),
        "r2": ExternalReviewerProfile("r2", external_boost=40.0),
        "r3": ExternalReviewerProfile("r3", external_boost=40.0),
    }
    events = [
        ReviewEvent("e1", "2026-12-01T01:00:00Z", "a1", "Vault.Good", ReviewAction.APPROVE),
        ReviewEvent("e2", "2026-12-01T02:00:00Z", "a2", "Vault.Good", ReviewAction.APPROVE),
        ReviewEvent("e3", "2026-12-01T03:00:00Z", "a3", "Vault.Good", ReviewAction.APPROVE),
        ReviewEvent(
            "e4",
            "2026-12-01T04:00:00Z",
            "d1",
            "Vault.Good",
            ReviewAction.DISPUTE,
            reason="False alarm",
        ),
        ReviewEvent("e5", "2026-12-01T05:00:00Z", "r1", "Vault.Good", ReviewAction.REJECT_DISPUTE),
        ReviewEvent("e6", "2026-12-01T06:00:00Z", "r2", "Vault.Good", ReviewAction.REJECT_DISPUTE),
        ReviewEvent("e7", "2026-12-01T07:00:00Z", "r3", "Vault.Good", ReviewAction.REJECT_DISPUTE),
    ]
    res = evaluate_reviews(
        ["Vault.Good"],
        {"Vault.Good": MachineStatus.VERIFIED},
        {"Vault.Good": "author"},
        events,
        profiles,
        cfg,
    )
    summary = res.proposition_reviews["Vault.Good"]
    assert summary.dispute_state == DisputeState.REJECTED
    assert summary.review_status == ReviewStatus.APPROVED
    # d1 had 50, penalized by 15 -> 35
    assert res.user_ledgers["d1"].current_score(0.0) == 35.0


def test_sybil_unverified_accounts_cannot_force_approval():
    cfg = MathVaultConfig()
    # 15 newly-created zero-credential accounts all vote /approve on a trash theorem
    events = [
        ReviewEvent(
            f"sybil-{i}",
            f"2026-12-01T{i:02d}:00:00Z",
            f"sybil_acc_{i}",
            "Vault.Trash",
            ReviewAction.APPROVE,
        )
        for i in range(15)
    ]
    res = evaluate_reviews(
        ["Vault.Trash"],
        {"Vault.Trash": MachineStatus.VERIFIED},
        {"Vault.Trash": "mastermind"},
        events,
        {},
        cfg,
    )
    summary = res.proposition_reviews["Vault.Trash"]
    assert summary.approval_points == 20.0
    assert summary.review_status == ReviewStatus.UNREVIEWED


def test_parse_review_commands_ignores_fenced_code_blocks():
    text = """
Here is an example:
```markdown
/approve Vault.FakeExample
/dispute Vault.FakeExample just showing syntax
```
/approve Vault.RealProp
"""
    events = parse_review_commands(
        text=text,
        actor="alice",
        timestamp="2026-12-01T00:00:00Z",
        source="pr:2",
    )
    assert len(events) == 1
    assert events[0].proposition == "Vault.RealProp"
    assert events[0].action == ReviewAction.APPROVE


def test_type_hash_mismatch_invalidates_stale_approval():
    cfg = MathVaultConfig()
    profiles = {
        "r1": ExternalReviewerProfile("r1", external_boost=90.0),
        "r2": ExternalReviewerProfile("r2", external_boost=90.0),
        "r3": ExternalReviewerProfile("r3", external_boost=90.0),
    }
    old_hash = compute_type_hash("∀ n : Nat, n = n")
    new_hash = compute_type_hash("True")
    events = [
        ReviewEvent(
            f"e{i}",
            f"2026-12-01T0{i}:00:00Z",
            actor,
            "Vault.P",
            ReviewAction.APPROVE,
            type_hash=old_hash,
        )
        for i, actor in enumerate(("r1", "r2", "r3"), start=1)
    ]

    # When type_hash matches, all 3 approvals count -> Approved
    res_ok = evaluate_reviews(
        ["Vault.P"],
        {"Vault.P": MachineStatus.VERIFIED},
        {"Vault.P": "author1"},
        events,
        profiles,
        cfg,
        current_type_hashes={"Vault.P": old_hash},
    )
    assert res_ok.proposition_reviews["Vault.P"].review_status == ReviewStatus.APPROVED
    assert res_ok.proposition_reviews["Vault.P"].approval_points == 120.0

    # When the statement is changed later, stale approvals drop to 0pt -> Unreviewed
    res_tampered = evaluate_reviews(
        ["Vault.P"],
        {"Vault.P": MachineStatus.VERIFIED},
        {"Vault.P": "author1"},
        events,
        profiles,
        cfg,
        current_type_hashes={"Vault.P": new_hash},
    )
    assert res_tampered.proposition_reviews["Vault.P"].approval_points == 0.0
    assert res_tampered.proposition_reviews["Vault.P"].review_status == ReviewStatus.UNREVIEWED
