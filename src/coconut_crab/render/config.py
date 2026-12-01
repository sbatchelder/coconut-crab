"""Configuration parsing for single-COCO rendering."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..common import normalize_list, parse_optional_template


class ConfigError(ValueError):
    pass


TEXT_ALIGN_VERTICALS = {"top", "bottom"}
TEXT_ALIGN_HORIZONTALS = {"left", "right", "center"}
TEXT_ALIGN_PLACEMENTS = {"outside", "inside"}
TEXT_ALIGN_KEYWORDS = (
    TEXT_ALIGN_VERTICALS | TEXT_ALIGN_HORIZONTALS | TEXT_ALIGN_PLACEMENTS
)
DEFAULT_TEXT_ALIGN = "top-left-outside"


@dataclass(frozen=True)
class RenderStyle:
    default: str = "cyan"
    opacity: float = 0.28
    bbox: str | None = None
    mask: str | None = None
    label_colors: dict[str, str] | None = None
    bbox_label_colors: dict[str, str] | None = None
    mask_label_colors: dict[str, str] | None = None
    line_weight: int = 3
    text_size: int = 12
    text_align: str = DEFAULT_TEXT_ALIGN
    bbox_forced_color: str | None = None
    mask_forced_color: str | None = None

    def color_for(self, label: str, kind: str) -> str:
        label_key = label.casefold()
        label_colors = self.label_colors or {}
        bbox_label_colors = self.bbox_label_colors or {}
        mask_label_colors = self.mask_label_colors or {}

        if kind == "bbox":
            if self.bbox_forced_color is not None:
                return self.bbox_forced_color
            if label_key in bbox_label_colors:
                return bbox_label_colors[label_key]
            if label_key in label_colors:
                return label_colors[label_key]
            return self.bbox or self.default

        if kind == "mask":
            if self.mask_forced_color is not None:
                return self.mask_forced_color
            if label_key in mask_label_colors:
                return mask_label_colors[label_key]
            if label_key in label_colors:
                return label_colors[label_key]
            return self.mask or self.default

        raise ConfigError(f"Unknown style kind: {kind}")


@dataclass(frozen=True)
class RenderConfig:
    coco_file: Path
    image_root: Path
    output: str
    clobber: bool
    dry_run: bool
    include: list[str] | None
    exclude: list[str] | None
    bbox_enable: bool
    mask_enable: bool
    invert_mask: bool
    invert_mask_scope: str
    text: str | None
    style: RenderStyle


DEFAULTS: dict[str, Any] = {
    "coco_file": None,
    "image_root": "data/images",
    "output": "data/rendered/{FILE_STEM}.png",
    "clobber": False,
    "dry_run": False,
    "include": None,
    "exclude": None,
    "bbox_enable": True,
    "mask_enable": True,
    "invert_mask": False,
    "invert_mask_scope": "image",
    "text": None,
    "style": {},
}

ALLOWED_KEYS = set(DEFAULTS)
KNOWN_STYLE_KEYS = {
    "default",
    "opacity",
    "bbox",
    "mask",
    "line_weight",
    "text_size",
    "text_align",
    "text_location",
}


def build_render_config(args: Any) -> RenderConfig:
    values = DEFAULTS.copy()
    values.update(load_render_toml(getattr(args, "config", None)))
    values.update(namespace_render_overrides(args))
    return render_config_from_values(values)


def load_render_config(
    path: str | Path,
    *,
    coco_file: str | Path | None = None,
) -> RenderConfig:
    values = DEFAULTS.copy()
    values.update(load_render_toml(path))
    if coco_file is not None:
        values["coco_file"] = coco_file
    return render_config_from_values(values)


def namespace_render_overrides(args: Any) -> dict[str, Any]:
    values = vars(args).copy()
    values.pop("config", None)
    positional_coco_file = values.pop("coco_file_arg", None)
    option_coco_file = values.get("coco_file")
    if positional_coco_file is not None and option_coco_file is not None:
        raise ConfigError("Use either positional coco file or --coco-file, not both")
    if positional_coco_file is not None:
        values["coco_file"] = positional_coco_file
    return {key: value for key, value in values.items() if value is not None}


def load_render_toml(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {}

    with Path(path).open("rb") as f:
        values = tomllib.load(f)

    unknown = sorted(set(values) - ALLOWED_KEYS)
    if unknown:
        raise ConfigError(f"Unknown render config field(s): {', '.join(unknown)}")

    if "style" in values and not isinstance(values["style"], dict):
        raise ConfigError("style must be a TOML table")

    return values


def render_config_from_values(values: dict[str, Any]) -> RenderConfig:
    coco_file = values.get("coco_file")
    if not coco_file:
        raise ConfigError("coco_file is required unless provided by --coco-file")

    include = normalize_list(values.get("include"))
    exclude = normalize_list(values.get("exclude"))
    if include and exclude:
        overlap = set(include) & set(exclude)
        if overlap:
            raise ConfigError(
                f"include and exclude overlap: {', '.join(sorted(overlap))}"
            )

    output = str(values.get("output") or "")
    if not output:
        raise ConfigError("output is required unless provided by -c/--config")

    return RenderConfig(
        coco_file=Path(str(coco_file)),
        image_root=Path(str(values.get("image_root") or "data/images")),
        output=output,
        clobber=parse_bool(values.get("clobber")),
        dry_run=parse_bool(values.get("dry_run")),
        include=include,
        exclude=exclude,
        bbox_enable=parse_bool(values.get("bbox_enable")),
        mask_enable=parse_bool(values.get("mask_enable")),
        invert_mask=parse_bool(values.get("invert_mask")),
        invert_mask_scope=parse_invert_mask_scope(values.get("invert_mask_scope")),
        text=parse_optional_template(values.get("text")),
        style=parse_style(values.get("style") or {}),
    )


def parse_style(value: dict[str, Any]) -> RenderStyle:
    check_case_ambiguous_keys(value, "style")

    style_lookup = {str(key).casefold(): (str(key), raw) for key, raw in value.items()}

    text_align = parse_text_align(
        style_lookup.get("text_align", style_lookup.get("text_location"))[1]
        if "text_align" in style_lookup or "text_location" in style_lookup
        else None,
        field_name="style.text_align",
    )

    opacity = float(style_lookup.get("opacity", ("opacity", 0.28))[1])
    if not 0.0 <= opacity <= 1.0:
        raise ConfigError("style.opacity must be between 0 and 1")

    line_weight = int(style_lookup.get("line_weight", ("line_weight", 3))[1])
    if line_weight < 1:
        raise ConfigError("style.line_weight must be >= 1")

    text_size = int(style_lookup.get("text_size", ("text_size", 12))[1])
    if text_size < 1:
        raise ConfigError("style.text_size must be >= 1")

    label_colors: dict[str, str] = {}
    bbox_label_colors: dict[str, str] = {}
    mask_label_colors: dict[str, str] = {}

    for raw_key, raw_value in value.items():
        key = str(raw_key)
        folded = key.casefold()
        if folded in KNOWN_STYLE_KEYS:
            continue

        color = str(raw_value)
        if folded.startswith("bbox_"):
            label = key[5:]
            if not label:
                raise ConfigError("style bbox_LABEL field must include a label")
            add_label_style(bbox_label_colors, label, color, "bbox")
        elif folded.startswith("mask_"):
            label = key[5:]
            if not label:
                raise ConfigError("style mask_LABEL field must include a label")
            add_label_style(mask_label_colors, label, color, "mask")
        else:
            add_label_style(label_colors, key, color, "label")

    return RenderStyle(
        default=str(style_lookup.get("default", ("default", "cyan"))[1] or "cyan"),
        opacity=opacity,
        bbox=parse_optional_color(style_lookup.get("bbox", ("bbox", None))[1]),
        mask=parse_optional_color(style_lookup.get("mask", ("mask", None))[1]),
        label_colors=label_colors,
        bbox_label_colors=bbox_label_colors,
        mask_label_colors=mask_label_colors,
        line_weight=line_weight,
        text_size=text_size,
        text_align=text_align,
    )


def parse_text_align(value: Any, *, field_name: str = "text_align") -> str:
    if value is None or value == "":
        return DEFAULT_TEXT_ALIGN

    tokens = [token.casefold() for token in re.split(r"[^A-Za-z0-9]+", str(value))]
    tokens = [token for token in tokens if token]
    if not tokens:
        return DEFAULT_TEXT_ALIGN

    verticals: set[str] = set()
    horizontals: set[str] = set()
    placements: set[str] = set()

    for token in tokens:
        if token not in TEXT_ALIGN_KEYWORDS:
            allowed = ", ".join(
                sorted(
                    TEXT_ALIGN_VERTICALS
                    | TEXT_ALIGN_HORIZONTALS
                    | TEXT_ALIGN_PLACEMENTS
                )
            )
            raise ConfigError(
                f"{field_name} has unknown keyword {token!r}; expected one of: {allowed}"
            )
        if token in TEXT_ALIGN_VERTICALS:
            verticals.add(token)
        elif token in TEXT_ALIGN_HORIZONTALS:
            horizontals.add(token)
        elif token in TEXT_ALIGN_PLACEMENTS:
            placements.add(token)

    if len(verticals) > 1:
        raise ConfigError(f"{field_name} cannot include both top and bottom")
    if len(horizontals) > 1:
        raise ConfigError(
            f"{field_name} can include only one of left, right, center"
        )
    if len(placements) > 1:
        raise ConfigError(f"{field_name} cannot include both outside and inside")

    vertical = next(iter(verticals), "top")
    horizontal = next(iter(horizontals), "left")
    placement = next(iter(placements), "outside")

    return f"{vertical}-{horizontal}-{placement}"


def add_label_style(
    target: dict[str, str],
    label: str,
    color: str,
    style_kind: str,
) -> None:
    label_key = label.casefold()
    if label_key in target:
        raise ConfigError(f"Ambiguous style.{style_kind} label: {label}")
    target[label_key] = color


def parse_optional_color(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None


INVERT_MASK_SCOPES = ("image", "bbox")


def parse_invert_mask_scope(value: Any) -> str:
    """Where an inverted mask is drawn: the whole image, or only inside the bbox."""
    if value is None or value == "":
        return "image"
    scope = str(value).casefold()
    if scope not in INVERT_MASK_SCOPES:
        raise ConfigError(
            f"invert_mask_scope must be one of {', '.join(INVERT_MASK_SCOPES)}, got: {value!r}"
        )
    return scope


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off", "none", "null", ""}:
        return False
    raise ConfigError(f"Expected boolean value, got: {value!r}")


def check_case_ambiguous_keys(mapping: dict[str, Any], label: str) -> None:
    seen: dict[str, str] = {}
    for key in mapping:
        text = str(key)
        folded = text.casefold()
        if folded in seen and seen[folded] != text:
            raise ConfigError(f"Ambiguous {label} field names: {seen[folded]}, {text}")
        seen[folded] = text


def with_forced_style_color(
    config: RenderConfig,
    *,
    bbox: str | None = None,
    mask: str | None = None,
    opacity: float | None = None,
) -> RenderConfig:
    style = config.style
    if bbox is not None:
        style = replace(style, bbox_forced_color=bbox)
    if mask is not None:
        style = replace(style, mask_forced_color=mask)
    if opacity is not None:
        style = replace(style, opacity=opacity)
    return replace(config, style=style)
