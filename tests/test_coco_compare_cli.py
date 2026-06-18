from __future__ import annotations

from pathlib import Path

from coconut_crab.compare import cli as combo_cli
from coconut_crab.compare.config import load_combo_toml, render_combo_config_from_values
from coconut_crab.compare.render import load_combo_side_config
from coconut_crab.render import cli as render_cli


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
            "-c",
            "examples/configs/render-combo.example.toml",
            "--output",
            str(output),
            "--color",
            "a",
            "bbox",
            "yellow",
            "--color",
            "b",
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
            "--coco-a",
            "examples/coco/coco_b.json",
            "--coco-b",
            "examples/coco/coco_c.json",
            "--image-root",
            "examples/coco",
            "--output",
            str(output),
            "--color",
            "a",
            "red",
            "--color",
            "b",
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
