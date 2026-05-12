"""Render paired COCO annotations using two render configurations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any, Iterable

from PIL import Image
from tqdm import tqdm

from ..render.config import (
    RenderConfig,
    load_render_config,
    with_forced_style_color,
)
from ..render.engine import (
    CocoDataset,
    FieldFormatter,
    MISSING_FIELD,
    MissingFieldValue,
    clean_format_value,
    get_meta,
    image_standard_fields,
    load_coco,
    lookup_mapping_case_insensitive,
    render_annotations_on_image,
    resolve_image_path,
    save_rendered_image,
)
from .config import ColorOverride, ConfigError, RenderComboConfig


@dataclass(frozen=True)
class ImagePair:
    file_name: str
    image_a: dict[str, Any]
    image_b: dict[str, Any]


class ComboImageFieldContext:
    def __init__(self, pair: ImagePair) -> None:
        self.pair = pair

    def resolve(self, field_name: str) -> Any:
        standard = lookup_mapping_case_insensitive(
            image_standard_fields(self.pair.image_a),
            field_name,
            "standard fields",
        )
        if standard is not MISSING_FIELD:
            return clean_format_value(standard)

        matches: list[tuple[str, Any]] = []
        for source_name, source in [
            ("image A fields", self.pair.image_a),
            ("image A meta fields", get_meta(self.pair.image_a)),
            ("image B fields", self.pair.image_b),
            ("image B meta fields", get_meta(self.pair.image_b)),
        ]:
            found = lookup_mapping_case_insensitive(source, field_name, source_name)
            if found is not MISSING_FIELD:
                matches.append((source_name, clean_format_value(found)))

        if not matches:
            return MissingFieldValue()

        values = {str(value) for _, value in matches}
        if len(values) > 1:
            sources = ", ".join(source for source, _ in matches)
            raise ConfigError(f"Ambiguous image field {{{field_name}}} across {sources}")

        return matches[0][1]


def run_render_combo(config: RenderComboConfig) -> int:
    started = monotonic()
    render_a = load_render_config(config.render_a, coco_file=config.coco_a)
    render_b = load_render_config(config.render_b, coco_file=config.coco_b)
    validate_image_roots(render_a, render_b)

    render_a, render_b = apply_color_overrides(render_a, render_b, config.color_overrides)

    coco_a = load_coco(render_a.coco_file)
    coco_b = load_coco(render_b.coco_file)
    pairs, mapping_summary = build_image_pairs(coco_a, coco_b)
    pairs = select_pairs(pairs, config.include, config.exclude)
    output_paths = validate_output_paths(config.output, pairs)

    if not pairs:
        print("No common images selected for rendering.")
        return 0

    rendered = 0
    skipped = 0
    annotations_a = 0
    annotations_b = 0

    for pair, out_path in tqdm(
        list(zip(pairs, output_paths, strict=True)),
        desc="Rendering image pairs",
        unit="image",
    ):
        annotations_a += len(coco_a.anns_by_image_id.get(int(pair.image_a["id"]), []))
        annotations_b += len(coco_b.anns_by_image_id.get(int(pair.image_b["id"]), []))

        if out_path.exists() and not config.clobber:
            skipped += 1
            continue

        if config.dry_run:
            rendered += 1
            continue

        render_pair_image(pair, coco_a, coco_b, render_a, render_b, out_path)
        rendered += 1

    elapsed = monotonic() - started
    print(
        f"Rendered {rendered} image(s); skipped {skipped} existing output(s). "
        f"Common: {mapping_summary['common']}; "
        f"A-only: {mapping_summary['a_only']}; B-only: {mapping_summary['b_only']}; "
        f"annotations A/B: {annotations_a}/{annotations_b}; {elapsed:.2f}s."
    )
    return 0


def validate_image_roots(render_a: RenderConfig, render_b: RenderConfig) -> None:
    root_a = render_a.image_root.expanduser().resolve(strict=False)
    root_b = render_b.image_root.expanduser().resolve(strict=False)
    if root_a != root_b:
        raise ConfigError(
            "render-a and render-b TOMLs must use the same image_root: "
            f"{render_a.image_root} != {render_b.image_root}"
        )


def apply_color_overrides(
    render_a: RenderConfig,
    render_b: RenderConfig,
    overrides: list[ColorOverride],
) -> tuple[RenderConfig, RenderConfig]:
    for override in overrides:
        bbox: str | None = None
        mask: str | None = None
        opacity: float | None = None

        if override.target is None:
            bbox = override.value
            mask = override.value
        elif override.target == "bbox":
            bbox = override.value
        elif override.target == "mask" and is_opacity(override.value):
            opacity = float(override.value)
        elif override.target == "mask":
            mask = override.value
        else:
            raise ConfigError(f"Unsupported color override target: {override.target}")

        if override.side == "a":
            render_a = with_forced_style_color(
                render_a,
                bbox=bbox,
                mask=mask,
                opacity=opacity,
            )
        else:
            render_b = with_forced_style_color(
                render_b,
                bbox=bbox,
                mask=mask,
                opacity=opacity,
            )
    return render_a, render_b


def is_opacity(value: str) -> bool:
    try:
        parsed = float(value)
    except ValueError:
        return False
    return 0.0 <= parsed <= 1.0


def build_image_pairs(
    coco_a: CocoDataset,
    coco_b: CocoDataset,
) -> tuple[list[ImagePair], dict[str, int]]:
    file_names_a = set(coco_a.images_by_file_name)
    file_names_b = set(coco_b.images_by_file_name)
    common = sorted(file_names_a & file_names_b)
    pairs = [
        ImagePair(
            file_name=file_name,
            image_a=coco_a.images_by_file_name[file_name],
            image_b=coco_b.images_by_file_name[file_name],
        )
        for file_name in common
    ]
    return pairs, {
        "common": len(common),
        "a_only": len(file_names_a - file_names_b),
        "b_only": len(file_names_b - file_names_a),
    }


def select_pairs(
    pairs: list[ImagePair],
    include: list[str] | None,
    exclude: list[str] | None,
) -> list[ImagePair]:
    if include:
        missing = [
            term
            for term in include
            if not any(term in pair_identifiers(pair) for pair in pairs)
        ]
        if missing:
            raise ConfigError(
                f"include value(s) did not match any common images: {', '.join(missing)}"
            )

    include_set = set(include or [])
    exclude_set = set(exclude or [])
    selected: list[ImagePair] = []
    for pair in pairs:
        identifiers = pair_identifiers(pair)
        if include_set and identifiers.isdisjoint(include_set):
            continue
        if exclude_set and not identifiers.isdisjoint(exclude_set):
            continue
        selected.append(pair)
    return selected


def pair_identifiers(pair: ImagePair) -> set[str]:
    path = Path(pair.file_name)
    identifiers = {pair.file_name, path.name, path.stem}
    if str(pair.image_a["id"]) == str(pair.image_b["id"]):
        identifiers.add(str(pair.image_a["id"]))
    return identifiers


def validate_output_paths(
    output_pattern: str,
    pairs: list[ImagePair],
) -> list[Path]:
    paths = [render_combo_output_path(output_pattern, pair) for pair in pairs]
    seen: set[Path] = set()
    duplicates: list[Path] = []
    for path in paths:
        if path in seen:
            duplicates.append(path)
        seen.add(path)
    if duplicates:
        raise ConfigError(
            "output pattern maps multiple image pairs to the same path: "
            f"{preview([str(path) for path in duplicates])}"
        )
    return paths


def render_combo_output_path(
    output_pattern: str,
    pair: ImagePair,
) -> Path:
    try:
        return Path(FieldFormatter(ComboImageFieldContext(pair)).format(output_pattern))
    except Exception as e:
        raise ConfigError(f"Could not format output pattern {output_pattern!r}: {e}") from e


def render_pair_image(
    pair: ImagePair,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    render_a: RenderConfig,
    render_b: RenderConfig,
    out_path: Path,
) -> None:
    image_path = resolve_image_path(pair.image_a, render_a.image_root)
    with Image.open(image_path) as src:
        base = src.convert("RGBA")

    render_annotations_on_image(
        base,
        coco_a,
        pair.image_a,
        render_a,
        source_ab="a",
    )
    render_annotations_on_image(
        base,
        coco_b,
        pair.image_b,
        render_b,
        source_ab="b",
    )
    save_rendered_image(base, out_path)


def preview(values: Iterable[Any], limit: int = 5) -> str:
    items = list(values)
    shown = ", ".join(str(value) for value in items[:limit])
    if len(items) > limit:
        shown += f", ... ({len(items)} total)"
    return shown
