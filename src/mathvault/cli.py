"""MathVault のコマンドライン入口（`mathvault` コマンド）。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from mathvault.boards import aggregate_vault, write_outputs
from mathvault.github_sync import (
    check_pr_paths,
    check_vault_lean_safety,
    classify_pr_diff,
    sync_git_attributions,
    sync_github_reviews,
)
from mathvault.kernels import run_all_kernels
from mathvault.models import VaultState, load_config
from mathvault.supervisor import inspect_vault_state, render_supervisor_report

_TEST_FIXTURES = Path("tests/fixtures")
_TEST_PREVIEW = Path(".cache/test_preview")


def build_parser() -> argparse.ArgumentParser:
    """サブコマンド（verify / aggregate / render / sync-github / check-pr-paths）を定義する。"""
    parser = argparse.ArgumentParser(prog="mathvault", description="MathVault CLI")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/mathvault.yaml"),
        help="設定ファイル（mathvault.yaml）のパス",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify", help="多重カーネル検証と公理監査を実行する")
    p_verify.add_argument("--modules", nargs="*", default=None)
    p_verify.add_argument("--output", type=Path, default=Path("data/extracted_graph.json"))
    p_verify.add_argument("--no-extract", action="store_true")

    p_agg = sub.add_parser("aggregate", help="PageRank・2軸ステータス・ユーザーランクを集計する")
    p_agg.add_argument("--extracted", type=Path, default=Path("data/extracted_graph.json"))
    p_agg.add_argument("--reviews", type=Path, default=Path("data/reviews.jsonl"))
    p_agg.add_argument("--reviewers", type=Path, default=Path("data/reviewers.yaml"))
    p_agg.add_argument("--attributions", type=Path, default=Path("data/attributions.yaml"))
    p_agg.add_argument("--output", type=Path, default=Path("data/state.json"))
    p_agg.add_argument(
        "--test",
        action="store_true",
        help="本番 data/ ではなく tests/fixtures/ を使い .cache/test_preview/ へ出力する",
    )

    p_render = sub.add_parser("render", help="BOARDS.md と docs/state.json を生成する")
    p_render.add_argument("--state", type=Path, default=Path("data/state.json"))
    p_render.add_argument("--markdown", type=Path, default=Path("BOARDS.md"))
    p_render.add_argument("--docs", type=Path, default=Path("docs"))
    p_render.add_argument(
        "--test",
        action="store_true",
        help="テスト用プレビュー（.cache/test_preview/docs）を生成する",
    )

    p_sync = sub.add_parser("sync-github", help="GitHub のレビュー・コメントを台帳へ同期する")
    p_sync.add_argument("--repo", required=True, help="owner/repo 形式のリポジトリ名")
    p_sync.add_argument("--reviews", type=Path, default=Path("data/reviews.jsonl"))
    p_sync.add_argument("--extracted", type=Path, default=Path("data/extracted_graph.json"))

    p_attr = sub.add_parser("sync-attributions", help="Git 履歴から作者・解決者を自動補完する")
    p_attr.add_argument("--extracted", type=Path, default=Path("data/extracted_graph.json"))
    p_attr.add_argument("--attributions", type=Path, default=Path("data/attributions.yaml"))
    p_attr.add_argument("--repo", default=None, help="GitHub ユーザー名解決用の owner/repo")

    p_check = sub.add_parser(
        "check-pr-paths", help="PR の変更ファイルが許可パスと安全構文に沿うか検査する"
    )
    p_check.add_argument("--files", nargs="*", default=[])
    p_check.add_argument("--files-from", type=Path, default=None)
    p_check.add_argument("--labels", nargs="*", default=[])
    p_check.add_argument("--labels-from", type=Path, default=None)

    p_cls = sub.add_parser("classify-pr", help="PR が Proof-Only か Spec Change かを判定する")
    p_cls.add_argument("--base", type=Path, default=Path("data/extracted_graph.json"))
    p_cls.add_argument("--head", type=Path, required=True)
    p_cls.add_argument("--state", type=Path, default=Path("data/state.json"))
    p_cls.add_argument(
        "--strict-immutability",
        action="store_true",
        help="既存命題の型変更・削除・sorry 回帰を含む PR を拒否する",
    )
    p_cls.add_argument("--labels", nargs="*", default=[])
    p_cls.add_argument("--labels-from", type=Path, default=None)

    p_sup = sub.add_parser(
        "supervise", help="高 PageRank の不自然な引用偏り（Watchlist）を検査する"
    )
    p_sup.add_argument("--state", type=Path, default=Path("data/state.json"))
    p_sup.add_argument("--output", type=Path, default=None)
    p_sup.add_argument("--min-dependents", type=int, default=2)
    p_sup.add_argument("--test", action="store_true", help="テスト用 state.json を対象にする")

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI サブコマンドの振り分けを実行し、終了コードを返す。"""
    args = build_parser().parse_args(argv)
    config = load_config(args.config)

    if args.command == "verify":
        report = run_all_kernels(
            config=config,
            modules=args.modules,
            extracted_output=args.output,
            run_extract=not args.no_extract,
        )
        for res in report.results:
            if res.passed:
                status = "PASS"
            elif res.optional:
                status = "WARN (optional)"
            else:
                status = "FAIL"
            print(f"[{status}] {res.name} ({res.duration_seconds:.2f}s): {res.message}")
            if not res.passed:
                detail = (res.stderr or res.stdout).strip()
                if detail:
                    print(detail)
        for err in report.audit_errors:
            print(f"[AUDIT ERROR] {err}", file=sys.stderr)
        return 0 if report.passed else 1

    if args.command == "aggregate":
        if args.test:
            extracted = _TEST_FIXTURES / "extracted_graph.json"
            reviews = _TEST_FIXTURES / "reviews.jsonl"
            reviewers = _TEST_FIXTURES / "reviewers.yaml"
            attributions = _TEST_FIXTURES / "attributions.yaml"
            output = _TEST_PREVIEW / "state.json"
        else:
            extracted = args.extracted
            reviews = args.reviews
            reviewers = args.reviewers
            attributions = args.attributions
            output = args.output

        state = aggregate_vault(
            extracted_path=extracted,
            reviews_path=reviews,
            reviewers_path=reviewers,
            attributions_path=attributions,
            config=config,
        )
        write_outputs(state, state_path=output)
        print(
            f"Aggregated {state.summary['total_propositions']} propositions "
            f"and {state.summary['total_users']} users -> {output}"
        )
        return 0

    if args.command == "render":
        if args.test:
            state_path = _TEST_PREVIEW / "state.json"
            markdown_path = _TEST_PREVIEW / "BOARDS.md"
            docs_dir = _TEST_PREVIEW / "docs"
        else:
            state_path = args.state
            markdown_path = args.markdown
            docs_dir = args.docs

        raw_state = json.loads(state_path.read_text(encoding="utf-8"))
        state = VaultState.from_dict(raw_state)
        write_outputs(
            state,
            markdown_path=markdown_path,
            docs_dir=docs_dir,
            allowed_axioms=config.lean.allowed_axioms,
        )

        if args.test:
            # テスト用ダッシュボードをそのままブラウザ確認できるよう静的アセットをコピーする
            for asset in ("index.html", "style.css", "app.js", "llms.txt"):
                src = Path("docs") / asset
                if src.exists():
                    shutil.copy2(src, docs_dir / asset)

        print(
            f"Rendered {markdown_path}, {docs_dir / 'state.json'}, and {docs_dir / 'tasks.json'}"
        )
        return 0

    if args.command == "sync-github":
        token = os.environ.get("GITHUB_TOKEN")
        added = sync_github_reviews(
            repo=args.repo,
            token=token,
            reviews_path=args.reviews,
            extracted_path=args.extracted,
        )
        print(f"Synced {added} new review event(s) into {args.reviews}")
        return 0

    if args.command == "sync-attributions":
        token = os.environ.get("GITHUB_TOKEN")
        updated = sync_git_attributions(
            extracted_path=args.extracted,
            attributions_path=args.attributions,
            repo=args.repo,
            token=token,
        )
        print(f"Updated attributions for {updated} proposition(s) -> {args.attributions}")
        return 0

    if args.command == "check-pr-paths":
        files = list(args.files)
        if args.files_from is not None and args.files_from.exists():
            files.extend(
                line.strip()
                for line in args.files_from.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        labels = list(args.labels)
        if args.labels_from is not None and args.labels_from.exists():
            labels.extend(
                line.strip()
                for line in args.labels_from.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )

        ok, disallowed = check_pr_paths(
            changed_files=files,
            security=config.security,
            pr_labels=labels,
        )
        if not ok:
            print(
                "Disallowed paths modified in contributor PR: " + ", ".join(disallowed),
                file=sys.stderr,
            )
            return 1
        # maintainer-infra ラベルが無い PR は Vault/ 内の危険構文も静的ブロックする
        if not (set(labels) & set(config.security.bypass_labels)):
            safe, violations = check_vault_lean_safety(files)
            if not safe:
                for msg in violations:
                    print(f"[UNSAFE LEAN] {msg}", file=sys.stderr)
                return 1
        print("All modified paths and Lean files comply with contributor PR policy.")
        return 0

    if args.command == "classify-pr":
        result = classify_pr_diff(args.base, args.head, state_path=args.state)
        print(f"PR Classification: {result['summary']} [{result['pr_kind']}]")
        for key in (
            "newly_proved",
            "added",
            "type_changed",
            "removed",
            "newly_sorry",
            "frozen_modified",
        ):
            items = result[key]
            if items:
                print(f"- {key}: {', '.join(items)}")

        labels = list(args.labels)
        if args.labels_from is not None and args.labels_from.exists():
            labels.extend(
                line.strip()
                for line in args.labels_from.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        has_bypass = bool(set(labels) & set(config.security.bypass_labels))
        if args.strict_immutability and not has_bypass:
            if result["frozen_modified"]:
                print(
                    "[VAULT LOCK ERROR] frozen_modified: "
                    + ", ".join(result["frozen_modified"])
                    + " (Verified + Approved propositions are permanently locked against "
                    + "dependency, axiom, type, or deletion changes)",
                    file=sys.stderr,
                )
                return 1
            blocked = result["type_changed"] or result["removed"] or result["newly_sorry"]
            if blocked:
                for key in ("type_changed", "removed", "newly_sorry"):
                    if result[key]:
                        print(
                            f"[IMMUTABILITY ERROR] {key}: {', '.join(result[key])} "
                            "(existing propositions cannot be rewritten, deleted, or regressed "
                            "to sorry; add a new proposition or <Target>_disproof instead)",
                            file=sys.stderr,
                        )
                return 1
        return 0

    if args.command == "supervise":
        state_path = (_TEST_PREVIEW / "state.json") if args.test else args.state
        state = VaultState.from_dict(json.loads(state_path.read_text(encoding="utf-8")))
        findings = inspect_vault_state(state, min_dependents=args.min_dependents)
        report_md = render_supervisor_report(findings, state)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(report_md, encoding="utf-8")
        print(report_md, end="")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
