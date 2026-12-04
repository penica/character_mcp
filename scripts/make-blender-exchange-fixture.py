"""Generate disposable Blender views and structural maps using CPU Cycles and mesh ray casts.

Run from a fresh workspace using Blender --background --factory-startup --threads 2
--python this_script -- /path/to/empty/output
"""

import hashlib
import json
from math import cos, radians, sin
from pathlib import Path
import struct
import sys
import zlib

import bpy
from mathutils import Vector

SIZE = 48
ANGLES = list(range(0, 360, 45))


def gray_png(samples):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\0" + bytes(samples[i:i + SIZE]) for i in range(0, len(samples), SIZE))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def png_without_exif(data):
    """Preserve the encoded pixel chunks while removing EXIF from the structural copy."""
    chunks = [data[:8]]
    offset = 8
    while offset < len(data):
        size = struct.unpack_from(">I", data, offset)[0] + 12
        if data[offset + 4:offset + 8] != b"eXIf":
            chunks.append(data[offset:offset + size])
        offset += size
    return b"".join(chunks)


def pin(path):
    return {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def matrix_rows(matrix):
    return [list(row) for row in matrix]


def configure():
    scene = bpy.context.scene
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 2
    scene.render.resolution_x = SIZE
    scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.world.color = (0.25, 0.25, 0.25)
    for index, (location, scale, color) in enumerate((
        ((-0.32, 0, 0.06), (0.43, 0.31, 0.57), (0.65, 0.04, 0.025, 1)),
        ((0.37, 0.26, -0.26), (0.25, 0.24, 0.22), (0.03, 0.48, 0.06, 1)),
        ((0.14, -0.23, 0.53), (0.14, 0.16, 0.16), (0.02, 0.08, 0.65, 1)),
    ), 1):
        bpy.ops.mesh.primitive_cube_add(size=2, location=location)
        obj = bpy.context.object
        obj.name = f"object-{index}"
        obj.scale = scale
        mat = bpy.data.materials.new(f"material-{index}")
        mat.diffuse_color = color
        obj.data.materials.append(mat)
    bpy.ops.object.light_add(type="AREA", location=(2, -3, 5))
    light = bpy.context.object
    light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
    light.data.energy = 500
    light.data.shape = "DISK"
    light.data.size = 4
    bpy.ops.object.camera_add()
    camera = bpy.context.object
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 2.2
    camera.data.clip_start = 0.1
    camera.data.clip_end = 10
    scene.camera = camera
    return scene, camera


def render_view(root, scene, camera, angle):
    tag = f"view-{angle:03d}"
    out = root / tag
    out.mkdir()
    t = radians(angle)
    camera.name = tag
    camera.location = (3.8 * sin(t), -3.8 * cos(t), 0.65)
    camera.rotation_euler = (-camera.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    world = camera.matrix_world.copy()
    inverse = world.inverted()
    deps = bpy.context.evaluated_depsgraph_get()
    projection = camera.calc_matrix_camera(deps, x=SIZE, y=SIZE)
    beauty = out / "beauty.png"
    scene.render.filepath = str(out / "original-render.png")
    bpy.ops.render.render(write_still=True)
    beauty.write_bytes(png_without_exif((out / "original-render.png").read_bytes()))
    source_materials = [(obj, obj.data.materials[0]) for obj in scene.objects if obj.type == "MESH"]
    clay = bpy.data.materials.get("neutral-clay") or bpy.data.materials.new("neutral-clay")
    clay.diffuse_color = (0.42, 0.42, 0.42, 1)
    for obj, _ in source_materials:
        obj.data.materials[0] = clay
    scene.render.filepath = str(out / "clay.png")
    bpy.ops.render.render(write_still=True)
    for obj, material in source_materials:
        obj.data.materials[0] = material
    bpy.context.view_layer.update()

    manifest = {
        "schema_version": 1,
        "dimensions": {"width": SIZE, "height": SIZE},
        "orientation": {"raster_origin": "top_left", "world_handedness": "right",
                        "world_up": "+Z", "world_forward": "+Y", "meters_per_unit": 1},
        "camera": {"projection": "orthographic", "ndc_depth": "minus_one_to_one",
                   "world_from_camera": matrix_rows(world), "clip_from_camera": matrix_rows(projection)},
        "members": {},
    }
    depth, camera_normals, world_normals, objects, alpha = [], [], [], [], []
    for y in range(SIZE):
        for x in range(SIZE):
            offset = Vector(((x + 0.5) / SIZE - 0.5, 0.5 - (y + 0.5) / SIZE, 0)) * camera.data.ortho_scale
            hit, position, normal, _, obj, _ = scene.ray_cast(deps, world @ offset, world.to_3x3() @ Vector((0, 0, -1)))
            depth.append(-(inverse @ position).z if hit else camera.data.clip_end)
            world_normals.extend(normal if hit else (0, 0, 0))
            camera_normals.extend(inverse.to_3x3() @ normal if hit else (0, 0, 0))
            objects.append(int(obj.name.rsplit("-", 1)[1]) if hit else 0)
            alpha.append(255 if hit else 0)

    def add(role, encoding, data=None, sample_class="structural", **metadata):
        path = out / f"{role}.{encoding}"
        if data is not None:
            path.write_bytes(data)
        manifest["members"][role] = {
            "ref": pin(path), "format": encoding, "sample_class": sample_class,
            "provenance": {"kind": "synthetic", "method": "Blender CPU Cycles or synthetic mesh ray cast"},
            **metadata,
        }

    add("beauty", "png", sample_class="color", color_encoding="srgb")
    add("float_depth", "f32le", struct.pack(f"<{len(depth)}f", *depth), measurement="camera_z",
        conversion={"recipe": "depth_linear_v1", "near": 2, "far": 6, "polarity": "near_white"})
    for role, values in (("camera_normals", camera_normals), ("world_normals", world_normals)):
        add(role, "f32le", struct.pack(f"<{len(values)}f", *values), conversion={"recipe": "signed_xyz_v1"})
    for role in ("object_segmentation", "material_segmentation"):
        add(role, "png", gray_png(objects), labels={str(i): f"{role}-{i}" for i in range(4)})
    add("alpha", "png", gray_png(alpha), conversion={"recipe": "unit_interval_v1"})
    (out / "silhouette.png").write_bytes(gray_png(alpha))
    (out / "region-proposal.png").write_bytes(gray_png([255 if i == 2 else 0 for i in objects]))
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (out / "camera.json").write_text(json.dumps({
        "camera_id": tag, "view_angle_degrees": angle, "framing": "synthetic-object",
        "frame": scene.frame_current, **manifest["camera"], "dimensions": manifest["dimensions"],
    }), encoding="utf-8")


    rows = []
    extras = {
        "original-render.png": "studio", "clay.png": "clay", "camera.json": "camera",
        "silhouette.png": "silhouette", "region-proposal.png": "regional_mask_proposal",
        "manifest.json": "structural_manifest",
    }
    names = {member["ref"]["path"]: role for role, member in manifest["members"].items()} | extras
    for name, role in names.items():
        path = out / name
        raw = path.read_bytes()
        rows.append({
            "name": name, "role": role, "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw), "metadata": {
                "camera_id": tag, "view_angle_degrees": angle, "image_origin": "top_left",
                "framing": "synthetic-object", "canvas": manifest["dimensions"], "frame": scene.frame_current,
            },
        })
    catalog = {"artifacts": rows, "metadata": {
        "view_id": tag, "camera_id": tag, "view_angle_degrees": angle, "framing": "synthetic-object",
    }}
    (out / "exchange-source.json").write_text(
        json.dumps(catalog, sort_keys=True, separators=(",", ":"), ensure_ascii=False), encoding="utf-8",
    )


def main():
    root = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    root.mkdir(exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("Use an empty disposable fixture output directory.")
    scene, camera = configure()
    for angle in ANGLES:
        render_view(root, scene, camera, angle)


if __name__ == "__main__":
    main()
