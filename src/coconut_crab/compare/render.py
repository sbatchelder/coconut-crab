"""Render paired COCO annotations using two render configurations."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Any, Iterable

from PIL import Image
from tqdm import tqdm

from ..render.config import (
    RenderConfig,
    check_case_ambiguous_keys,
    load_render_config,
    parse_text_align,
    render_config_from_values,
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


@dataclass(frozen=True)
class DiffAnnotations:
    annotations_a: list[dict[str, Any]]
    annotations_b: list[dict[str, Any]]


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
    render_a = load_combo_side_config(config, side="a")
    render_b = load_combo_side_config(config, side="b")
    validate_image_roots(render_a, render_b)

    render_a, render_b = apply_color_overrides(render_a, render_b, config.color_overrides)
    validate_diff_config(config, render_a, render_b)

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
        diff_annotations = diff_annotations_for_pair(
            pair, coco_a, coco_b, config) if config.diff_only else None
        if diff_annotations is None:
            annotations_a += len(coco_a.anns_by_image_id.get(int(pair.image_a["id"]), []))
            annotations_b += len(coco_b.anns_by_image_id.get(int(pair.image_b["id"]), []))
        else:
            annotations_a += len(diff_annotations.annotations_a)
            annotations_b += len(diff_annotations.annotations_b)

        if out_path.exists() and not config.clobber:
            skipped += 1
            continue

        if config.dry_run:
            rendered += 1
            continue

        render_pair_image(
            pair,
            coco_a,
            coco_b,
            render_a,
            render_b,
            out_path,
            diff_annotations=diff_annotations,
        )
        rendered += 1

    elapsed = monotonic() - started
    print(
        f"Rendered {rendered} image(s); skipped {skipped} existing output(s). "
        f"Common: {mapping_summary['common']}; "
        f"A-only: {mapping_summary['a_only']}; B-only: {mapping_summary['b_only']}; "
        f"annotations A/B: {annotations_a}/{annotations_b}; {elapsed:.2f}s."
    )
    return 0


def validate_diff_config(
    config: RenderComboConfig,
    render_a: RenderConfig,
    render_b: RenderConfig,
) -> None:
    if not config.diff_only:
        return
    if render_a.mask_enable or render_b.mask_enable:
        raise ConfigError(
            "diff_only mask comparison is not implemented yet; set mask_enable = false"
        )


def load_combo_side_config(config: RenderComboConfig, *, side: str) -> RenderConfig:
    if side == "a":
        render_path = config.render_a
        coco_file = config.coco_a
        style_overrides = config.style_a
    elif side == "b":
        render_path = config.render_b
        coco_file = config.coco_b
        style_overrides = config.style_b
    else:
        raise ConfigError(f"Unknown combo side: {side}")

    if render_path is not None:
        render_config = load_render_config(render_path, coco_file=coco_file)
        render_config = apply_render_overrides(render_config, config)
        return apply_side_style_overrides(render_config, style_overrides, f"style-{side}")
    if coco_file is None or config.image_root is None:
        raise ConfigError(f"Side {side} requires a COCO file and image_root")
    render_config = render_config_from_values(
        {
            "coco_file": coco_file,
            "image_root": config.image_root,
            "output": config.output,
            "clobber": config.clobber,
            "dry_run": config.dry_run,
        }
    )
    render_config = apply_render_overrides(render_config, config)
    return apply_side_style_overrides(render_config, style_overrides, f"style-{side}")


def apply_render_overrides(
    render_config: RenderConfig,
    combo_config: RenderComboConfig,
) -> RenderConfig:
    values: dict[str, Any] = {}
    if combo_config.bbox_enable is not None:
        values["bbox_enable"] = combo_config.bbox_enable
    if combo_config.mask_enable is not None:
        values["mask_enable"] = combo_config.mask_enable
    if combo_config.invert_mask is not None:
        values["invert_mask"] = combo_config.invert_mask
    if combo_config.text is not None:
        values["text"] = combo_config.text
    if values:
        return replace(render_config, **values)
    return render_config


def apply_side_style_overrides(
    render_config: RenderConfig,
    values: dict[str, Any],
    section_name: str,
) -> RenderConfig:
    if not values:
        return render_config

    check_case_ambiguous_keys(values, section_name)
    style = render_config.style
    label_colors = dict(style.label_colors or {})
    bbox_label_colors = dict(style.bbox_label_colors or {})
    mask_label_colors = dict(style.mask_label_colors or {})

    for raw_key, raw_value in values.items():
        key = str(raw_key)
        folded = key.casefold()
        if folded == "default":
            style = replace(style, default=str(raw_value))
        elif folded == "opacity":
            opacity = float(raw_value)
            if not 0.0 <= opacity <= 1.0:
                raise ConfigError(f"{section_name}.opacity must be between 0 and 1")
            style = replace(style, opacity=opacity)
        elif folded == "bbox":
            style = replace(style, bbox_forced_color=optional_color(raw_value))
        elif folded == "mask":
            style = replace(style, mask_forced_color=optional_color(raw_value))
        elif folded == "line_weight":
            line_weight = int(raw_value)
            if line_weight < 1:
                raise ConfigError(f"{section_name}.line_weight must be >= 1")
            style = replace(style, line_weight=line_weight)
        elif folded == "text_size":
            text_size = int(raw_value)
            if text_size < 1:
                raise ConfigError(f"{section_name}.text_size must be >= 1")
            style = replace(style, text_size=text_size)
        elif folded in {"text_align", "text_location"}:
            style = replace(
                style,
                text_align=parse_text_align(
                    raw_value,
                    field_name=f"{section_name}.text_align",
                ),
            )
        elif folded.startswith("bbox_"):
            set_label_color(bbox_label_colors, key[5:], raw_value, section_name)
        elif folded.startswith("mask_"):
            set_label_color(mask_label_colors, key[5:], raw_value, section_name)
        else:
            set_label_color(label_colors, key, raw_value, section_name)

    return replace(
        render_config,
        style=replace(
            style,
            label_colors=label_colors,
            bbox_label_colors=bbox_label_colors,
            mask_label_colors=mask_label_colors,
        ),
    )


def optional_color(value: Any) -> str | None:
    text = str(value)
    return text or None


def set_label_color(
    target: dict[str, str],
    label: str,
    value: Any,
    section_name: str,
) -> None:
    if not label:
        raise ConfigError(f"{section_name} label style field must include a label")
    target[label.casefold()] = str(value)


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
    *,
    diff_annotations: DiffAnnotations | None = None,
) -> None:
    image_path = resolve_image_path(pair.image_a, render_a.image_root)
    with Image.open(image_path) as src:
        base = src.convert("RGBA")

    render_dataset_a = coco_a
    render_dataset_b = coco_b
    if diff_annotations is not None:
        render_dataset_a = with_pair_annotations(
            coco_a, pair.image_a, diff_annotations.annotations_a)
        render_dataset_b = with_pair_annotations(
            coco_b, pair.image_b, diff_annotations.annotations_b)

    render_annotations_on_image(
        base,
        render_dataset_a,
        pair.image_a,
        render_a,
        source_ab="a",
    )
    render_annotations_on_image(
        base,
        render_dataset_b,
        pair.image_b,
        render_b,
        source_ab="b",
    )
    save_rendered_image(base, out_path)


def diff_annotations_for_pair(
    pair: ImagePair,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    config: RenderComboConfig,
) -> DiffAnnotations:
    anns_a = coco_a.anns_by_image_id.get(int(pair.image_a["id"]), [])
    anns_b = coco_b.anns_by_image_id.get(int(pair.image_b["id"]), [])
    matched_a, matched_b = matched_annotation_indexes(
        anns_a,
        anns_b,
        coco_a,
        coco_b,
        iou_threshold=config.diff_iou_threshold,
    )
    return DiffAnnotations(
        annotations_a=[ann for i, ann in enumerate(anns_a) if i not in matched_a],
        annotations_b=[ann for i, ann in enumerate(anns_b) if i not in matched_b],
    )


def matched_annotation_indexes(
    anns_a: list[dict[str, Any]],
    anns_b: list[dict[str, Any]],
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    *,
    iou_threshold: float,
) -> tuple[set[int], set[int]]:
    candidates: list[tuple[float, int, int]] = []
    for index_a, ann_a in enumerate(anns_a):
        category_a = annotation_category_key(ann_a, coco_a)
        bbox_a = ann_a.get("bbox")
        if category_a is None or not valid_bbox(bbox_a):
            continue
        for index_b, ann_b in enumerate(anns_b):
            if category_a != annotation_category_key(ann_b, coco_b):
                continue
            bbox_b = ann_b.get("bbox")
            if not valid_bbox(bbox_b):
                continue
            iou = bbox_iou(bbox_a, bbox_b)
            if iou >= iou_threshold:
                candidates.append((iou, index_a, index_b))

    candidates.sort(
        key=lambda item: (
            -item[0],
            annotation_sort_id(anns_a[item[1]]),
            annotation_sort_id(anns_b[item[2]]),
            item[1],
            item[2],
        )
    )
    matched_a: set[int] = set()
    matched_b: set[int] = set()
    for _iou, index_a, index_b in candidates:
        if index_a in matched_a or index_b in matched_b:
            continue
        matched_a.add(index_a)
        matched_b.add(index_b)
    return matched_a, matched_b


def annotation_category_key(
    annotation: dict[str, Any],
    dataset: CocoDataset,
) -> str | None:
    category_id = annotation.get("category_id")
    if category_id is None:
        return None
    category = dataset.categories_by_id.get(int(category_id))
    if category and category.get("name") is not None:
        return str(category["name"]).casefold()
    return f"id:{int(category_id)}"


def valid_bbox(value: Any) -> bool:
    if not isinstance(value, list) or len(value) != 4:
        return False
    try:
        x, y, width, height = [float(part) for part in value]
    except (TypeError, ValueError):
        return False
    return width >= 0 and height >= 0 and all(
        part == part for part in (x, y, width, height)
    )


def bbox_iou(bbox_a: Any, bbox_b: Any) -> float:
    ax, ay, aw, ah = [float(part) for part in bbox_a]
    bx, by, bw, bh = [float(part) for part in bbox_b]
    ax2 = ax + aw
    ay2 = ay + ah
    bx2 = bx + bw
    by2 = by + bh
    intersection_w = max(0.0, min(ax2, bx2) - max(ax, bx))
    intersection_h = max(0.0, min(ay2, by2) - max(ay, by))
    intersection = intersection_w * intersection_h
    union = aw * ah + bw * bh - intersection
    if union <= 0.0:
        return 0.0
    return intersection / union


def annotation_sort_id(annotation: dict[str, Any]) -> tuple[int, str]:
    value = annotation.get("id")
    if isinstance(value, int):
        return (0, f"{value:020d}")
    return (1, str(value))


def with_pair_annotations(
    dataset: CocoDataset,
    image: dict[str, Any],
    annotations: list[dict[str, Any]],
) -> CocoDataset:
    anns_by_image_id = dict(dataset.anns_by_image_id)
    anns_by_image_id[int(image["id"])] = annotations
    return replace(dataset, anns_by_image_id=anns_by_image_id)


def preview(values: Iterable[Any], limit: int = 5) -> str:
    items = list(values)
    shown = ", ".join(str(value) for value in items[:limit])
    if len(items) > limit:
        shown += f", ... ({len(items)} total)"
    return shown
