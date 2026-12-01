# Coconut Crab

Installable COCO inspection and comparison tools.

## Commands

- `coco-inspect`: inspect one COCO JSON file.
- `coco-render`: render one COCO file over its images.
- `coco-compare`: compare two COCO files, or render paired differences.

## Layout

```text
coconut-crab/
├── examples/
│   ├── configs/
│   │   ├── render-a.example.toml
│   │   ├── render-b.example.toml
│   │   ├── render-c.example.toml
│   │   └── compare-render.example.toml
│   ├── coco/
│   │   ├── coco_a.json
│   │   ├── coco_b.json
│   │   ├── coco_c.json
│   │   └── images/
│   │       ├── image1.png
│   │       └── image2.png
│   └── outputs/
│       ├── coco-render/
│       └── coco-compare-render/
├── src/
│   └── coconut_crab/
│       ├── compare/
│       ├── inspect/
│       ├── render/
│       └── common.py
├── tests/
├── pyproject.toml
└── README.md
```

`data/` is for local inputs and generated outputs. `examples/` contains
small fixtures for command examples and tests.

## Installation

### Nix / NixOS

A `flake.nix` is provided. Enter the dev shell with:

```bash
nix develop
```

This pins Python 3.11, provides the system libraries needed by compiled
packages (pycocotools, Pillow), creates `.venv`, and runs
`pip install -e '.[dev]'` automatically on first entry. Subsequent shell
entries skip the install and activate the existing venv in under a second.

### Manual (virtualenv)

From this directory:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

To install these tools into another project virtualenv, such as
`labelstudio-cycle-ff`:

```bash
../labelstudio-cycle-ff/.venv/bin/pip install -e .
```

## COCO Inspect

`coco-inspect` reads one COCO JSON file and prints a tabulated image summary
with annotation totals, bbox/mask availability, and one count column per
category.

```bash
coco-inspect examples/coco/coco_a.json
coco-inspect examples/coco/coco_a.json -o data/inspect/example-coco.csv
```

Column options only affect the default image summary table and `--sum`.

- `--tablefmt FORMAT` selects the `tabulate` output format. Default: `github`.
- `--no-dims` removes `width` and `height`.
- `--no-meta` removes extra image metadata columns.
- `--no-anno` removes all annotation-derived columns.
- `--no-anno-types` removes only the `bbox` and `masks` columns.
- `--no-cats` removes per-category count columns.

```bash
coco-inspect examples/coco/coco_a.json --tablefmt simple
coco-inspect examples/coco/coco_a.json --no-dims
coco-inspect examples/coco/coco_a.json --no-meta
coco-inspect examples/coco/coco_a.json --no-anno
coco-inspect examples/coco/coco_a.json --no-anno-types
coco-inspect examples/coco/coco_a.json --no-cats
```

Special views do not render the default image summary table. They are mutually
exclusive.

```bash
coco-inspect examples/coco/coco_a.json --sum
coco-inspect examples/coco/coco_a.json --sum images
coco-inspect examples/coco/coco_a.json --sum annotations bbox masks tooth
coco-inspect examples/coco/coco_a.json --info
coco-inspect examples/coco/coco_a.json --schema
coco-inspect examples/coco/coco_a.json --schema extras
coco-inspect examples/coco/coco_b.json --segfmt
coco-inspect examples/coco/coco_a.json --images
coco-inspect examples/coco/coco_a.json --list
coco-inspect examples/coco/coco_a.json --labels
coco-inspect examples/coco/coco_a.json --categories
```

`--sum` prints a transposed field/value table for terminal output, with image
count shown as `images`. If `--sum` is written to a `.csv` file, it stays as a
single wide summary row. If one field is provided after `--sum`, only the raw
numeric value is printed. If multiple fields are provided, they are rendered as
a `field` / `value` table. Supported fields are `images`, `annotations`, `bbox`,
`masks`, category IDs and category names.

`--info` prints the top-level COCO `info` object as a key/value table, flattening
nested fields with dot notation.

