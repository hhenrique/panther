# Panther scan

A 3D scan of Franz Marc's bronze sculpture *Der Panther* (1908), captured with Polycam, plus three repaired versions.

> **Franz Marc** (1880 München – 1916 Braquis, near Verdun)<br>
> *Der Panther* (*The Panther*), 1908<br>
> Bronze

[![The panther scan open in the viewer, showing the sculpture on its rebuilt marble base](docs/screenshot.png)](https://hhenrique.github.io/panther/)
**[Open the live viewer](https://hhenrique.github.io/panther/)**

## Versions

| Version | Model | Viewer | Triangles | Vertices |
|---|---|---|---|---|
| Original | `panther.glb` | `viewer.html` | 49,999 | 28,950 |
| Painted | `panther_fixed.glb` | `viewer_fixed.html` | 49,999 | 28,950 |
| Gap opened | `panther_open.glb` | `viewer_open.html` | 52,073 | 30,344 |
| Complete | `panther_complete.glb` | `index.html` | 43,192 | 26,229 |

**Use `panther_complete.glb`** unless you need the untouched scan.

- **Original:** the mesh and textures that Polycam's web viewer displays, packed into one file without re-encoding.
- **Painted:** same shape as the original. Only the colour texture was changed, to cover the pale patches.
- **Gap opened:** the painted version, with the false wall between the front leg and the belly cut out of the mesh.
- **Complete:** the gap-opened version on a rebuilt marble block, with the missing back edge of the bronze plate restored.

Each `.glb` contains everything it needs. The matching `*_gltf/` folder holds the same model as separate files: `poly.gltf`, `poly_geometry.bin` and `textures/`. Keep those files together, because `poly.gltf` refers to the others by name.

## Viewing

Open `index.html` (complete), `viewer_open.html` (gap opened), `viewer_fixed.html` (painted) or `viewer.html` (original) in a browser. The model is embedded in the page, but Three.js 0.170.0 loads from a CDN, so you need to be online.

Drag to orbit, scroll to zoom, right-drag to pan. The buttons show the full material, colour only, mesh only, wireframe, normal map, occlusion map and a UV checker.

In Blender, use File > Import > glTF 2.0. Only the complete version has stored normals. If one of the others looks faceted, right-click it and choose Shade Smooth.

## Textures

These three maps are 4096 × 4096 JPEGs. The names are Polycam's and are the same in every version.

| File in `textures/` | Map |
|---|---|
| `b53f1d8b52ba8a7115e7cf4f76f290ab.jpg` | Base colour |
| `88c7c956b02b923cfcee99da5afadabf.jpg` | Normal |
| `996b87d9707fd572a0691e980a6a062e.jpg` | Ambient occlusion |

The complete version also has `base_colour.jpg` (4096 × 2048), the colour of the rebuilt base. The base is a separate material in that file.

## Repairs

The scan had pale patches under the jaw and between the front leg and the belly. The camera never saw those areas, so Polycam filled them with invented surface and smeared grey colour.

1. **Colour (painted and gap-opened versions).** The patches were repainted by blending in the surrounding bronze, with fur detail sampled from the panther's flank.
2. **Leg gap (gap-opened and complete versions).** The white patch was outlined on both sides of the body. The volume between the outlines was cut away, and new inner walls join the two edges. The cut edge was smoothed, and the walls have their own area in all three textures.
3. **Base (complete version only).** The scan caught most of two sides of the marble block, part of a third and almost nothing of the fourth. A clean block was built at the measured size, and the captured stone was kept on it. Gaps were filled with veining from the same block. The ragged back edge of the bronze plate was replaced with a straight one, patterned on the plate's front edge. The piece of display surface under the block was removed.

The jaw was only repainted. Cutting and re-stitching it gave almost the same shape.

The complete version is a single closed solid with no open edges.

The scripts that made these repairs are in [`tools/`](tools/README.md).

## Known limits

- The repaired colour is a plausible guess, not recovered detail.
- The inner walls of the gap run straight from one side to the other. Their real shape is unknown.
- The gap's outline follows a crisp edge on the leg side. The lower belly side was smeared, so that curve is estimated.
- On the rebuilt block, the back and much of one short side are filled in, not captured. The veins there are not the real ones. The underside is invented.
- The original block may have worn corners or small irregularities that the clean one doesn't show.
- In every version except the complete one, much of the back of the base is missing and the mesh is open at its outer edge.
- Fine detail such as the fur is mostly in the textures, not the geometry.
