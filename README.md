# Coconut Crab

Installable COCO inspection and comparison tools.

## Commands

- `coco-inspect`: inspect one COCO JSON file.
- `coco-compare render`: render two COCO files over shared images.

## Layout

```text
coconut-crab/
├── example-data/
│   ├── coco_a.json
│   ├── coco_b.json
│   ├── coco_c.json
│   └── compare.example.toml
├── src/
│   └── coconut_crab/
│       ├── compare/
│       ├── inspect/
│       └── common.py
├── tests/
├── pyproject.toml
└── README.md
```

`data/` is for local inputs and generated outputs. `example-data/` contains
small fixtures for command examples and tests.

## Installation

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
coco-inspect example-data/coco_a.json
coco-inspect example-data/coco_a.json -o data/inspect/example-coco.csv
```

Column options only affect the default image summary table and `--sum`.

- `--tablefmt FORMAT` selects the `tabulate` output format. Default: `github`.
- `--no-dims` removes `width` and `height`.
- `--no-meta` removes extra image metadata columns.
- `--no-anno` removes all annotation-derived columns.
- `--no-anno-types` removes only the `bbox` and `masks` columns.
- `--no-cats` removes per-category count columns.

```bash
coco-inspect example-data/coco_a.json --tablefmt simple
coco-inspect example-data/coco_a.json --no-dims
coco-inspect example-data/coco_a.json --no-meta
coco-inspect example-data/coco_a.json --no-anno
coco-inspect example-data/coco_a.json --no-anno-types
coco-inspect example-data/coco_a.json --no-cats
```

Special views do not render the default image summary table. They are mutually
exclusive.

```bash
coco-inspect example-data/coco_a.json --sum
coco-inspect example-data/coco_a.json --sum images
coco-inspect example-data/coco_a.json --sum annotations bbox masks tooth
coco-inspect example-data/coco_a.json --info
coco-inspect example-data/coco_a.json --schema
coco-inspect example-data/coco_a.json --schema extras
coco-inspect example-data/coco_b.json --segfmt
coco-inspect example-data/coco_a.json --images
coco-inspect example-data/coco_a.json --list
coco-inspect example-data/coco_a.json --labels
coco-inspect example-data/coco_a.json --categories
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
Category filters match category ID or category name.

```bash
coco-inspect example-data/coco_a.json --include 1 example_002
coco-inspect example-data/coco_a.json --exclude example_001
coco-inspect example-data/coco_a.json --include-category tooth
coco-inspect example-data/coco_a.json --exclude-category other
```

## COCO Compare

`coco-compare render` maps image IDs between two COCO files using `image_key`
(`file_name` by default), then renders common images with both datasets'
annotations overlaid.

Render the bundled polygon-mask examples:

```bash
coco-compare render -c example-data/compare.example.toml
```

Equivalent explicit command:

```bash
coco-compare render \
  --coco-a example-data/coco_b.json \
  --coco-b example-data/coco_c.json \
  --name-a example-b \
  --name-b example-c \
  --image-root example-data \
  --output 'data/example-compare-render/{FFID}.jpg' \
  --mask-mode both \
  --text "{SOURCE}:{OBJ:02}.{CATEGORY}" \
  --provenance false \
  --clobber
```

Useful filters and rendering options:

```bash
coco-compare render -c example-data/compare.example.toml --ffid-include example_001
coco-compare render -c example-data/compare.example.toml --image-index 1 2
coco-compare render -c example-data/compare.example.toml --mask-mode fill --text "{CATEGORY} {OBJ:05}"
```

`{FFID}` in `--output` is derived from the A-side `ffid_field` (`file_name` by
default). `render-changed` and `render-diff` are reserved command stubs for
later changed-only and explicit-difference renderers.
