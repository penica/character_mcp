"""Deterministic native-coordinate raster math for compact edit masks."""

from bisect import bisect_right

from PIL import Image

CURVE_STEPS = 16
CURVE_SCALE = CURVE_STEPS ** 2
MAX_COMPACT_WORK = 32_000_000


def charge_work(remaining, size, label):
    remaining[0] -= size[0] * size[1]
    if remaining[0] < 0:
        raise ValueError(f"{label} exceeds the compact raster work limit. Reduce feature bounds or complexity.")


def apply_gradient(image, origin, gradient):
    """Multiply by a clamped, piecewise-linear projected opacity using integer floors."""
    start_x, start_y = gradient.start
    dx = gradient.end[0] - start_x
    dy = gradient.end[1] - start_y
    denominator = dx * dx + dy * dy
    stops = [stop.position * denominator for stop in gradient.stops]
    values = [stop.opacity for stop in gradient.stops]
    pixels = image.load()
    box = image.getbbox()
    if box is None:
        return
    left, top, right, bottom = box
    for y in range(top, bottom):
        projection = 1000 * ((left + origin[0] - start_x) * dx + (y + origin[1] - start_y) * dy)
        for x in range(left, right):
            strength = pixels[x, y]
            if strength:
                index = bisect_right(stops, projection)
                if index == 0:
                    opacity = values[0]
                elif index == len(stops):
                    opacity = values[-1]
                else:
                    span = stops[index] - stops[index - 1]
                    offset = projection - stops[index - 1]
                    opacity = (values[index - 1] * (span - offset) + values[index] * offset) // span
                pixels[x, y] = strength * opacity // 255
            projection += 1000 * dx


def curve_samples(start, segments):
    """Flatten each quadratic into 16 chords, with exact scaled positions and radii."""
    x, y = start.point
    yield x * CURVE_SCALE, y * CURVE_SCALE, start.width_px * (CURVE_SCALE // 2)
    for segment in segments:
        cx, cy = segment.control
        ex, ey = segment.end.point
        for step in range(1, CURVE_STEPS + 1):
            rest = CURVE_STEPS - step
            start_weight = rest * rest
            control_weight = 2 * rest * step
            end_weight = step * step
            radius = (start.width_px * rest + segment.end.width_px * step) * (CURVE_STEPS // 2)
            yield (
                x * start_weight + cx * control_weight + ex * end_weight,
                y * start_weight + cy * control_weight + ey * end_weight,
                radius,
            )
        start = segment.end
        x, y = ex, ey


def sweep_bounds(start, end, size):
    x, y, radius = start
    ex, ey, end_radius = end
    return (
        max(0, -(-min(x - radius, ex - end_radius) // CURVE_SCALE)),
        max(0, -(-min(y - radius, ey - end_radius) // CURVE_SCALE)),
        min(size[0], max(x + radius, ex + end_radius) // CURVE_SCALE + 1),
        min(size[1], max(y + radius, ey + end_radius) // CURVE_SCALE + 1),
    )


def paint_sweep(image, origin, bounds, start, end):
    """Include centers contained in any disk along a chord with linearly changing radius."""
    x, y, radius = start
    ex, ey, end_radius = end
    dx, dy, dr = ex - x, ey - y, end_radius - radius
    quadratic = dx * dx + dy * dy - dr * dr
    pixels = image.load()
    left, top, right, bottom = bounds
    for row in range(top, bottom):
        sy = row * CURVE_SCALE - y
        for column in range(left, right):
            sx = column * CURVE_SCALE - x
            constant = sx * sx + sy * sy - radius * radius
            half_linear = -(sx * dx + sy * dy + radius * dr)
            # Minimize the squared distance minus squared radius over the closed chord.
            if (constant <= 0 or quadratic + 2 * half_linear + constant <= 0
                    or (quadratic > 0 and -quadratic < half_linear < 0
                        and constant * quadratic <= half_linear * half_linear)):
                pixels[column - origin[0], row - origin[1]] = 255


def render_curve(size, stroke, remaining, label):
    samples = list(curve_samples(stroke.start, stroke.segments))
    chords = list(zip(samples, samples[1:]))
    boxes = [sweep_bounds(start, end, size) for start, end in chords]
    bounds = (
        min(box[0] for box in boxes), min(box[1] for box in boxes),
        max(box[2] for box in boxes), max(box[3] for box in boxes),
    )
    left, top, right, bottom = bounds
    cropped_size = (right - left, bottom - top)
    charge_work(remaining, cropped_size, label)
    for x0, y0, x1, y1 in boxes:
        charge_work(remaining, (x1 - x0, y1 - y0), label)
    image = Image.new("L", cropped_size)
    for box, (start, end) in zip(boxes, chords):
        paint_sweep(image, (left, top), box, start, end)
    return bounds, image