`--schema` prints the observed COCO key structure. Keys in `images`,
`annotations`, `categories`, and `licenses` are counted across their parent
lists; if a key is not present in every record, its count is shown.

`--schema extras` shows only keys outside the built-in COCO standard-key lists.

`--segfmt` reports the segmentation format used by selected annotations:
`polygon`, `rle`, or `rle-compressed`. If no selected annotations have masks, it
prints `None`. If multiple segmentation formats are present, it prints a JSON
object with counts for each format. Image and category filters are applied
before computing this value.

`--images` and `--list` are aliases. They print selected images as
`{image_id:02}: {filename}`, one per line, with no header.

`--labels` and `--categories` are aliases. They print selected categories as
`{category_id:02}: {label}`, one per line, with no header. Category filters can
be used to narrow the list.

Image filters match COCO image ID, `file_name`, basename, or filename stem.

`invert_mask = true` fills everything *except* the segmentation. With
`invert_mask_scope = "image"` (the default) that is the whole image. With
`"bbox"` it is only the annotation's bbox, which tints the area around an
object without recolouring the object itself (CLI: `--invert-mask-scope bbox`).
Category filters match category ID or category name.

```bash
coco-inspect examples/coco/coco_a.json --include 1 image1
coco-inspect examples/coco/coco_a.json --exclude image2
coco-inspect examples/coco/coco_a.json --include-category tooth
coco-inspect examples/coco/coco_a.json --exclude-category other
```

## COCO Render

`coco-render` renders one COCO file. It matches images by standard `file_name`,
loads images from `image_root`, and writes one rendered image per selected COCO
image.

```bash
coco-render -c examples/configs/render-b.example.toml
coco-render -c examples/configs/render-b.example.toml --coco-file examples/coco/coco_c.json
coco-render examples/coco/coco_a.json --image-root examples/coco -o 'data/render/{FILE_STEM}.png'
```

Image filters match COCO image ID, `file_name`, basename, or filename stem.

```toml
coco_file = "examples/coco/coco_b.json"
image_root = "examples/coco"
output = "examples/outputs/coco-render/{FILE_STEM}.b.png"
bbox_enable = true
mask_enable = true
invert_mask = false
invert_mask_scope = "image"
text = "{CATEGORY}:{OBJ_ID}"
clobber = true
dry_run = false

[style]
default = "#00b4d8"
bbox = "#0077b6"
mask = "#48cae4"
opacity = 0.32
line_weight = 3
text_size = 13
text_align = "top-left-outside"
tooth = "#f8961e"
mask_denticle = "#80ed99"
bbox_other = "#9d4edd"
```

Style fields are case-insensitive. `LABEL` overrides default bbox and mask
colors for that category. `bbox_LABEL` overrides bbox color only, and
`mask_LABEL` overrides mask color only. `opacity` is global and affects masks
only. `text_align` combines one vertical keyword (`top` or `bottom`), one
horizontal keyword (`left`, `right`, or `center`), and one placement keyword
(`outside` or `inside`). Omitted keywords default to `top-left-outside`, and
the final text box is clamped inside the image.

Output pattern standard fields:

```text
IMAGE_ID, FILE_NAME, FILE_BASENAME, FILE_STEM, FILE_SUFFIX, WIDTH, HEIGHT
```

Text pattern standard fields:

```text
ANNOTATION_ID, ANN_ID, IMAGE_ID, CATEGORY_ID, CATEGORY, LABEL, SUPERCATEGORY,
AREA, ISCROWD, BBOX_X, BBOX_Y, BBOX_W, BBOX_H, BBOX_XMIN, BBOX_YMIN,
BBOX_XMAX, BBOX_YMAX, FILE_NAME, FILE_BASENAME, FILE_STEM, FILE_SUFFIX, WIDTH,
HEIGHT, AB, SOURCE_AB, SOURCE
```

