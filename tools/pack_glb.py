#!/usr/bin/env python3
"""Pack a glTF folder into one .glb. Geometry and images are copied without re-encoding."""
import argparse
import json
import struct
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    g = json.loads((args.folder / "poly.gltf").read_text())
    geometry = (args.folder / "poly_geometry.bin").read_bytes()
    if len(geometry) != g["buffers"][0]["byteLength"]:
        raise SystemExit("poly_geometry.bin does not match poly.gltf")
    blob = bytearray()

    def add(data):
        blob.extend(b"\0" * (-len(blob) % 4))
        offset = len(blob)
        blob.extend(data)
        return offset

    for view in g["bufferViews"]:
        o = view.get("byteOffset", 0)
        view["byteOffset"] = add(geometry[o:o + view["byteLength"]])
    for image in g["images"]:
        data = (args.folder / image.pop("uri")).read_bytes()
        g["bufferViews"].append({"buffer": 0, "byteOffset": add(data), "byteLength": len(data)})
        image["bufferView"] = len(g["bufferViews"]) - 1
    add(b"")
    g["buffers"] = [{"byteLength": len(blob)}]
    head = json.dumps(g, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    args.out.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(blob))
                         + struct.pack("<I4s", len(head), b"JSON") + head
                         + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    print(f"{args.out}: {args.out.stat().st_size} bytes")


if __name__ == "__main__":
    main()
