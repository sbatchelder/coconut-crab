"""Render COCO annotations onto their source images."""

from __future__ import annotations

import json
import string
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
from pycocotools import mask as mask_utils
from tqdm import tqdm

from .config import ConfigError, RenderConfig

Image.MAX_IMAGE_PIXELS = None


@dataclass(frozen=True)
class CocoDataset:
    path: Path
    raw: dict[str, Any]
    images: list[dict[str, Any]]
    images_by_id: dict[int, dict[str, Any]]
    images_by_file_name: dict[str, dict[str, Any]]
    anns_by_image_id: dict[int, list[dict[str, Any]]]
    categories_by_id: dict[int, dict[str, Any]]


class MissingFieldValue:
    def __format__(self, format_spec: str) -> str:
        return ""

    def __str__(self) -> str:
        return ""


class FieldContext:
    def __init__(
        self,
        standards: dict[str, Any],
        sources: list[tuple[str, dict[str, Any] | None]],
    ) -> None:
        self.standards = standards
        self.sources = sources

    def resolve(self, field_name: str) -> Any:
        standard = lookup_mapping_case_insensitive(
            self.standards,
            field_name,
            "standard fields",
        )
        if standard is not MISSING_FIELD:
            return clean_format_value(standard)

        for source_name, source in self.sources:
            found = lookup_mapping_case_insensitive(source, field_name, source_name)
            if found is not MISSING_FIELD:
                return clean_format_value(found)

        return MissingFieldValue()


