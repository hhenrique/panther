#!/usr/bin/env python3
"""Embed a .glb in the viewer template to make a single HTML page."""
import argparse
import base64
import html
from pathlib import Path

TEMPLATE = Path(__file__).with_name("viewer.template.html")


def build(glb, title):
    page = TEMPLATE.read_text().replace("__TITLE__", html.escape(title))
    return page.replace("__GLB__", base64.b64encode(Path(glb).read_bytes()).decode())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("glb", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--title", default="Panther scan")
    args = ap.parse_args()
    args.out.write_text(build(args.glb, args.title))
    print(args.out)


if __name__ == "__main__":
    main()
