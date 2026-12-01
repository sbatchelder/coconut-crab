#!/usr/bin/env python3
"""Entry point for rendering one COCO file."""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, build_render_config
from .engine import run_render


def _parse_bool(value: str) -> bool:
    text = value.lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Expected true/false, got: {value!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render COCO annotations")
    parser.add_argument("coco_file_arg", nargs="?", help="COCO JSON file")
    parser.add_argument("-c", "--config", help="TOML render config file")
    parser.add_argument("--coco-file", help="COCO JSON file; overrides config coco_file")
    parser.add_argument("--image-root", help="Root directory for COCO file_name paths")
    parser.add_argument("-o", "--output", help="Per-image output pattern")
    parser.add_argument("--include", nargs="+", help="Render only matching images")
    parser.add_argument("--exclude", nargs="+", help="Skip matching images")
    parser.add_argument(
        "--bbox-enable",
        nargs="?",
        const=True,
        default=None,
        type=_parse_bool,
        help="Draw bbox outlines. Bare flag means true.",
    )
    parser.add_argument(
        "--mask-enable",
        nargs="?",
        const=True,
        default=None,
        type=_parse_bool,
        help="Draw segmentation masks. Bare flag means true.",
    )
    parser.add_argument(
        "--invert-mask",
        nargs="?",
        const=True,
        default=None,
        type=_parse_bool,
        help="Invert rendered segmentation masks. Bare flag means true.",
    )
    parser.add_argument(
        "--invert-mask-scope",
        choices=["image", "bbox"],
        default=None,
        help="Area an inverted mask covers: the whole image (default) or only the "
        "annotation's bbox, which tints around the object without recolouring it.",
    )
    parser.add_argument("--text", help="Annotation text pattern")
    parser.add_argument("--clobber", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--dry-run", action=argparse.BooleanOptionalAction, default=None)

    args = parser.parse_args(argv)
    try:
        return run_render(build_render_config(args))
    except ConfigError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
