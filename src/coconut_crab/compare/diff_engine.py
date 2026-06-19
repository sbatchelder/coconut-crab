"""Shared COCO comparison logic."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..render.config import ConfigError
from ..render.engine import CocoDataset


@dataclass(frozen=True)
class ImagePair:
    file_name: str
    image_a: dict[str, Any]
    image_b: dict[str, Any]


@dataclass(frozen=True)
class AnnotationMatch:
    index_a: int
    index_b: int
    iou: float


@dataclass(frozen=True)
class DiffAnnotations:
    annotations_a: list[dict[str, Any]]
    annotations_b: list[dict[str, Any]]
    matches: list[AnnotationMatch]


@dataclass(frozen=True)
class ImageAnnotationDiff:
    pair: ImagePair
    matches: list[AnnotationMatch]
    annotations_a_only: list[dict[str, Any]]
    annotations_b_only: list[dict[str, Any]]


@dataclass(frozen=True)
class CompareReport:
    coco_a: CocoDataset
    coco_b: CocoDataset
    iou_threshold: float
    common_images: list[ImagePair]
    a_only_images: list[dict[str, Any]]
    b_only_images: list[dict[str, Any]]
    image_diffs: list[ImageAnnotationDiff]

    @property
    def matched_annotation_count(self) -> int:
        return sum(len(diff.matches) for diff in self.image_diffs)

    @property
    def a_only_annotation_count(self) -> int:
        return sum(len(diff.annotations_a_only) for diff in self.image_diffs)

    @property
    def b_only_annotation_count(self) -> int:
        return sum(len(diff.annotations_b_only) for diff in self.image_diffs)


def compare_datasets(
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    *,
    iou_threshold: float,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
) -> CompareReport:
    selected_file_names = select_compare_file_names(coco_a, coco_b, include, exclude)
    common_file_names = sorted(
        name
        for name in selected_file_names
        if name in coco_a.images_by_file_name and name in coco_b.images_by_file_name
    )
    common_images = [
        ImagePair(
            file_name=name,
            image_a=coco_a.images_by_file_name[name],
            image_b=coco_b.images_by_file_name[name],
        )
        for name in common_file_names
    ]
    image_diffs = [
        diff_annotations_for_pair(pair, coco_a, coco_b, iou_threshold=iou_threshold)
        for pair in common_images
    ]
    return CompareReport(
        coco_a=coco_a,
        coco_b=coco_b,
        iou_threshold=iou_threshold,
        common_images=common_images,
        a_only_images=[
            coco_a.images_by_file_name[name]
            for name in sorted(selected_file_names)
            if name in coco_a.images_by_file_name and name not in coco_b.images_by_file_name
        ],
        b_only_images=[
            coco_b.images_by_file_name[name]
            for name in sorted(selected_file_names)
            if name in coco_b.images_by_file_name and name not in coco_a.images_by_file_name
        ],
        image_diffs=image_diffs,
    )


def select_compare_file_names(
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    include: list[str] | None,
    exclude: list[str] | None,
) -> set[str]:
    all_file_names = set(coco_a.images_by_file_name) | set(coco_b.images_by_file_name)
    if include:
        missing = [
            term
            for term in include
            if not any(term in image_identifiers_for_file_name(name, coco_a, coco_b)
                       for name in all_file_names)
        ]
        if missing:
            raise ConfigError(
                f"include value(s) did not match any images: {', '.join(missing)}"
            )

    include_set = set(include or [])
    exclude_set = set(exclude or [])
    selected: set[str] = set()
    for file_name in all_file_names:
        identifiers = image_identifiers_for_file_name(file_name, coco_a, coco_b)
        if include_set and identifiers.isdisjoint(include_set):
            continue
        if exclude_set and not identifiers.isdisjoint(exclude_set):
            continue
        selected.add(file_name)
    return selected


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
    identifiers = image_identifiers(pair.file_name, pair.image_a)
    if str(pair.image_a["id"]) == str(pair.image_b["id"]):
        identifiers.add(str(pair.image_a["id"]))
    return identifiers


def image_identifiers_for_file_name(
    file_name: str,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
) -> set[str]:
    identifiers = image_identifiers(file_name, None)
    for dataset in (coco_a, coco_b):
        image = dataset.images_by_file_name.get(file_name)
        if image is not None:
            identifiers.update(image_identifiers(file_name, image))
    return identifiers


def image_identifiers(file_name: str, image: dict[str, Any] | None) -> set[str]:
    path = Path(file_name)
    identifiers = {file_name, path.name, path.stem}
    if image is not None and image.get("id") is not None:
        identifiers.add(str(image["id"]))
    return identifiers


def diff_annotations_for_pair(
    pair: ImagePair,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    *,
    iou_threshold: float,
) -> ImageAnnotationDiff:
    anns_a = coco_a.anns_by_image_id.get(int(pair.image_a["id"]), [])
    anns_b = coco_b.anns_by_image_id.get(int(pair.image_b["id"]), [])
    matched_a, matched_b, matches = matched_annotation_indexes(
        anns_a,
        anns_b,
        coco_a,
        coco_b,
        iou_threshold=iou_threshold,
    )
    return ImageAnnotationDiff(
        pair=pair,
        matches=matches,
        annotations_a_only=[ann for i, ann in enumerate(anns_a) if i not in matched_a],
        annotations_b_only=[ann for i, ann in enumerate(anns_b) if i not in matched_b],
    )


def diff_annotations_for_render(
    pair: ImagePair,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    *,
    iou_threshold: float,
) -> DiffAnnotations:
    diff = diff_annotations_for_pair(
        pair, coco_a, coco_b, iou_threshold=iou_threshold)
    return DiffAnnotations(
        annotations_a=diff.annotations_a_only,
        annotations_b=diff.annotations_b_only,
        matches=diff.matches,
    )


def matched_annotation_indexes(
    anns_a: list[dict[str, Any]],
    anns_b: list[dict[str, Any]],
    coco_a: CocoDataset,
    coco_b: CocoDataset,
    *,
    iou_threshold: float,
) -> tuple[set[int], set[int], list[AnnotationMatch]]:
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
    matches: list[AnnotationMatch] = []
    for iou, index_a, index_b in candidates:
        if index_a in matched_a or index_b in matched_b:
            continue
        matched_a.add(index_a)
        matched_b.add(index_b)
        matches.append(AnnotationMatch(index_a=index_a, index_b=index_b, iou=iou))
    return matched_a, matched_b, matches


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


def annotation_category_name(
    annotation: dict[str, Any],
    dataset: CocoDataset,
) -> str:
    category_id = annotation.get("category_id")
    if category_id is None:
        return ""
    category = dataset.categories_by_id.get(int(category_id))
    if category and category.get("name") is not None:
        return str(category["name"])
    return str(category_id)


def category_names(dataset: CocoDataset) -> set[str]:
    return {
        str(category.get("name", category_id))
        for category_id, category in dataset.categories_by_id.items()
    }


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
