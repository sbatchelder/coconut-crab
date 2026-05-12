from __future__ import annotations

from pathlib import Path

from coconut_crab.compare import cli as combo_cli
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
