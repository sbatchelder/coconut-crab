#!/usr/bin/env python3
"""Entry point for rendering paired COCO files."""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, build_render_combo_config
from .render import run_render_combo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render paired COCO annotations")
    parser.add_argument("-c", "--config", help="TOML render-combo config file")
    parser.add_argument("--render-a", help="Render TOML for side A")
    parser.add_argument("--render-b", help="Render TOML for side B")
    parser.add_argument("--coco-a", help="COCO JSON for side A; overrides render-a")
    parser.add_argument("--coco-b", help="COCO JSON for side B; overrides render-b")
    parser.add_argument(
        "--image-root",
        help="Shared image root for direct --coco-a/--coco-b rendering",
    )
    parser.add_argument("-o", "--output", help="Per-image combo output pattern")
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