Fields are written as `{FIELD}` and are case-insensitive. If a field does not
match a standard field, output patterns look in the image object and then
`image.meta`. Text patterns look in the annotation object, `annotation.meta`,
the image object, and `image.meta`, in that order. Ambiguous field names that
differ only by case raise an error.

## COCO Compare

`coco-compare` compares two COCO files. The default subcommand is `inspect`,
which prints a non-rendering difference report. Images are matched by
`file_name`; annotations inside common images are matched one-to-one by
same-category bbox IoU. The default IoU threshold is `1.0`.

```bash
coco-compare examples/coco/coco_b.json examples/coco/coco_c.json
coco-compare inspect examples/coco/coco_b.json examples/coco/coco_c.json --format json
coco-compare inspect \
  --coco-a examples/coco/coco_b.json \
  --coco-b examples/coco/coco_c.json \
  --include image1
```

The summary report includes image counts, annotation counts, category counts,
and by-image / by-category matched, A-only, and B-only totals. JSON output
also includes matched and unmatched annotation records. 

`coco-compare render` renders two COCO files together. The usual mode
configures each side with a normal render TOML; compare rendering ignores the
side `output` values and requires its own `-o/--output` pattern. The two render
TOMLs must use the same `image_root`.

For quick visual comparisons, direct render mode skips side render TOMLs and
uses default render styling:

```bash
coco-compare render \
  --coco-a examples/coco/coco_b.json \
  --coco-b examples/coco/coco_c.json \
  --image-root examples/coco \
  -o 'examples/outputs/coco-compare-render/{FILE_STEM}.png' \
  --color-a cyan \
  --color-b red \
  --clobber
```

Compare render output fields use the shared standard image fields; nonstandard
image fields may come from either side, but conflicting values raise an error.

```bash
coco-compare render -c examples/configs/compare-render.example.toml

coco-compare render \
  --render-a examples/configs/render-b.example.toml \
  --render-b examples/configs/render-c.example.toml \
  --coco-a examples/coco/coco_b.json \
  --coco-b examples/coco/coco_c.json \
  -o 'examples/outputs/coco-compare-render/{FILE_STEM}.png' \
  --color-a bbox cyan \
  --color-b mask 0.45 \
  --clobber

coco-compare render \
  -c examples/configs/compare-render.example.toml \
  --diff-only \
  --diff-iou-threshold 1.0
```

`--color-a COLOR` and `--color-b COLOR` force all bbox and mask colors for that
side. `--color-a bbox COLOR` forces only side A bbox colors, and
`--color-b mask COLOR` forces only side B mask colors, unless `COLOR` is a float
from 0 to 1, in which case it sets mask opacity.

Compare render TOML can also override side render behavior after each side
render config is loaded:

```toml
render_a = "examples/configs/render-b.example.toml"
render_b = "examples/configs/render-c.example.toml"
coco_a = "examples/coco/coco_b.json"
coco_b = "examples/coco/coco_c.json"
output = "examples/outputs/coco-compare-render/{FILE_STEM}.png"
mask_enable = false
text = "{CATEGORY}:{OBJ_ID}"
diff_only = true
diff_iou_threshold = 1.0
clobber = true

[style-a]
bbox = "cyan"
text_align = "top-left-outside"

[style-b]
bbox = "red"
text_align = "bottom-left-outside"
```

Top-level compare render `bbox_enable`, `mask_enable`, `invert_mask`, `text`,
`diff_only`, and `diff_iou_threshold`
override those fields for both sides. `[style-a]` and `[style-b]` support the
same style keys as `[style]` in single-render configs. In compare render style
sections, `bbox = ...` and `mask = ...` force all bbox/mask colors for that side,
overriding label-specific colors from the side render TOML.

With `diff_only = true` or `--diff-only`, compare render draws only
annotations that do not have a same-category bbox IoU match on the other side.
Matching is one-to-one and category-aware. The default `diff_iou_threshold` is
`1.0`. Mask-aware diffing is not implemented yet; use `mask_enable = false`
with diff-only rendering.
