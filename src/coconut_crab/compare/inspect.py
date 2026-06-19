"""Non-rendering COCO comparison reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tabulate import tabulate

from ..render.engine import CocoDataset, load_coco
from .config import ConfigError, parse_iou_threshold
from .diff_engine import (
    CompareReport,
    ImageAnnotationDiff,
    annotation_category_name,
    category_names,
    compare_datasets,
)


def run_compare_inspect(
    *,
    coco_a: str | Path,
    coco_b: str | Path,
    iou_threshold: float = 1.0,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    output_format: str = "summary",
    output: str | Path | None = None,
) -> int:
    threshold = parse_iou_threshold(iou_threshold)
    dataset_a = load_coco(Path(coco_a))
    dataset_b = load_coco(Path(coco_b))
    report = compare_datasets(
        dataset_a,
        dataset_b,
        iou_threshold=threshold,
        include=include,
        exclude=exclude,
    )
    rendered = render_compare_report(report, output_format)
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(rendered)
    else:
        print(rendered)
    return 0


def render_compare_report(report: CompareReport, output_format: str) -> str:
    if output_format == "summary":
        return render_summary(report)
    if output_format == "json":
        return json.dumps(report_to_dict(report), indent=2)
    raise ConfigError("format must be one of: summary, json")


def render_summary(report: CompareReport) -> str:
    category_rows = [
        [category, values["matched"], values["a_only"], values["b_only"]]
        for category, values in sorted(by_category(report).items())
    ]
    image_rows = [
        [
            diff.pair.file_name,
            len(diff.matches),
            len(diff.annotations_a_only),
            len(diff.annotations_b_only),
        ]
        for diff in report.image_diffs
        if diff.matches or diff.annotations_a_only or diff.annotations_b_only
    ]
    lines = [
        "Images:",
        f"  common={len(report.common_images)}  "
        f"A-only={len(report.a_only_images)}  B-only={len(report.b_only_images)}",
        "",
        "Annotations:",
        f"  matched={report.matched_annotation_count}  "
        f"A-only={report.a_only_annotation_count}  "
        f"B-only={report.b_only_annotation_count}",
        "",
        "Categories:",
        f"  common={len(category_names(report.coco_a) & category_names(report.coco_b))}  "
        f"A-only={len(category_names(report.coco_a) - category_names(report.coco_b))}  "
        f"B-only={len(category_names(report.coco_b) - category_names(report.coco_a))}",
    ]
    if category_rows:
        lines.extend([
            "",
            "By category:",
            tabulate(
                category_rows,
                headers=["category", "matched", "A-only", "B-only"],
                tablefmt="github",
            ),
        ])
    if image_rows:
        lines.extend([
            "",
            "By image:",
            tabulate(
                image_rows,
                headers=["file_name", "matched", "A-only", "B-only"],
                tablefmt="github",
            ),
        ])

    return "\n".join(lines)


def report_to_dict(report: CompareReport) -> dict[str, Any]:
    return {
        "inputs": {
            "coco_a": str(report.coco_a.path),
            "coco_b": str(report.coco_b.path),
            "iou_threshold": report.iou_threshold,
        },
        "images": {
            "common": len(report.common_images),
            "a_only": [image_record(image) for image in report.a_only_images],
            "b_only": [image_record(image) for image in report.b_only_images],
        },
        "categories": {
            "common": sorted(category_names(report.coco_a) & category_names(report.coco_b)),
            "a_only": sorted(category_names(report.coco_a) - category_names(report.coco_b)),
            "b_only": sorted(category_names(report.coco_b) - category_names(report.coco_a)),
        },
        "annotations": {
            "matched": report.matched_annotation_count,
            "a_only": report.a_only_annotation_count,
            "b_only": report.b_only_annotation_count,
        },
        "by_category": [
            {"category": category, **values}
            for category, values in sorted(by_category(report).items())
        ],
        "by_image": [image_diff_record(diff, report.coco_a, report.coco_b)
                     for diff in report.image_diffs],
    }


def by_category(report: CompareReport) -> dict[str, dict[str, int]]:
    totals: dict[str, dict[str, int]] = {}

    def bucket(category: str) -> dict[str, int]:
        return totals.setdefault(
            category or "",
            {"matched": 0, "a_only": 0, "b_only": 0},
        )

    for diff in report.image_diffs:
        anns_a = report.coco_a.anns_by_image_id.get(int(diff.pair.image_a["id"]), [])
        for match in diff.matches:
            category = annotation_category_name(anns_a[match.index_a], report.coco_a)
            bucket(category)["matched"] += 1
        for ann in diff.annotations_a_only:
            bucket(annotation_category_name(ann, report.coco_a))["a_only"] += 1
        for ann in diff.annotations_b_only:
            bucket(annotation_category_name(ann, report.coco_b))["b_only"] += 1
    return totals


def image_diff_record(
    diff: ImageAnnotationDiff,
    coco_a: CocoDataset,
    coco_b: CocoDataset,
) -> dict[str, Any]:
    anns_a = coco_a.anns_by_image_id.get(int(diff.pair.image_a["id"]), [])
    anns_b = coco_b.anns_by_image_id.get(int(diff.pair.image_b["id"]), [])
    return {
        "file_name": diff.pair.file_name,
        "matched": [
            {
                "a": annotation_record(anns_a[match.index_a], coco_a),
                "b": annotation_record(anns_b[match.index_b], coco_b),
                "iou": match.iou,
            }
            for match in diff.matches
        ],
        "a_only": [annotation_record(ann, coco_a) for ann in diff.annotations_a_only],
        "b_only": [annotation_record(ann, coco_b) for ann in diff.annotations_b_only],
    }


def image_record(image: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": image.get("id"),
        "file_name": image.get("file_name"),
    }


def annotation_record(annotation: dict[str, Any], dataset: CocoDataset) -> dict[str, Any]:
    return {
        "id": annotation.get("id"),
        "image_id": annotation.get("image_id"),
        "category": annotation_category_name(annotation, dataset),
        "category_id": annotation.get("category_id"),
        "bbox": annotation.get("bbox"),
    }
