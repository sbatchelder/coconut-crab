"""Configuration parsing for combined COCO rendering."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..common import normalize_list
from ..render.config import ConfigError


@dataclass(frozen=True)
class ColorOverride:
    side: str
    target: str | None
    value: str


@dataclass(frozen=True)
class RenderComboConfig:
    render_a: Path
    render_b: Path
    coco_a: Path | None
    coco_b: Path | None
    output: str
    clobber: bool
    dry_run: bool
    include: list[str] | None
    exclude: list[str] | None
    color_overrides: list[ColorOverride]


DEFAULTS: dict[str, Any] = {
    "render_a": None,
    "render_b": None,
    "coco_a": None,
    "coco_b": None,
    "output": None,
    "clobber": False,
    "dry_run": False,
    "include": None,
    "exclude": None,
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
        raise ConfigError(f"Unknown render-combo config field(s): {', '.join(unknown)}")
    return values


def namespace_combo_overrides(args: Any) -> dict[str, Any]:
    values = vars(args).copy()
    values.pop("config", None)
    return {key: value for key, value in values.items() if value is not None}


def render_combo_config_from_values(values: dict[str, Any]) -> RenderComboConfig:
    render_a = values.get("render_a")
    render_b = values.get("render_b")
    if not render_a:
        raise ConfigError("--render-a is required unless provided by -c/--config")
    if not render_b:
        raise ConfigError("--render-b is required unless provided by -c/--config")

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
        render_a=Path(str(render_a)),
        render_b=Path(str(render_b)),
        coco_a=parse_optional_path(values.get("coco_a")),
        coco_b=parse_optional_path(values.get("coco_b")),
        output=output,
        clobber=parse_bool(values.get("clobber")),
        dry_run=parse_bool(values.get("dry_run")),
        include=include,
        exclude=exclude,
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


def parse_color_overrides(value: Any) -> list[ColorOverride]:
    if value is None:
        return []
    entries = value if isinstance(value, list) else [value]
    return [parse_color_override(entry) for entry in entries]


def parse_color_override(value: Any) -> ColorOverride:
    if not isinstance(value, list):
        raise ConfigError("--color expects SIDE COLOR or SIDE TARGET COLOR")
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
                f"--color target must be one of: {', '.join(COLOR_TARGETS)}"
            )
        return ColorOverride(side=side, target=target, value=color)
    raise ConfigError("--color expects SIDE COLOR or SIDE TARGET COLOR")


def normalize_side(value: str) -> str:
    side = value.lower()
    if side not in SIDES:
        raise ConfigError(f"--color side must be one of: {', '.join(SIDES)}")
    return side
