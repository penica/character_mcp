"""Native silhouette, contour, Canny, and Euclidean displacement measurements."""

from array import array
from itertools import groupby
from math import atan2, ceil, degrees, hypot, inf, sqrt

from PIL import Image, ImageChops, ImageFilter

BINARY = [0] + [255] * 255


def contour(mask):
    padded = Image.new("L", (mask.width + 2, mask.height + 2))
    padded.paste(mask, (1, 1))
    interior = padded.filter(ImageFilter.MinFilter(3)).crop((1, 1, mask.width + 1, mask.height + 1))
    return ImageChops.subtract(mask, interior)


def canny(gray, sigma, low, high):
    """Gaussian blur, Sobel, four-direction thinning, and 8-connected hysteresis."""
    width, height = gray.size
    pixels = gray.filter(ImageFilter.GaussianBlur(sigma)).tobytes()
    magnitude = array("f", [0]) * len(pixels)
    direction = bytearray(len(pixels))
    offsets = (1, width + 1, width, width - 1)
    for y in range(1, height - 1):
        for i in range(y * width + 1, (y + 1) * width - 1):
            a, b, c = pixels[i-width-1:i-width+2]
            d, _, f = pixels[i-1:i+2]
            g, h, k = pixels[i+width-1:i+width+2]
            gx = c + 2*f + k - a - 2*d - g
            gy = g + 2*h + k - a - 2*b - c
            magnitude[i] = hypot(gx, gy)
            direction[i] = int((degrees(atan2(gy, gx)) + 202.5) / 45) % 4
    edges = bytearray(len(pixels))
    pending = array("I")
    for y in range(1, height - 1):
        for i in range(y * width + 1, (y + 1) * width - 1):
            value = magnitude[i]
            offset = offsets[direction[i]]
            if value >= low and value > magnitude[i-offset] and value >= magnitude[i+offset]:
                edges[i] = 1
                if value >= high:
                    edges[i] = 255
                    pending.append(i)
    while pending:
        i = pending.pop()
        for dy in (-width, 0, width):
            for dx in (-1, 0, 1):
                neighbor = i + dy + dx
                if edges[neighbor] == 1:
                    edges[neighbor] = 255
                    pending.append(neighbor)
    return Image.frombytes("L", gray.size, bytes(edges)).point([0] * 255 + [255])


def overlap(reference, candidate):
    a = reference.histogram()[255]
    b = candidate.histogram()[255]
    common = ImageChops.multiply(reference, candidate).histogram()[255]
    return {
        "reference_pixels": a, "candidate_pixels": b, "intersection_pixels": common,
        "area_delta_pixels": b - a, "area_delta_fraction": (b - a) / a if a else None,
        "iou": common / (a + b - common) if a + b else None,
        "dice": 2 * common / (a + b) if a + b else None,
    }


def squared_edt_line(costs):
    # Lower envelope of parabolas, following Felzenszwalb and Huttenlocher.
    sites = []
    boundaries = []
    for q, cost in enumerate(costs):
        if cost == inf:
            continue
        while sites:
            p = sites[-1]
            crossing = ((cost - costs[p]) + q*q - p*p) / (2 * (q - p))
            if crossing > boundaries[-1]:
                break
            sites.pop()
            boundaries.pop()
        boundaries.append(crossing if sites else -inf)
        sites.append(q)
    if not sites:
        return [inf] * len(costs)
    index = 0
    values = []
    for x in range(len(costs)):
        while index + 1 < len(sites) and boundaries[index + 1] < x:
            index += 1
        p = sites[index]
        values.append(costs[p] + (x - p)**2)
    return values


def directed_displacement(source, target):
    width, height = source.size
    source_rows = source.tobytes()
    target_rows = target.tobytes()
    distances = array("d")
    for i in range(0, len(target_rows), width):
        distances.extend(squared_edt_line([0 if pixel else inf for pixel in target_rows[i:i+width]]))
    measured = []
    for x in range(width):
        columns = squared_edt_line(distances[x::width])
        measured.extend(d for i, d in zip(range(x, width * height, width), columns) if source_rows[i])
    measured.sort()
    size = len(measured)
    return {
        "samples": size,
        "mean_px": sum(map(sqrt, measured)) / size,
        "p95_px": sqrt(measured[ceil(0.95 * size) - 1]),
        "max_px": sqrt(measured[-1]),
    }


def boundary_distance(reference, candidate):
    if reference.getbbox() is None or candidate.getbbox() is None:
        return {"status": "unavailable", "reason": "one_or_both_boundaries_empty"}
    forward = directed_displacement(reference, candidate)
    reverse = directed_displacement(candidate, reference)
    return {
        "status": "measured", "reference_to_candidate": forward, "candidate_to_reference": reverse,
        "hd95_px": max(forward["p95_px"], reverse["p95_px"]),
    }


def scanline_segments(mask, axis, index, offset):
    values = (mask.crop((0, index, mask.width, index + 1)) if axis == "row"
              else mask.crop((index, 0, index + 1, mask.height)))
    segments = []
    for foreground, group in groupby(values.tobytes()):
        stop = offset + sum(1 for _ in group)
        if foreground:
            segments.append([offset, stop])
        offset = stop
    return segments
