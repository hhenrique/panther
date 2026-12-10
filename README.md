# Panther scan

A 3D scan of Franz Marc's bronze sculpture *Der Panther* (1908), captured with Polycam, plus two repaired versions.

> **Franz Marc** (1880 München – 1916 Braquis, near Verdun)<br>
> *Der Panther* (*The Panther*), 1908<br>
> Bronze

[![The panther scan open in the viewer, showing the gap behind the front leg](docs/screenshot.png)](https://hhenrique.github.io/panther/)
**[Open the live viewer](https://hhenrique.github.io/panther/)**

## Versions

| Version | Model | Viewer | Triangles | Vertices |
|---|---|---|---|---|
| Original | `panther.glb` | `viewer.html` | 49,999 | 28,950 |
| Painted | `panther_fixed.glb` | `viewer_fixed.html` | 49,999 | 28,950 |
| Gap opened | `panther_open.glb` | `index.html` | 52,073 | 30,344 |

**Use `panther_open.glb`** unless you need the untouched scan.

- **Original:** the mesh and textures that Polycam's web viewer displays, packed into one file without re-encoding.
- **Painted:** same shape as the original. Only the colour texture was changed, to cover the pale patches.
- **Gap opened:** the painted version, with the false wall between the front leg and the belly cut out of the mesh.

Each `.glb` contains everything it needs. The matching `*_gltf/` folder holds the same model as separate files: `poly.gltf`, `poly_geometry.bin` and `textures/`. Keep those files together, because `poly.gltf` refers to the others by name.

## Viewing

Open `index.html` (gap opened), `viewer.html` (original) or `viewer_fixed.html` (painted) in a browser. The model is embedded in the page, but Three.js 0.170.0 loads from a CDN, so you need to be online.

Drag to orbit, scroll to zoom, right-drag to pan. The buttons show the full material, colour only, mesh only, wireframe, normal map, occlusion map and a UV checker.

In Blender, use File > Import > glTF 2.0. The files have no stored normals, so if the model looks faceted, right-click it and choose Shade Smooth.

## Textures

All three maps are 4096 × 4096 JPEGs. The names are Polycam's and are the same in every version.

| File in `textures/` | Map |
|---|---|
| `b53f1d8b52ba8a7115e7cf4f76f290ab.jpg` | Base colour |
| `88c7c956b02b923cfcee99da5afadabf.jpg` | Normal |
| `996b87d9707fd572a0691e980a6a062e.jpg` | Ambient occlusion |

## Repairs

The scan had pale patches under the jaw and between the front leg and the belly. The camera never saw those areas, so Polycam filled them with invented surface and smeared grey colour.

1. **Colour (painted and gap-opened versions).** The patches were repainted by blending in the surrounding bronze, with fur detail sampled from the panther's flank.
2. **Mesh (gap-opened version only).** The white patch was outlined on both sides of the body. The volume between the outlines was cut away, and new inner walls join the two edges. The cut edge was smoothed, and the walls have their own area in all three textures.

The jaw was only repainted. Cutting and re-stitching it gave almost the same shape.

After the cut, the model was still a single piece, with no new open edges and no self-intersections in the changed area.

The scripts that made these repairs are in [`tools/`](tools/README.md).

## Known limits

- The repaired colour is a plausible guess, not recovered detail.
- The inner walls of the gap run straight from one side to the other. Their real shape is unknown.
- The gap's outline follows a crisp edge on the leg side. The lower belly side was smeared, so that curve is estimated.
- Much of the back of the marble base is missing because it wasn't captured.
- The mesh is open at the scan's outer edge, so it needs closing before 3D printing.
- Fine detail such as the fur is mostly in the textures, not the geometry.
