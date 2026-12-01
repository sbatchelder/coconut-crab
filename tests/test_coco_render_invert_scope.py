from pathlib import Path

import pytest
from PIL import Image

from coconut_crab.render.config import ConfigError, load_render_config, parse_invert_mask_scope
from coconut_crab.render.engine import draw_annotation_mask


def _config(tmp_path: Path, **values):
    lines = [f'coco_file = "{tmp_path / "c.json"}"', 'output = "out/{FILE_STEM}.png"',
             "[style]", "opacity = 1.0"]
    for k, v in values.items():
        lines.insert(2, f"{k} = {v!r}".replace("'", '"').replace("True", "true"))
    path = tmp_path / "render.toml"
    path.write_text("\n".join(lines))
    return load_render_config(path)


ANN = {"bbox": [2, 2, 6, 6], "segmentation": [[4, 4, 6, 4, 6, 6, 4, 6]]}


def _render(config):
    image = Image.new("RGBA", (12, 12), (0, 0, 0, 255))
    draw_annotation_mask(image, ANN, (255, 0, 0), config)
    return image


def test_invert_scope_image_tints_whole_image(tmp_path):
    img = _render(_config(tmp_path, invert_mask=True))
    assert img.getpixel((0, 0))[0] == 255       # outside bbox is tinted
    assert img.getpixel((5, 5))[0] == 0         # object untouched


def test_invert_scope_bbox_tints_only_inside_bbox(tmp_path):
    img = _render(_config(tmp_path, invert_mask=True, invert_mask_scope="bbox"))
    assert img.getpixel((0, 0))[0] == 0         # outside bbox untouched
    assert img.getpixel((2, 2))[0] == 255       # bbox corner, outside object: tinted
    assert img.getpixel((5, 5))[0] == 0         # object untouched


def test_invert_scope_values():
    assert parse_invert_mask_scope(None) == "image"
    assert parse_invert_mask_scope("BBox") == "bbox"
    with pytest.raises(ConfigError):
        parse_invert_mask_scope("polygon")
