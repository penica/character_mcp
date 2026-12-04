"""Write a synthetic, asymmetric 2×2 exchange into a fresh fixture directory."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from struct import pack

from PIL import Image, PngImagePlugin

IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def write_fixture(root):
    folder = root / "exchange-fixture"
    folder.mkdir()
    manifest = {
        "schema_version": 1,
        "dimensions": {"width": 2, "height": 2},
        "orientation": {
            "raster_origin": "bottom_left", "world_handedness": "right",
            "world_up": "+Z", "world_forward": "+Y", "meters_per_unit": 1,
        },
        "camera": {
            "projection": "perspective", "ndc_depth": "minus_one_to_one",
            "world_from_camera": IDENTITY,
            "clip_from_camera": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, -1.02, -0.202], [0, 0, -1, 0]],
        },
        "members": {},
    }

    def add(role, encoding, data, sample_class="structural", kind="synthetic", **fields):
        path = folder / f"{role}.{encoding}"
        if isinstance(data, Image.Image):
            info = PngImagePlugin.PngInfo()
            if sample_class == "color":
                info.add(b"sRGB", b"\0")
            data.save(path, pnginfo=info)
        else:
            path.write_bytes(data)
        manifest["members"][role] = {
            "ref": {"path": path.relative_to(root).as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()},
            "format": encoding, "sample_class": sample_class,
            "provenance": {"kind": kind, "method": "disposable synthetic fixture"},
            **fields,
        }

    beauty = Image.new("RGB", (2, 2))
    beauty.putdata([(200, 30, 20), (10, 200, 40), (30, 45, 205), (20, 70, 130)])
    add("beauty", "png", beauty, "color", color_encoding="srgb")
    add("float_depth", "f64le", pack("<4d", 0.125, 1.000000000001, 2, 6), measurement="camera_z",
        conversion={"recipe": "depth_linear_v1", "near": 1, "far": 3, "polarity": "near_white"})
    relative = Image.frombytes("I;16", (2, 2), pack("<4H", 0, 256, 32768, 65535))
    add("relative_depth", "png", relative, kind="estimated", polarity="near_white",
        conversion={"recipe": "unit_interval_v1"})
    add("camera_normals", "f32le", pack("<12f", 0, 0, 1, -1, 0, 0, 1, 0, 0, 0, -1, 0),
        conversion={"recipe": "signed_xyz_v1"})
    add("world_normals", "png", Image.new("RGB", (2, 2), (128, 128, 255)),
        conversion={"recipe": "signed_xyz_v1"})
    add("object_segmentation", "u32le", pack("<4I", 0, 256, 65537, 256),
        labels={"0": "background", "256": "triangle", "65537": "prop"},
        conversion={"recipe": "id_rgb24_v1"})
    materials = Image.frombytes("I;16", (2, 2), pack("<4H", 0, 1000, 65535, 1000))
    add("material_segmentation", "png", materials, labels={"0": "background", "1000": "matte", "65535": "gloss"},
        conversion={"recipe": "id_rgb24_v1"})
    add("alpha", "f32le", pack("<4f", 0, 0.25, 0.5, 1), conversion={"recipe": "unit_interval_v1"})
    for role, data in {
        "pose": {"joints": {"root": [0, 0, 0], "tip": [0, 0, 1]}},
        "scene": {"frame": 1, "world_from_object": {"triangle": IDENTITY}},
        "mesh": {"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 2]]},
    }.items():
        add(role, "json", json.dumps(data).encode(), "metadata", layout=f"{role}.v1")

    path = folder / "manifest.json"
    raw = json.dumps(manifest, indent=2).encode() + b"\n"
    path.write_bytes(raw)
    return {"path": path.relative_to(root).as_posix(), "sha256": sha256(raw).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Existing disposable directory")
    args = parser.parse_args()
    print(json.dumps({"manifest_ref": write_fixture(args.root)}))
