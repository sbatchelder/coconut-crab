"""Configuration parsing for combined COCO rendering."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..common import normalize_list, parse_optional_template
from ..render.config import ConfigError


@dataclass(frozen=True)
class ColorOverride:
    side: str
    target: str | None
    value: str


@dataclass(frozen=True)
class RenderComboConfig:
    render_a: Path | None
    render_b: Path | None
    coco_a: Path | None
    coco_b: Path | None
    image_root: Path | None
    output: str
    clobber: bool
    dry_run: bool
    bbox_enable: bool | None
    mask_enable: bool | None
    invert_mask: bool | None
    text: str | None
    diff_only: bool
    diff_iou_threshold: float
    include: list[str] | None
    exclude: list[str] | None
    style_a: dict[str, Any]
    style_b: dict[str, Any]
    color_overrides: list[ColorOverride]


DEFAULTS: dict[str, Any] = {
    "render_a": None,
    "render_b": None,
    "coco_a": None,
    "coco_b": None,
    "image_root": None,
    "output": None,
    "clobber": False,
    "dry_run": False,
    "bbox_enable": None,
    "mask_enable": None,
    "invert_mask": None,
    "text": None,
    "diff_only": False,
    "diff_iou_threshold": 1.0,
    "include": None,
    "exclude": None,
    "style-a": {},
    "style-b": {},
    "color": None,
}

ALLOWED_KEYS = set(DEFAULTS)
SIDES = ("a", "b")
COLOR_TARGETS = ("bbox", "mask")


def build_render_combo_config(args: Any) -> RenderComboConfig:
    values = DEFAULTS.copy()
    values.update(load_combo_toml(getattr(args, "config", None)))
    values.update(namespace_combo_overrides(args))
    return render_combo_config_from_values(values)


def load_combo_toml(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {}

    with Path(path).open("rb") as f:
        values = tomllib.load(f)

    unknown = sorted(set(values) - ALLOWED_KEYS)
    if unknown:
        raise ConfigError(f"Unknown compare-render config field(s): {', '.join(unknown)}")
    for key in ("style-a", "style-b"):
        if key in values and not isinstance(values[key], dict):
            raise ConfigError(f"{key} must be a TOML table")
    return values


def namespace_combo_overrides(args: Any) -> dict[str, Any]:
    values = vars(args).copy()
    values.pop("config", None)
    color = list(values.pop("color", None) or [])
    color.extend(side_color_overrides("a", values.pop("color_a", None)))
    color.extend(side_color_overrides("b", values.pop("color_b", None)))
    if color:
        values["color"] = color
    return {key: value for key, value in values.items() if value is not None}


def side_color_overrides(side: str, entries: Any) -> list[list[str]]:
    if entries is None:
        return []
    return [[side, *[str(part) for part in entry]] for entry in entries]


def render_combo_config_from_values(values: dict[str, Any]) -> RenderComboConfig:
    render_a = values.get("render_a")
    render_b = values.get("render_b")
    coco_a = parse_optional_path(values.get("coco_a"))
    coco_b = parse_optional_path(values.get("coco_b"))
    image_root = parse_optional_path(values.get("image_root"))

    if bool(render_a) != bool(render_b):
        raise ConfigError("--render-a and --render-b must be provided together")
    if not render_a and not (coco_a and coco_b and image_root):
        raise ConfigError(
            "provide --render-a/--render-b, or provide --coco-a/--coco-b "
            "with --image-root"
        )

    output = str(values.get("output") or "")
    if not output:
        raise ConfigError("-o/--output is required unless provided by -c/--config")

    include = normalize_list(values.get("include"))
    exclude = normalize_list(values.get("exclude"))
    if include and exclude:
        overlap = set(include) & set(exclude)
        if overlap:
            raise ConfigError(
                f"include and exclude overlap: {', '.join(sorted(overlap))}"
            )

    return RenderComboConfig(
        render_a=Path(str(render_a)) if render_a else None,
        render_b=Path(str(render_b)) if render_b else None,
        coco_a=coco_a,
        coco_b=coco_b,
        image_root=image_root,
        output=output,
        clobber=parse_bool(values.get("clobber")),
        dry_run=parse_bool(values.get("dry_run")),
        bbox_enable=parse_optional_bool(values.get("bbox_enable")),
        mask_enable=parse_optional_bool(values.get("mask_enable")),
        invert_mask=parse_optional_bool(values.get("invert_mask")),
        text=parse_optional_template(values.get("text")),
        diff_only=parse_bool(values.get("diff_only")),
        diff_iou_threshold=parse_iou_threshold(
            values.get("diff_iou_threshold", DEFAULTS["diff_iou_threshold"])),
        include=include,
        exclude=exclude,
        style_a=dict(values.get("style-a") or {}),
        style_b=dict(values.get("style-b") or {}),
        color_overrides=parse_color_overrides(values.get("color")),
    )


def parse_optional_path(value: Any) -> Path | None:
    if value is None:
        return None
    text = str(value)
    if text.lower() in {"", "false", "none", "null"}:
        return None
    return Path(text)


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off", "none", "null", ""}:
        return False
    raise ConfigError(f"Expected boolean value, got: {value!r}")


def parse_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return parse_bool(value)


def parse_iou_threshold(value: Any) -> float:
    try:
        threshold = float(value)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"Expected IoU threshold from 0 to 1, got: {value!r}") from e
    if not 0.0 <= threshold <= 1.0:
        raise ConfigError(f"IoU threshold must be from 0 to 1, got: {value!r}")
    return threshold


def parse_color_overrides(value: Any) -> list[ColorOverride]:
    if value is None:
        return []
    entries = value if isinstance(value, list) else [value]
    return [parse_color_override(entry) for entry in entries]


def parse_color_override(value: Any) -> ColorOverride:
    if not isinstance(value, list):
        raise ConfigError("color override expects SIDE COLOR or SIDE TARGET COLOR")
    parts = [str(part) for part in value]
    if len(parts) == 2:
        side, color = parts
        side = normalize_side(side)
        return ColorOverride(side=side, target=None, value=color)
    if len(parts) == 3:
        side, target, color = parts
        side = normalize_side(side)
        target = target.lower()
        if target not in COLOR_TARGETS:
            raise ConfigError(
                f"color override target must be one of: {', '.join(COLOR_TARGETS)}"
            )
        return ColorOverride(side=side, target=target, value=color)
    raise ConfigError("color override expects SIDE COLOR or SIDE TARGET COLOR")


def normalize_side(value: str) -> str:
    side = value.lower()
    if side not in SIDES:
        raise ConfigError(f"color override side must be one of: {', '.join(SIDES)}")
    return side
