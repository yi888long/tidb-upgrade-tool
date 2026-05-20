from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .analyzer import analyze
from .config_resolver import load_cluster_profile
from .knowledge import load_knowledge
from .report import render_markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="upgrade-radar")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze_parser = subparsers.add_parser("analyze", help="Analyze TiDB upgrade impact")
    analyze_parser.add_argument("--current", required=True, help="Current TiDB version, for example v6.5.1")
    analyze_parser.add_argument("--target", required=True, help="Target TiDB version, for example v7.5.2")
    analyze_parser.add_argument("--knowledge", type=Path, default=None, help="Knowledge base JSON path")
    analyze_parser.add_argument("--profile", type=Path, default=None, help="Cluster profile JSON path")
    analyze_parser.add_argument(
        "--config",
        action="append",
        default=[],
        help="Component config TOML in component=path form, for example tidb=tidb.toml",
    )
    analyze_parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    analyze_parser.add_argument("--out", type=Path, default=None, help="Output path. Defaults to stdout.")

    web_parser = subparsers.add_parser("web", help="Start the local Web UI")
    web_parser.add_argument("--host", default="127.0.0.1")
    web_parser.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    if args.command == "analyze":
        return _run_analyze(args)
    if args.command == "web":
        from .web import run_server

        run_server(host=args.host, port=args.port)
        return 0
    return 1


def _run_analyze(args: argparse.Namespace) -> int:
    config_files = [_parse_config_arg(item) for item in args.config]
    knowledge = load_knowledge(args.knowledge)
    profile = load_cluster_profile(config_files=config_files, profile_path=args.profile)
    report = analyze(args.current, args.target, knowledge, profile)

    if args.format == "json":
        output = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    else:
        output = render_markdown(report)

    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    else:
        sys.stdout.write(output + "\n")
    return 0


def _parse_config_arg(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise SystemExit(f"--config must use component=path form: {value}")
    component, path = value.split("=", 1)
    if not component.strip() or not path.strip():
        raise SystemExit(f"--config must use component=path form: {value}")
    return component.strip().lower(), Path(path.strip())


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
