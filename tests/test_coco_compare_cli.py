from __future__ import annotations

from pathlib import Path

from coconut_crab.compare import cli as combo_cli
from coconut_crab.compare.config import load_combo_toml, render_combo_config_from_values
from coconut_crab.compare.diff_engine import (
    ImagePair,
    diff_annotations_for_pair,
)
from coconut_crab.compare.render import (
    load_combo_side_config,
)
from coconut_crab.render import cli as render_cli
from coconut_crab.render.config import ConfigError, parse_style, parse_text_align
from coconut_crab.render.engine import CocoDataset, annotation_text


def test_render_example_config_creates_outputs(tmp_path: Path, capsys):
    output = tmp_path / "{file_stem}.png"

    code = render_cli.main(
        [
            "-c",
            "examples/configs/render-b.example.toml",
            "--output",
            str(output),
            "--clobber",
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert "Rendered 2 image(s); skipped 0 existing output(s)." in captured.out
    assert (tmp_path / "image1.png").is_file()
    assert (tmp_path / "image2.png").is_file()


def test_render_combo_example_config_creates_outputs(tmp_path: Path, capsys):
    output = tmp_path / "{file_stem}.png"

    code = combo_cli.main(
        [
            "render",
            "-c",
            "examples/configs/compare-render.example.toml",
            "--output",
            str(output),
            "--color-a",
            "bbox",
            "yellow",
            "--color-b",
            "mask",
            "0.4",
            "--clobber",
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert "Rendered 2 image(s); skipped 0 existing output(s)." in captured.out
    assert "Common: 2" in captured.out
    assert (tmp_path / "image1.png").is_file()
    assert (tmp_path / "image2.png").is_file()


def test_render_combo_direct_coco_args_create_outputs(tmp_path: Path, capsys):
    output = tmp_path / "{file_stem}.png"

    code = combo_cli.main(
        [
            "render",
            "--coco-a",
            "examples/coco/coco_b.json",
            "--coco-b",
            "examples/coco/coco_c.json",
            "--image-root",
            "examples/coco",
            "--output",
            str(output),
            "--color-a",
            "red",
            "--color-b",
            "cyan",
            "--clobber",
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert "Rendered 2 image(s); skipped 0 existing output(s)." in captured.out
    assert "Common: 2" in captured.out
    assert (tmp_path / "image1.png").is_file()
    assert (tmp_path / "image2.png").is_file()


def test_render_combo_direct_coco_args_require_image_root(capsys):
    code = combo_cli.main(
        [
            "render",
            "--coco-a",
            "examples/coco/coco_b.json",
            "--coco-b",
            "examples/coco/coco_c.json",
            "--output",
            "unused/{file_stem}.png",
        ]
    )
    captured = capsys.readouterr()

    assert code == 2
    assert "--image-root" in captured.err


def test_coco_compare_default_inspect_reports_differences(capsys):
    code = combo_cli.main(
        [
            "examples/coco/coco_b.json",
            "examples/coco/coco_c.json",
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert "Images:" in captured.out
    assert "Annotations:" in captured.out
    assert "matched=0" in captured.out
    assert "A-only=5" in captured.out
    assert "B-only=5" in captured.out


def test_coco_compare_inspect_json_output(tmp_path: Path, capsys):
    output = tmp_path / "compare.json"

    code = combo_cli.main(
        [
            "inspect",
            "examples/coco/coco_b.json",
            "examples/coco/coco_c.json",
            "--format",
            "json",
            "--output",
            str(output),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert captured.out == ""
    assert '"matched": 0' in output.read_text()
    assert '"a_only": 5' in output.read_text()


def test_render_combo_config_accepts_color_overrides(tmp_path: Path):
    config = tmp_path / "combo.toml"
    config.write_text(
        "\n".join(
            [
                'render_a = "examples/configs/render-b.example.toml"',
                'render_b = "examples/configs/render-c.example.toml"',
                'output = "examples/outputs/{FILE_STEM}.png"',
                "mask_enable = false",
                'color = [["a", "cyan"], ["b", "red"]]',
            ]
        )
    )

    values = load_combo_toml(config)

    assert values["color"] == [["a", "cyan"], ["b", "red"]]
    assert values["mask_enable"] is False


def test_render_combo_style_sections_force_side_colors():
    config = render_combo_config_from_values(
        {
            "render_a": "examples/configs/render-b.example.toml",
            "render_b": "examples/configs/render-c.example.toml",
            "output": "examples/outputs/{FILE_STEM}.png",
            "style-a": {"bbox": "cyan", "mask": "cyan"},
            "style-b": {"bbox": "red", "mask": "red"},
        }
    )

    render_a = load_combo_side_config(config, side="a")
    render_b = load_combo_side_config(config, side="b")

    assert render_a.style.color_for("tooth", "bbox") == "cyan"
    assert render_a.style.color_for("tooth", "mask") == "cyan"
    assert render_b.style.color_for("tooth", "bbox") == "red"
    assert render_b.style.color_for("tooth", "mask") == "red"


def test_render_combo_top_level_text_overrides_both_sides():
    config = render_combo_config_from_values(
        {
            "render_a": "examples/configs/render-b.example.toml",
            "render_b": "examples/configs/render-c.example.toml",
            "output": "examples/outputs/{FILE_STEM}.png",
            "text": "{CATEGORY}:{OBJ_ID:03}",
        }
    )

    render_a = load_combo_side_config(config, side="a")
    render_b = load_combo_side_config(config, side="b")

    assert render_a.text == "{CATEGORY}:{OBJ_ID:03}"
    assert render_b.text == "{CATEGORY}:{OBJ_ID:03}"


def test_render_combo_top_level_text_accepts_ab_field():
    config = render_combo_config_from_values(
        {
            "render_a": "examples/configs/render-b.example.toml",
            "render_b": "examples/configs/render-c.example.toml",
            "output": "examples/outputs/{FILE_STEM}.png",
            "text": "{AB}:{CATEGORY}",
        }
    )

    render_a = load_combo_side_config(config, side="a")
    render_b = load_combo_side_config(config, side="b")

    assert render_a.text == "{AB}:{CATEGORY}"
    assert render_b.text == "{AB}:{CATEGORY}"


def test_annotation_text_ab_field_formats_combo_side():
    image = {"id": 1, "file_name": "image.png", "width": 100, "height": 100}
    annotation = {"id": 1, "image_id": 1, "category_id": 1, "bbox": [0, 0, 10, 10]}
    dataset = _combo_dataset("a.json", image, [annotation])

    assert annotation_text(
        annotation,
        dataset,
        image,
        "{AB}:{SOURCE_AB}:{CATEGORY}",
        source_ab="a",
    ) == "A:A:tooth"


def test_render_combo_config_accepts_diff_only_options():
    config = render_combo_config_from_values(
        {
            "render_a": "examples/configs/render-b.example.toml",
            "render_b": "examples/configs/render-c.example.toml",
            "output": "examples/outputs/{FILE_STEM}.png",
            "mask_enable": False,
            "diff_only": True,
            "diff_iou_threshold": 0.75,
        }
    )

    assert config.diff_only is True
    assert config.diff_iou_threshold == 0.75


def test_render_combo_diff_only_uses_category_aware_bbox_matching():
    image_a = {"id": 1, "file_name": "image.png", "width": 100, "height": 100}
    image_b = {"id": 2, "file_name": "image.png", "width": 100, "height": 100}
    coco_a = _combo_dataset(
        "a.json",
        image_a,
        [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [0, 0, 10, 10]},
            {"id": 2, "image_id": 1, "category_id": 1, "bbox": [20, 20, 10, 10]},
            {"id": 3, "image_id": 1, "category_id": 2, "bbox": [50, 50, 10, 10]},
        ],
    )
    coco_b = _combo_dataset(
        "b.json",
        image_b,
        [
            {"id": 4, "image_id": 2, "category_id": 1, "bbox": [0, 0, 10, 10]},
            {"id": 5, "image_id": 2, "category_id": 2, "bbox": [20, 20, 10, 10]},
            {"id": 6, "image_id": 2, "category_id": 2, "bbox": [70, 70, 10, 10]},
        ],
    )
    config = render_combo_config_from_values(
        {
            "render_a": "examples/configs/render-b.example.toml",
            "render_b": "examples/configs/render-c.example.toml",
            "output": "examples/outputs/{FILE_STEM}.png",
            "mask_enable": False,
            "diff_only": True,
        }
    )

    diff = diff_annotations_for_pair(
        ImagePair("image.png", image_a=image_a, image_b=image_b),
        coco_a,
        coco_b,
        iou_threshold=config.diff_iou_threshold,
    )

    assert [ann["id"] for ann in diff.annotations_a_only] == [2, 3]
    assert [ann["id"] for ann in diff.annotations_b_only] == [5, 6]


def test_render_combo_diff_only_rejects_enabled_masks(tmp_path: Path, capsys):
    config = tmp_path / "combo.toml"
    config.write_text(
        "\n".join(
            [
                'render_a = "examples/configs/render-b.example.toml"',
                'render_b = "examples/configs/render-c.example.toml"',
                'output = "examples/outputs/{FILE_STEM}.png"',
            ]
        )
    )

    code = combo_cli.main(
        [
            "render",
            "-c",
            str(config),
            "--diff-only",
            "--dry-run",
        ]
    )
    captured = capsys.readouterr()

    assert code == 2
    assert "mask comparison is not implemented" in captured.err


def test_text_align_parser_normalizes_partial_and_reordered_values():
    assert parse_text_align(None) == "top-left-outside"
    assert parse_text_align("inside") == "top-left-inside"
    assert parse_text_align("right-bottom") == "bottom-right-outside"
    assert parse_text_align("center inside bottom") == "bottom-center-inside"


def test_text_align_parser_rejects_conflicting_keywords():
    try:
        parse_text_align("top-bottom")
    except ConfigError as e:
        assert "top and bottom" in str(e)
    else:
        raise AssertionError("expected ConfigError")


def test_text_location_remains_supported_as_compatibility_alias():
    assert parse_style({"text_location": "bottom"}).text_align == "bottom-left-outside"


def _combo_dataset(
    name: str,
    image: dict,
    annotations: list[dict],
) -> CocoDataset:
    categories = [
        {"id": 1, "name": "tooth"},
        {"id": 2, "name": "denticle"},
    ]
    return CocoDataset(
        path=Path(name),
        raw={"images": [image], "annotations": annotations, "categories": categories},
        images=[image],
        images_by_id={int(image["id"]): image},
        images_by_file_name={str(image["file_name"]): image},
        anns_by_image_id={int(image["id"]): annotations},
        categories_by_id={category["id"]: category for category in categories},
    )
