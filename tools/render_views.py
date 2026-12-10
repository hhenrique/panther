#!/usr/bin/env python3
"""Render a .glb from chosen angles into one contact sheet, using headless Chromium.

A view is mode,azimuth,elevation,distance,x,y,z where x,y,z is the point to look at.
Modes: 0 full, 1 colour, 2 mesh, 3 wireframe, 4 normal map, 5 occlusion map, 6 UV checker.
Example: render_views.py ../panther_open.glb sheet.png 0,125,0,.45,.07,.36,0 2,320,-12,.4,0,.34,0
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from build_viewer import build

SIZE = 500
SCRIPT = """const V=%s,C=%d,R=%d,W=%d;
renderer.setPixelRatio(1);renderer.setSize(C*W,R*W);renderer.setScissorTest(true);camera.aspect=1;camera.updateProjectionMatrix();
V.forEach((q,k)=>{setMode(Object.keys(modes)[q[0]]);const a=q[1]*Math.PI/180,e=q[2]*Math.PI/180,d=q[3];
camera.position.set(q[4]+d*Math.sin(a)*Math.cos(e),q[5]+d*Math.sin(e),q[6]+d*Math.cos(a)*Math.cos(e));camera.lookAt(q[4],q[5],q[6]);
const x=k%%C*W,y=(R-1-Math.floor(k/C))*W;renderer.setViewport(x,y,W,W);renderer.setScissor(x,y,W,W);renderer.render(scene,camera)});
const u=document.createElement('pre');u.id='out';u.textContent=renderer.domElement.toDataURL('image/png');document.body.append(u);"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("glb", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("views", nargs="+")
    args = ap.parse_args()
    views = [[float(x) for x in v.split(",")] for v in args.views]
    if any(len(v) != 7 for v in views):
        ap.error("each view needs 7 numbers: mode,azimuth,elevation,distance,x,y,z")
    cols = min(4, len(views))
    rows = -(-len(views) // cols)
    page = build(args.glb, "render")
    start = page.index("renderer.setAnimationLoop(")
    page = (page[:start] + SCRIPT % (json.dumps(views), cols, rows, SIZE) + page[page.index("\n", start):])
    page = page.replace("antialias:true", "antialias:true,preserveDrawingBuffer:true")
    with tempfile.TemporaryDirectory() as tmp:
        html, png = Path(tmp, "page.html"), Path(tmp, "raw.png")
        html.write_text(page)
        subprocess.run(["node", str(Path(__file__).with_name("capture.mjs")), html.as_uri(), str(png)], check=True)
        sheet = Image.open(png).convert("RGB")
    draw = ImageDraw.Draw(sheet)
    for k, label in enumerate(args.views):
        draw.text((k % cols * SIZE + 6, k // cols * SIZE + 6), label, fill=(255, 0, 0))
    sheet.save(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
