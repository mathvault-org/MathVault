"""Tests for dependency graph resolution, PageRank, domino counts, and disproofs."""

from mathvault.graph import analyze_graph
from mathvault.models import ExtractedProposition, MachineStatus, MathVaultConfig


def test_machine_statuses_and_domino_cascade():
    cfg = MathVaultConfig()
    props = [
        ExtractedProposition(
            name="Vault.H1",
            module="Vault.Test",
            type_pretty="P",
            dependencies=[],
            axioms=["sorryAx"],
            has_direct_sorry=True,
        ),
        ExtractedProposition(
            name="Vault.H2",
            module="Vault.Test",
            type_pretty="Q",
            dependencies=[],
            axioms=["sorryAx"],
            has_direct_sorry=True,
        ),
        ExtractedProposition(
            name="Vault.C1",
            module="Vault.Test",
            type_pretty="P -> R",
            dependencies=["Vault.H1"],
            axioms=["sorryAx"],
            has_direct_sorry=False,
        ),
        ExtractedProposition(
            name="Vault.C2",
            module="Vault.Test",
            type_pretty="R -> S",
            dependencies=["Vault.C1"],
            axioms=["sorryAx"],
            has_direct_sorry=False,
        ),
        ExtractedProposition(
            name="Vault.C_both",
            module="Vault.Test",
            type_pretty="P -> Q -> T",
            dependencies=["Vault.H1", "Vault.H2"],
            axioms=["sorryAx"],
            has_direct_sorry=False,
        ),
        ExtractedProposition(
            name="Vault.V1",
            module="Vault.Test",
            type_pretty="1 + 1 = 2",
            dependencies=[],
            axioms=["propext"],
            has_direct_sorry=False,
        ),
    ]

    res = analyze_graph(props, cfg)

    assert res.machine_statuses["Vault.H1"] == MachineStatus.HYPOTHESIS
    assert res.machine_statuses["Vault.H2"] == MachineStatus.HYPOTHESIS
    assert res.machine_statuses["Vault.C1"] == MachineStatus.CONDITIONAL
    assert res.machine_statuses["Vault.C2"] == MachineStatus.CONDITIONAL
    assert res.machine_statuses["Vault.C_both"] == MachineStatus.CONDITIONAL
    assert res.machine_statuses["Vault.V1"] == MachineStatus.VERIFIED

    # Solving H1 alone unlocks C1 and C2 (2 direct dominos); C_both still needs H2.
    assert res.direct_domino_counts["Vault.H1"] == 2
    assert res.total_downstream_counts["Vault.H1"] == 3
    assert res.direct_domino_counts["Vault.H2"] == 0
    assert res.total_downstream_counts["Vault.H2"] == 1

    # PageRank flows from dependent -> dependency, so H1 (depended on by C1<-C2 and C_both) > C2
    assert res.pageranks["Vault.H1"] > res.pageranks["Vault.C2"]


def test_disproof_resolution_and_warning():
    cfg = MathVaultConfig()
    props = [
        ExtractedProposition(
            name="Vault.FalseHyp",
            module="Vault.Test",
            type_pretty="False",
            dependencies=[],
            axioms=["sorryAx"],
            has_direct_sorry=True,
        ),
        ExtractedProposition(
            name="Vault.Disproof",
            module="Vault.Test",
            type_pretty="Not False",
            dependencies=[],
            axioms=[],
            has_direct_sorry=False,
            disproof_of="Vault.FalseHyp",
            disproof_type_valid=True,
        ),
        ExtractedProposition(
            name="Vault.Downstream",
            module="Vault.Test",
            type_pretty="A",
            dependencies=["Vault.FalseHyp"],
            axioms=["sorryAx"],
            has_direct_sorry=False,
        ),
    ]

    res = analyze_graph(props, cfg)
    assert res.machine_statuses["Vault.FalseHyp"] == MachineStatus.DISPROVED
    assert res.disproved_by["Vault.FalseHyp"] == "Vault.Disproof"
    assert res.machine_statuses["Vault.Disproof"] == MachineStatus.VERIFIED
    assert res.machine_statuses["Vault.Downstream"] == MachineStatus.CONDITIONAL
    assert res.disproved_dependencies["Vault.Downstream"] == ["Vault.FalseHyp"]


def test_unauthorized_axiom_prevents_verified():
    cfg = MathVaultConfig()
    props = [
        ExtractedProposition(
            name="Vault.Cheated",
            module="Vault.Test",
            type_pretty="False",
            dependencies=[],
            axioms=["Vault.CustomAxiom"],
            has_direct_sorry=False,
        )
    ]
    res = analyze_graph(props, cfg)
    assert res.unauthorized_axioms["Vault.Cheated"] == ["Vault.CustomAxiom"]
    assert res.machine_statuses["Vault.Cheated"] == MachineStatus.CONDITIONAL


def test_sorry_axiom_never_verified_even_without_tracked_dep():
    cfg = MathVaultConfig()
    props = [
        ExtractedProposition(
            name="Vault.HiddenSorry",
            module="Vault.Test",
            type_pretty="P",
            dependencies=[],
            axioms=["sorryAx"],
            has_direct_sorry=False,
        )
    ]
    res = analyze_graph(props, cfg)
    assert res.machine_statuses["Vault.HiddenSorry"] == MachineStatus.CONDITIONAL


def test_empty_graph():
    res = analyze_graph([], MathVaultConfig())
    assert res.pageranks == {}
    assert res.edges == []
