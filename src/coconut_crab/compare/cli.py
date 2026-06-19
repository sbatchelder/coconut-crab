#!/usr/bin/env python3
"""Entry point for COCO comparison reports and renders."""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, build_render_combo_config
from .inspect import run_compare_inspect
from .render import run_render_combo


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv and argv[0] == "render":
        return render_main(argv[1:])
    if argv and argv[0] == "inspect":
        return inspect_main(argv[1:])
    if argv and argv[0] in {"-h", "--help"}:
        print_top_level_help()
        return 0
    return inspect_main(argv)


def print_top_level_help() -> None:
    print(
        "usage: coco-compare [inspect] COCO_A COCO_B [options]\n"
        "       coco-compare render [options]\n\n"
        "Compare two COCO files. The default subcommand is inspect.\n\n"
        "subcommands:\n"
        "  inspect   print a non-rendering difference report\n"
        "  render    render paired COCO annotations over shared images"
    )


def inspect_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="coco-compare inspect",
        description="Compare two COCO datasets without rendering",
    )
    parser.add_argument("paths", nargs="*", metavar="COCO")
    parser.add_argument("--coco-a", help="COCO JSON for side A")
    parser.add_argument("--coco-b", help="COCO JSON for side B")
    parser.add_argument("--include", nargs="+", help="Compare only matching images")
    parser.add_argument("--exclude", nargs="+", help="Skip matching images")
    parser.add_argument(
        "--iou-threshold",
        type=float,
        default=1.0,
        help="BBox IoU threshold for same-category annotation matching; default 1.0",
    )
    parser.add_argument(
        "--format",
        choices=["summary", "json"],
        default="summary",
        help="Report format; default summary",
    )
    parser.add_argument("-o", "--output", help="Write report to this path")
    args = parser.parse_args(argv)
    try:
        coco_a, coco_b = resolve_inspect_inputs(args)
        return run_compare_inspect(
            coco_a=coco_a,
            coco_b=coco_b,
            iou_threshold=args.iou_threshold,
            include=args.include,
            exclude=args.exclude,
            output_format=args.format,
            output=args.output,
        )
    except ConfigError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


def resolve_inspect_inputs(args: argparse.Namespace) -> tuple[str, str]:
    paths = list(args.paths)
    if paths and (args.coco_a or args.coco_b):
        raise ConfigError("provide positional COCO paths or --coco-a/--coco-b, not both")
    if paths:
        if len(paths) != 2:
            raise ConfigError("inspect expects exactly two COCO paths")
        return paths[0], paths[1]
    if not args.coco_a or not args.coco_b:
        raise ConfigError("provide COCO_A COCO_B or --coco-a/--coco-b")
    return args.coco_a, args.coco_b


def render_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="coco-compare render",
        description="Render paired COCO annotations",
    )
    parser.add_argument("-c", "--config", help="TOML compare-render config file")
    parser.add_argument("--render-a", help="Render TOML for side A")
    parser.add_argument("--render-b", help="Render TOML for side B")
    parser.add_argument("--coco-a", help="COCO JSON for side A; overrides render-a")
    parser.add_argument("--coco-b", help="COCO JSON for side B; overrides render-b")
    parser.add_argument(
        "--image-root",
        help="Shared image root for direct --coco-a/--coco-b rendering",
    )
    parser.add_argument("-o", "--output", help="Per-image compare-render output pattern")
    parser.add_argument("--include", nargs="+", help="Render only matching common images")
    parser.add_argument("--exclude", nargs="+", help="Skip matching common images")
    parser.add_argument("--text", help="Annotation text pattern for both sides")
    parser.add_argument(
        "--diff-only",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Draw only annotations without a same-category IoU match in the other COCO",
    )
    parser.add_argument(
        "--diff-iou-threshold",
        type=float,
        help="IoU threshold for --diff-only bbox matching; default 1.0",
    )
    parser.add_argument("--clobber", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--dry-run", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument(
        "--color-a",
        action="append",
        nargs="+",
        help=(
            "Override side A colors: COLOR or {bbox,mask} COLOR. "
            "For mask, COLOR may be an opacity from 0 to 1."
        ),
    )
    parser.add_argument(
        "--color-b",
        action="append",
        nargs="+",
        help=(
            "Override side B colors: COLOR or {bbox,mask} COLOR. "
            "For mask, COLOR may be an opacity from 0 to 1."
        ),
    )
    parser.add_argument(
        "--color",
        action="append",
        nargs="+",
        help=argparse.SUPPRESS,
    )

    args = parser.parse_args(argv)
    try:
        return run_render_combo(build_render_combo_config(args))
    except ConfigError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
