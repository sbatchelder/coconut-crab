from __future__ import annotations

from pathlib import Path

from coconut_crab.compare import cli


def test_render_example_config_creates_outputs(tmp_path: Path, capsys):
    output = tmp_path / "{FFID}.jpg"

    code = cli.main(
        [
            "render",
            "-c",
            "example-data/compare.example.toml",
            "--output",
            str(output),
            "--provenance",
            "false",
            "--clobber",
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert "Rendered 2 image(s); skipped 0 existing output(s)." in captured.out
    assert (tmp_path / "example_001.jpg").is_file()
    assert (tmp_path / "example_002.jpg").is_file()
