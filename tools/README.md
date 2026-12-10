# Repair tools

These scripts turn the original scan in `../panther_gltf/` into the three repaired versions, the packed `.glb` files and the HTML viewers.

They were written for this one scan. The search areas, the outline of the cut and the size of the base are fixed measurements, so they won't work on another model without changes.

## Rebuild everything

You need Python 3 and the packages in `requirements.txt`. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt
PYTHON=.venv/bin/python tools/build.sh
```

It takes about two minutes and writes to `build/`, leaving the existing files alone. To use another folder, pass it as an argument: `tools/build.sh /some/folder`. Don't commit `.venv/` or `build/`.

With the pinned package versions, the rebuilt files were byte-for-byte identical to the ones in this repository. Other versions may give slightly different textures, because JPEG encoding and rounding can change.

## Steps

`build.sh` runs these in order. Each script also runs by itself; use `--help` to see its arguments.

### 1. `repaint.py`: cover the pale patches

Changes the base colour texture only.

1. Finds vertices that are neutral grey instead of warm bronze, inside two boxes: under the jaw and around the leg gap.
2. Grows each patch slightly to cover its smeared edges.
3. Spreads the surrounding bronze colour smoothly across the patch.
4. Adds fur detail sampled from the flank, rearranged at random so it doesn't visibly repeat. The random seed is fixed, so results are repeatable.

### 2. `open_gap.py`: cut the gap open

Changes the mesh and adds texture for the new walls.

1. Projects a hand-traced outline of the white patch onto both sides of the body.
2. Joins the two outlines into a solid and subtracts it from the scan, using [Manifold](https://github.com/elalish/manifold). The scan's open outer edge is closed temporarily, because the subtraction needs a closed solid.
3. Places the new walls in an unused square of the texture.
4. Smooths the cut edge and the walls.
5. Colours the walls from the bronze at the rim, with the same fur detail.
6. Reports open edges and self-intersections. Expect 133 open edges, the same as the original scan, and 0 self-intersections.

To change the shape of the gap, edit the `NEAR_*` and `FAR_*` points at the top of the file. They are pixel positions in 500 × 500 renders of the **original** scan. To get those two images:

```sh
.venv/bin/python tools/render_views.py panther.glb outline.png 1,125,0,.45,.07,.36,0 1,320,-15,.4,0,.34,0
```

The near side is on the left. The far side is on the right, so subtract 500 from its x values.

### 3. `fix_base.py`: rebuild the base

Replaces the marble block and the back edge of the bronze plate.

1. Flattens each side of the block into a picture of the stone the scan captured, leaving out smeared areas. It prints how much of each side is real.
2. Fills the gaps with veining from the same block. The missing back uses the opposite side's veins turned upside down, so the two don't look identical.
3. Cuts away the old marble, the display surface and the ragged back edge of the plate.
4. Adds a clean block with slightly bevelled edges, and a new back strip for the plate that starts at the scan's own height.
5. Fuses everything into one closed solid, and stores normals so the block keeps its crisp edges.

The sizes are constants at the top of the file. The new parts have their own material and texture, so the scan's texture isn't touched.

### 4. `pack_glb.py`: make the `.glb` files

Packs a glTF folder into one file without re-encoding anything.

### 5. `build_viewer.py`: make the viewers

Embeds a `.glb` in `viewer.template.html`. Edit the template to change how the viewers look or work.

## Other files

- **`meshlib.py`**: shared code for loading the scan, finding the pale patches and mapping faces to texture pixels.
- **`render_views.py`**: renders a model from chosen angles into one image, for checking a change. Run it with `--help` for the view format. It needs Node 22 or later, Chromium and an internet connection. Set `CHROMIUM` if your browser binary isn't called `chromium`.
- **`capture.mjs`**: drives Chromium for `render_views.py`.
