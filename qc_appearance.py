"""Native sRGB appearance metrics and luminance-normalized comparison."""

from functools import lru_cache
from math import atan2, cos, degrees, exp, hypot, radians, sin, sqrt

from PIL import Image, ImageChops, ImageStat

SRGB_CHROMATICITY = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)


def require_srgb(header, assume_srgb):
    if (
        header["icc_profile"] is not None or header["cicp"] is not None
        or header["gamma"] not in (None, 0.45455)
        or header["chromaticity"] not in (None, SRGB_CHROMATICITY)
    ):
        raise ValueError("Normalize the PNG to sRGB without a conflicting color declaration before appearance QC.")
    if header["srgb_intent"] is None and not assume_srgb:
        raise ValueError("Use sRGB-tagged PNGs or explicitly set assume_srgb for compatible untagged samples.")


def srgb_linear(sample):
    x = sample / 255
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055)**2.4


LINEAR = tuple(map(srgb_linear, range(256)))


def rgb_to_lab(rgb):
    r, g, b = (LINEAR[channel] for channel in rgb)
    xyz = (
        (0.4124564*r + 0.3575761*g + 0.1804375*b) / 0.95047,
        0.2126729*r + 0.7151522*g + 0.0721750*b,
        (0.0193339*r + 0.1191920*g + 0.9503041*b) / 1.08883,
    )
    x, y, z = (v**(1/3) if v > (6/29)**3 else v / (3*(6/29)**2) + 4/29 for v in xyz)
    return 116*y - 16, 500*(x-y), 200*(y-z)


def delta_e_2000(first, second):
    # Sharma, Wu and Dalal (2005), unit parametric factors.
    l1, a1, b1 = first
    l2, a2, b2 = second
    chroma = (hypot(a1, b1) + hypot(a2, b2)) / 2
    g = 0.5 * (1 - sqrt(chroma**7 / (chroma**7 + 25**7)))
    a1, a2 = (1 + g)*a1, (1 + g)*a2
    c1, c2 = hypot(a1, b1), hypot(a2, b2)
    h1, h2 = degrees(atan2(b1, a1)) % 360, degrees(atan2(b2, a2)) % 360
    dh = h2 - h1
    if not c1 * c2:
        dh = 0
        hue = h1 + h2
    elif abs(dh) <= 180:
        hue = (h1 + h2) / 2
    else:
        dh = dh - 360 if dh > 180 else dh + 360
        hue = ((h1 + h2 + 360) / 2) % 360
    lightness = (l1 + l2) / 2
    chroma = (c1 + c2) / 2
    t = (1 - 0.17*cos(radians(hue - 30)) + 0.24*cos(radians(2*hue))
         + 0.32*cos(radians(3*hue + 6)) - 0.20*cos(radians(4*hue - 63)))
    sl = 1 + 0.015*(lightness - 50)**2 / sqrt(20 + (lightness - 50)**2)
    sc = 1 + 0.045*chroma
    sh = 1 + 0.015*chroma*t
    dl, dc, d_hue = (l2 - l1)/sl, (c2 - c1)/sc, 2*sqrt(c1*c2)*sin(radians(dh/2))/sh
    rt = -2*sqrt(chroma**7 / (chroma**7 + 25**7)) * sin(radians(60*exp(-((hue - 275)/25)**2)))
    return sqrt(max(0, dl*dl + dc*dc + d_hue*d_hue + rt*dc*d_hue))


def texture(reference, candidate, mask, count):
    first, second = reference.convert("L"), candidate.convert("L")
    a, b = ImageStat.Stat(first, mask), ImageStat.Stat(second, mask)
    sd_a, sd_b = a.stddev[0], b.stddev[0]
    report = {"reference_stddev": sd_a, "candidate_stddev": sd_b, "zncc": None, "normalized_rmse": None}
    if not sd_a or not sd_b:
        return {**report, "status": "unavailable", "reason": "constant_luminance"}
    mean_a, mean_b = a.mean[0], b.mean[0]
    covariance = sum(
        (x - mean_a) * (y - mean_b)
        for x, y, selected in zip(first.tobytes(), second.tobytes(), mask.tobytes()) if selected
    ) / count
    correlation = max(-1, min(1, covariance / (sd_a * sd_b)))
    return {**report, "status": "measured", "zncc": correlation, "normalized_rmse": sqrt(2 - 2 * correlation)}


def appearance(reference, candidate, selection):
    count = selection.histogram()[255]
    if not count:
        return {"status": "unavailable", "reason": "no_shared_opaque_pixels", "samples": 0}, None
    reference, candidate = reference.convert("RGB"), candidate.convert("RGB")
    difference = ImageChops.difference(reference, candidate)
    rgb = ImageStat.Stat(difference, selection)
    total = maximum = 0.0
    # A local, bounded cache helps flat illustration colors without retaining job data.
    lab = lru_cache(maxsize=4096)(rgb_to_lab)

    @lru_cache(maxsize=4096)
    def color_difference(a, b):
        return delta_e_2000(lab(a), lab(b))

    first, second = reference.tobytes(), candidate.tobytes()
    for i, selected in enumerate(selection.tobytes()):
        if selected:
            x, y = first[3*i:3*i+3], second[3*i:3*i+3]
            if x == y:
                continue
            delta = color_difference(x, y)
            total += delta
            maximum = max(maximum, delta)
    heat = ImageChops.multiply(
        ImageChops.lighter(ImageChops.lighter(difference.getchannel("R"), difference.getchannel("G")),
                           difference.getchannel("B")),
        selection,
    )
    overlay = Image.merge("RGBA", (Image.new("L", selection.size, 255), heat, Image.new("L", selection.size), heat))
    return {
        "status": "measured", "samples": count, "rgb_mae": rgb.mean, "rgb_rmse": rgb.rms,
        "rgb_max_absolute_delta": [band[1] for band in rgb.extrema],
        "ciede2000_mean": total / count, "ciede2000_max": maximum,
        "texture": texture(reference, candidate, selection, count),
    }, overlay