class FieldFormatter(string.Formatter):
    def __init__(self, context: FieldContext) -> None:
        super().__init__()
        self.context = context

    def get_value(
        self,
        key: int | str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        if isinstance(key, str):
            return self.context.resolve(key)
        return super().get_value(key, args, kwargs)


MISSING_FIELD = object()


def run_render(config: RenderConfig) -> int:
    started = monotonic()
    dataset = load_coco(config.coco_file)
    images = select_images(dataset.images, config.include, config.exclude)
    output_paths = validate_output_paths(config, images)

    if not images:
        print("No images selected for rendering.")
        return 0

    rendered = 0
    skipped = 0
    annotation_count = 0

    for image, out_path in tqdm(
        list(zip(images, output_paths, strict=True)),
        desc="Rendering images",
        unit="image",
    ):
        anns = dataset.anns_by_image_id.get(int(image["id"]), [])
        annotation_count += len(anns)

        if out_path.exists() and not config.clobber:
            skipped += 1
            continue

        if config.dry_run:
            rendered += 1
            continue

        render_dataset_image(dataset, image, config, out_path)
        rendered += 1

    elapsed = monotonic() - started
    print(
        f"Rendered {rendered} image(s); skipped {skipped} existing output(s). "
        f"Processed {annotation_count} annotation(s) in {elapsed:.2f}s."
    )
    return 0


def load_coco(path: Path) -> CocoDataset:
    try:
        with path.open() as f:
            raw = json.load(f)
    except FileNotFoundError as e:
        raise ConfigError(f"COCO file not found: {path}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"Invalid JSON in {path}: {e}") from e

    images = raw.get("images")
    if not isinstance(images, list):
        raise ConfigError(f"{path}: COCO JSON must contain an images list")

    images_by_id: dict[int, dict[str, Any]] = {}
    images_by_file_name: dict[str, dict[str, Any]] = {}
    duplicate_ids: list[int] = []
    duplicate_file_names: list[str] = []
    missing_file_name: list[Any] = []

    for image in images:
        if "id" not in image:
            raise ConfigError(f"{path}: image missing id")
        image_id = int(image["id"])
        if image_id in images_by_id:
            duplicate_ids.append(image_id)
        images_by_id[image_id] = image

        file_name = image.get("file_name")
        if file_name is None:
            missing_file_name.append(image_id)
            continue
        file_name_text = str(file_name)
        if file_name_text in images_by_file_name:
            duplicate_file_names.append(file_name_text)
        images_by_file_name[file_name_text] = image

    if duplicate_ids:
        raise ConfigError(f"{path}: duplicate image id(s): {preview(duplicate_ids)}")
    if missing_file_name:
        raise ConfigError(
            f"{path}: image(s) missing standard file_name field: "
            f"{preview(missing_file_name)}"
        )
    if duplicate_file_names:
        raise ConfigError(
            f"{path}: duplicate file_name value(s): {preview(duplicate_file_names)}"
        )

    annotations = raw.get("annotations", [])
    if not isinstance(annotations, list):
        raise ConfigError(f"{path}: annotations must be a list")
    anns_by_image_id: dict[int, list[dict[str, Any]]] = {}
    for ann in annotations:
        if "image_id" not in ann:
            raise ConfigError(f"{path}: annotation missing image_id")
        anns_by_image_id.setdefault(int(ann["image_id"]), []).append(ann)

    categories = raw.get("categories", [])
    if not isinstance(categories, list):
        raise ConfigError(f"{path}: categories must be a list")
    categories_by_id = {
        int(category["id"]): category
        for category in categories
        if isinstance(category, dict) and "id" in category
    }

    return CocoDataset(
        path=path,
        raw=raw,
        images=images,
        images_by_id=images_by_id,
        images_by_file_name=images_by_file_name,
        anns_by_image_id=anns_by_image_id,
        categories_by_id=categories_by_id,
    )


def select_images(
    images: list[dict[str, Any]],
    include: list[str] | None,
    exclude: list[str] | None,
) -> list[dict[str, Any]]:
    if include:
        missing = [
            term
            for term in include
            if not any(term in image_identifiers(image) for image in images)
        ]
        if missing:
            raise ConfigError(
                f"include value(s) did not match any images: {', '.join(missing)}"
            )

    selected = []
    include_set = set(include or [])
    exclude_set = set(exclude or [])
    for image in images:
        identifiers = image_identifiers(image)
        if include_set and identifiers.isdisjoint(include_set):
            continue
        if exclude_set and not identifiers.isdisjoint(exclude_set):
            continue
        selected.append(image)
    return selected


def image_identifiers(image: dict[str, Any]) -> set[str]:
    identifiers = {str(image["id"])}
    file_name = image.get("file_name")
    if file_name:
        path = Path(str(file_name))
        identifiers.update({str(file_name), path.name, path.stem})
    return identifiers


def validate_output_paths(
    config: RenderConfig,
    images: list[dict[str, Any]],
) -> list[Path]:
    paths = [render_output_path(config.output, image) for image in images]
    seen: set[Path] = set()
    duplicates: list[Path] = []
    for path in paths:
        if path in seen:
            duplicates.append(path)
        seen.add(path)
    if duplicates:
        raise ConfigError(
            "output pattern maps multiple images to the same path: "
            f"{preview([str(path) for path in duplicates])}"
        )
    return paths


def render_dataset_image(
    dataset: CocoDataset,
    image: dict[str, Any],
    config: RenderConfig,
    out_path: Path,
) -> None:
    image_path = resolve_image_path(image, config.image_root)
    with Image.open(image_path) as src:
        base = src.convert("RGBA")

    render_annotations_on_image(base, dataset, image, config)
    save_rendered_image(base, out_path)


def render_annotations_on_image(
    base: Image.Image,
    dataset: CocoDataset,
    image: dict[str, Any],
    config: RenderConfig,
    *,
    source_ab: str | None = None,
) -> None:
    anns = dataset.anns_by_image_id.get(int(image["id"]), [])

    if config.mask_enable:
        for ann in anns:
            label = category_name(ann, dataset)
            color = color_rgb(config.style.color_for(label, "mask"))
            draw_annotation_mask(base, ann, color, config)

    draw = ImageDraw.Draw(base, "RGBA")
    font = load_font(config.style.text_size)
    for ann in anns:
        label = category_name(ann, dataset)
        bbox_color = color_rgb(config.style.color_for(label, "bbox"))
        if config.bbox_enable:
            draw_bbox(draw, ann, bbox_color, config.style.line_weight)
        if config.text:
            draw_annotation_text(
                draw,
                base.size,
                font,
                ann,
                dataset,
                image,
                bbox_color,
                config,
                source_ab=source_ab,
            )


def draw_annotation_mask(
    image: Image.Image,
    ann: dict[str, Any],
    color: tuple[int, int, int],
    config: RenderConfig,
) -> None:
    mask = segmentation_mask(ann.get("segmentation"), image.size)
    if mask is None:
        return
    if config.invert_mask:
        mask = ImageChops.invert(mask)
        if config.invert_mask_scope == "bbox":
            mask = ImageChops.multiply(mask, bbox_mask(ann.get("bbox"), image.size))

    alpha = int(round(255 * config.style.opacity))
    overlay = Image.new("RGBA", image.size, (*color, 0))
    overlay.putalpha(mask.point(lambda p: alpha if p else 0))
    image.alpha_composite(overlay)


def bbox_mask(bbox: Any, size: tuple[int, int]) -> Image.Image:
    """L-mode mask that is 255 inside a COCO [x, y, w, h] bbox and 0 elsewhere."""
    mask = Image.new("L", size, 0)
    if bbox and len(bbox) == 4:
        x, y, w, h = (float(v) for v in bbox)
        if w > 0 and h > 0:
            ImageDraw.Draw(mask).rectangle([x, y, x + w - 1, y + h - 1], fill=255)
    return mask


def segmentation_mask(segmentation: Any, size: tuple[int, int]) -> Image.Image | None:
    if not segmentation:
        return None

    width, height = size
    if isinstance(segmentation, list):
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        for polygon in normalize_polygons(segmentation):
            if len(polygon) < 6:
                continue
            points = [
                (float(polygon[i]), float(polygon[i + 1]))
                for i in range(0, len(polygon) - 1, 2)
            ]
            draw.polygon(points, fill=255)
        return mask if mask.getbbox() else None

    if isinstance(segmentation, dict):
        try:
            rle = segmentation
            if isinstance(segmentation.get("counts"), list):
                rle = mask_utils.frPyObjects(segmentation, height, width)
            decoded = mask_utils.decode(rle)
        except Exception as e:
            raise ConfigError(f"Could not decode segmentation RLE: {e}") from e
        if decoded.ndim == 3:
            decoded = decoded[:, :, 0]
        mask_array = (decoded > 0).astype(np.uint8) * 255
        return Image.fromarray(mask_array, mode="L")

    raise ConfigError(f"Unsupported COCO segmentation type: {type(segmentation).__name__}")


def normalize_polygons(segmentation: list[Any]) -> list[list[float]]:
    if not segmentation:
        return []
    if all(isinstance(item, (int, float)) for item in segmentation):
        return [segmentation]
    return [polygon for polygon in segmentation if isinstance(polygon, list)]


def draw_bbox(
    draw: ImageDraw.ImageDraw,
    ann: dict[str, Any],
    color: tuple[int, int, int],
    line_weight: int,
) -> None:
    bbox = ann.get("bbox")
    if not bbox or len(bbox) != 4:
        return
    x, y, w, h = [float(v) for v in bbox]
    draw.rectangle([x, y, x + w, y + h], outline=(*color, 255), width=line_weight)


def draw_annotation_text(
    draw: ImageDraw.ImageDraw,
    image_size: tuple[int, int],
    font: ImageFont.ImageFont,
    ann: dict[str, Any],
    dataset: CocoDataset,
    image: dict[str, Any],
    color: tuple[int, int, int],
    config: RenderConfig,
    *,
    source_ab: str | None,
) -> None:
    text = annotation_text(
        ann,
        dataset,
        image,
        config.text or "",
        source_ab=source_ab,
    )
    if not text:
        return

    bbox = ann.get("bbox") or [0, 0, 0, 0]
    x, y, w, h = [float(value) for value in bbox]
    text_box = draw.textbbox((0, 0), text, font=font)
    text_width = text_box[2] - text_box[0]
    text_height = text_box[3] - text_box[1]

    pad_x = 3
    pad_y = 2
    background_width = text_width + pad_x * 2
    background_height = text_height + pad_y * 2
    vertical, horizontal, placement = config.style.text_align.split("-")

    if placement == "inside":
        if vertical == "bottom":
            text_y = y + h - background_height - 2
        else:
            text_y = y + 2
    elif vertical == "bottom":
        text_y = y + h + 2
    else:
        text_y = y - background_height - 2

    if horizontal == "right":
        text_x = x + w - background_width
    elif horizontal == "center":
        text_x = x + (w - background_width) / 2
    else:
        text_x = x

    if placement == "inside":
        if horizontal == "right":
            text_x -= 2
        elif horizontal == "left":
            text_x += 2

    text_x = max(0, min(int(round(text_x)), image_size[0] - background_width))
    text_y = max(0, min(int(round(text_y)), image_size[1] - background_height))

    background = (
        text_x,
        text_y,
        text_x + background_width,
        text_y + background_height,
    )
    draw.rectangle(background, fill=(0, 0, 0, 180))
    draw.text(
        (text_x + pad_x, text_y + pad_y),
        text,
        fill=(*color, 255),
        font=font,
    )


def annotation_text(
    ann: dict[str, Any],
    dataset: CocoDataset,
    image: dict[str, Any],
    pattern: str,
    *,
    source_ab: str | None = None,
) -> str:
    context = annotation_field_context(ann, dataset, image, source_ab=source_ab)
    try:
        return FieldFormatter(context).format(pattern)
    except Exception as e:
        raise ConfigError(
            f"Could not format text pattern for annotation {ann.get('id')}: {e}"
        ) from e


def render_output_path(
    output_pattern: str,
    image: dict[str, Any],
) -> Path:
    context = image_field_context(image)
    try:
        return Path(FieldFormatter(context).format(output_pattern))
    except Exception as e:
        raise ConfigError(f"Could not format output pattern {output_pattern!r}: {e}") from e


def image_field_context(image: dict[str, Any]) -> FieldContext:
    return FieldContext(
        image_standard_fields(image),
        [
            ("image fields", image),
            ("image.meta fields", get_meta(image)),
        ],
    )


def annotation_field_context(
    ann: dict[str, Any],
    dataset: CocoDataset,
    image: dict[str, Any],
    *,
    source_ab: str | None,
) -> FieldContext:
    standards = annotation_standard_fields(ann, dataset, image, source_ab=source_ab)
    return FieldContext(
        standards,
        [
            ("annotation fields", ann),
            ("annotation.meta fields", get_meta(ann)),
            ("image fields", image),
            ("image.meta fields", get_meta(image)),
        ],
    )


def image_standard_fields(image: dict[str, Any]) -> dict[str, Any]:
    file_name = str(image.get("file_name", ""))
    file_path = Path(file_name)
    suffix = file_path.suffix[1:] if file_path.suffix.startswith(".") else file_path.suffix
    return {
        "IMAGE_ID": image.get("id", ""),
        "FILE_NAME": file_name,
        "FILE_BASENAME": file_path.name,
        "FILE_STEM": file_path.stem,
        "FILE_SUFFIX": suffix,
        "WIDTH": image.get("width", ""),
        "HEIGHT": image.get("height", ""),
    }


def annotation_standard_fields(
    ann: dict[str, Any],
    dataset: CocoDataset,
    image: dict[str, Any],
    *,
    source_ab: str | None,
) -> dict[str, Any]:
    fields = image_standard_fields(image)
    category = category_info(ann, dataset)
    bbox = ann.get("bbox") if isinstance(ann.get("bbox"), list) else None
    bbox_values = bbox if bbox and len(bbox) == 4 else ["", "", "", ""]
    x, y, w, h = bbox_values
    ab = str(source_ab).upper() if source_ab else ""

    fields.update(
        {
            "ANNOTATION_ID": ann.get("id", ""),
            "ANN_ID": ann.get("id", ""),
            "IMAGE_ID": ann.get("image_id", image.get("id", "")),
            "CATEGORY_ID": ann.get("category_id", ""),
            "CATEGORY": category.get("name", ann.get("category_id", "")),
            "LABEL": category.get("name", ann.get("category_id", "")),
            "SUPERCATEGORY": category.get("supercategory", ""),
            "AREA": ann.get("area", ""),
            "ISCROWD": ann.get("iscrowd", ""),
            "BBOX_X": x,
            "BBOX_Y": y,
            "BBOX_W": w,
            "BBOX_H": h,
            "BBOX_XMIN": x,
            "BBOX_YMIN": y,
            "BBOX_XMAX": bbox_edge(x, w),
            "BBOX_YMAX": bbox_edge(y, h),
            "AB": ab,
            "SOURCE_AB": ab,
            "SOURCE": dataset.path.stem,
        }
    )
    return fields


def bbox_edge(start: Any, size: Any) -> Any:
    try:
        return float(start) + float(size)
    except (TypeError, ValueError):
        return ""


def get_meta(mapping: dict[str, Any]) -> dict[str, Any] | None:
    meta = mapping.get("meta")
    return meta if isinstance(meta, dict) else None


def lookup_mapping_case_insensitive(
    mapping: dict[str, Any] | None,
    field_name: str,
    source_name: str,
) -> Any:
    if not mapping:
        return MISSING_FIELD

    folded = field_name.casefold()
    matches = [key for key in mapping if str(key).casefold() == folded]
    if not matches:
        return MISSING_FIELD
    if len(matches) > 1:
        names = ", ".join(str(key) for key in matches)
        raise ConfigError(f"Ambiguous {source_name} for field {{{field_name}}}: {names}")
    return mapping[matches[0]]


def clean_format_value(value: Any) -> Any:
    if value is None:
        return MissingFieldValue()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, (str, int, float)):
        return value
    return str(value)


def category_info(ann: dict[str, Any], dataset: CocoDataset) -> dict[str, Any]:
    category_id = ann.get("category_id")
    if category_id is None:
        return {}
    try:
        return dataset.categories_by_id.get(int(category_id), {"name": str(category_id)})
    except (TypeError, ValueError):
        return {"name": str(category_id)}


def category_name(ann: dict[str, Any], dataset: CocoDataset) -> str:
    category = category_info(ann, dataset)
    return str(category.get("name", ann.get("category_id", "")))


def color_rgb(value: str) -> tuple[int, int, int]:
    try:
        rgb = ImageColor.getrgb(value)
    except ValueError as e:
        raise ConfigError(f"Invalid color {value!r}: {e}") from e
    if len(rgb) == 4:
        return rgb[:3]
    return rgb


def load_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def resolve_image_path(image: dict[str, Any], image_root: Path) -> Path:
    filename = str(image.get("file_name") or "")
    path = Path(filename)
    if not path.is_absolute():
        path = image_root / path
    if path.exists():
        return path
    raise ConfigError(f"Image file not found for {filename!r} under image_root {image_root}")


def save_rendered_image(image: Image.Image, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in {".jpg", ".jpeg"}:
        image.convert("RGB").save(out_path, subsampling=0)
    else:
        image.save(out_path)


def preview(values: Iterable[Any], limit: int = 5) -> str:
    items = list(values)
    shown = ", ".join(str(value) for value in items[:limit])
    if len(items) > limit:
        shown += f", ... ({len(items)} total)"
    return shown
