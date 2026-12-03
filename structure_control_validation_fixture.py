"""Synthetic A/B maps for disposable structure-control acceptance."""

from uuid import NAMESPACE_URL, uuid5

from PIL import Image, ImageDraw

SIZE = (512, 512)
PROMPTS = {
    "contour": (
        "A flat graphic of exactly two isolated white solid geometric objects, one circle and one square, "
        "on a uniform pure black background. Both objects face the viewer directly, with crisp silhouettes. No text."
    ),
    "pose": (
        "A studio image of one full-body white articulated human mannequin facing the camera, with its "
        "entire body and both hands and feet visible, on a uniform black background."
    ),
    "depth": (
        "An orthographic studio image of two overlapping matte geometric cutouts, a circle on the left and "
        "a square on the right, with clean contours on a black background. Visible parts of both cutouts, "
        "clearly showing which cutout occludes the other."
    ),
}
EXPECTED_MAPS = {
    "contour": (
        "White circle outline on image left and square outline on image right.",
        "White square outline on image left and circle outline on image right.",
    ),
    "pose": (
        "Image-left red arm raised and image-right cyan arm lowered.",
        "Image-left red arm lowered and image-right cyan arm raised.",
    ),
    "depth": (
        "Circle occludes square. The circle and overlap are level 224 and the exposed square is level 112.",
        "Square occludes circle. The square and overlap are level 224 and the exposed circle is level 112.",
    ),
}


def _contour(variant):
    image = Image.new("L", SIZE)
    draw = ImageDraw.Draw(image)
    left, right = (72, 176, 232, 336), (280, 176, 440, 336)
    circle, square = (left, right) if variant == "a" else (right, left)
    draw.ellipse(circle, outline=255, width=5)
    draw.rectangle(square, outline=255, width=5)
    return image


def _pose(variant):
    image = Image.new("RGB", SIZE)
    draw = ImageDraw.Draw(image)
    neck, hip = (256, 150), (256, 294)
    draw.ellipse((227, 71, 285, 129), outline="white", width=5)
    draw.line([(256, 129), neck, hip], fill="white", width=7)
    for side, color in [(-1, "#ff715b"), (1, "#60d8ff")]:
        raised = (side == -1) == (variant == "a")
        shoulder = (256 + side * 46, 159)
        elbow = (256 + side * 95, 173 if raised else 222)
        wrist = (256 + side * 117, 93 if raised else 267)
        pelvis = (256 + side * 31, 294)
        knee = (256 + side * 46, 365)
        ankle = (256 + side * 58, 443)
        for chain in [(neck, shoulder, elbow, wrist), (hip, pelvis, knee, ankle)]:
            draw.line(chain, fill=color, width=7)
            for x, y in chain[1:]:
                draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=color)
    return image


def _depth(variant):
    image = Image.new("L", SIZE)
    draw = ImageDraw.Draw(image)
    circle, square = (101, 138, 331, 368), (235, 138, 409, 368)
    circle_shape, square_shape = (draw.ellipse, circle), (draw.rectangle, square)
    back, front = (square_shape, circle_shape) if variant == "a" else (circle_shape, square_shape)
    for level, (shape, box) in [(112, back), (224, front)]:
        shape(box, fill=level)
    return image


def provision_structure_control_fixture(job, run_id, write_png):
    """Write six PNGs using the validation writer and return manifest pairs."""
    pairs = {}
    for kind, render in [("contour", _contour), ("pose", _pose), ("depth", _depth)]:
        pair = {}
        for variant, description in zip(("a", "b"), EXPECTED_MAPS[kind]):
            image = render(variant)
            pin = write_png(job, f"fixtures/structure_control/{kind}-{variant}.png", image)
            pair[variant] = {
                "ref": {"root": "job", **pin},
                "size": list(image.size),
                "mode": image.mode,
                "expected_map": description,
                "comfy_generate_arguments": {
                    "action": "submit",
                    "workflow_id": "structure_control",
                    "submission_key": str(uuid5(
                        NAMESPACE_URL, f"character-mcp/validation/{run_id}/structure-control/{kind}/{variant}"
                    )),
                    "prompt": PROMPTS[kind],
                    "control": {"kind": kind, **pin, "strength": 1.0},
                    "seed": 42,
                    "steps": 9,
                },
            }
        pairs[kind] = pair
    return pairs
