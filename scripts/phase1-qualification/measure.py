"""Measure controls in fixture-native coordinates and prepare visual checks."""
from statistics import mean

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from collect import image_mae, iou
from run import job_root, load, put, root


def contour_metrics(image, shifted=False):
    """Report filled shape IoU for both orders without resizing the result."""
    actual = image.convert('L').point(lambda value: value >= 96, mode='1')
    scores = {}
    for circle_on_left in (True, False):
        oracle = Image.new('1', (512, 512))
        draw = ImageDraw.Draw(oracle)
        offset = 48 if shifted else 0
        boxes = [(72+offset, 176, 232+offset, 336), (280+offset, 176, 440+offset, 336)]
        draw.ellipse(boxes[0 if circle_on_left else 1], fill=1)
        draw.rectangle(boxes[1 if circle_on_left else 0], fill=1)
        scores['circle_left' if circle_on_left else 'circle_right'] = iou(actual.getdata(), oracle.getdata())
    return {'foreground_bbox': actual.getbbox(), 'order_iou': scores}


def pose_metrics(image, shifted=False):
    gray = image.convert('L')
    offset = 48 if shifted else 0
    boxes = {'high_left': (105, 75, 171, 120), 'high_right': (341, 75, 407, 120),
             'low_left': (105, 238, 171, 295), 'low_right': (341, 238, 407, 295)}
    return {key: sum(v >= 100 for v in gray.crop((x0+offset, y0, x1+offset, y1)).getdata())
            for key, (x0, y0, x1, y1) in boxes.items()}


def depth_metrics(image, shifted=False):
    gray = image.convert('L')
    offset = 48 if shifted else 0
    edges = gray.filter(ImageFilter.FIND_EDGES)
    # Interior overlap: square's vertical left edge and circle's arc should trade dominance.
    square, arc = [], []
    for y in range(182, 322):
        x = round(216 + (115**2 - (y-253)**2)**0.5)
        square.append(max(edges.getpixel((235+offset+i, y)) for i in range(-2, 3)))
        arc.append(max(edges.getpixel((x+offset+i, y)) for i in range(-2, 3)))
    regions = {'circle_only': (155, 208, 192, 284), 'overlap': (257, 208, 291, 284),
               'square_only': (350, 208, 387, 284)}
    return {'left_square_seam': mean(square), 'right_circle_arc': mean(arc),
            'luma_255': {key: mean(gray.crop((x0+offset, y0, x1+offset, y1)).getdata())
                         for key, (x0, y0, x1, y1) in regions.items()}}


def contact_sheet(paths, destination, columns=4):
    cell = 192
    sheet = Image.new('RGB', (columns * cell, ((len(paths)+columns-1)//columns)*cell), '#272a30')
    draw = ImageDraw.Draw(sheet)
    for index, (name, path) in enumerate(paths):
        image = Image.open(path).convert('RGB')
        image.thumbnail((cell-8, cell-26))
        x, y = index % columns * cell, index // columns * cell
        sheet.paste(image, (x+4, y+20))
        draw.text((x+4, y+4), name, fill='white')
    sheet.save(destination)


def main():
    job = job_root(load(root / 'run.json'))
    measures = {}
    paths = []
    for kind, metric in [('contour', contour_metrics), ('pose', pose_metrics), ('depth', depth_metrics)]:
        comparisons = {}
        for variant in ('a', 'b', 'zero', 'none', 'shift', 'invert'):
            name = f'{kind}-{variant}'
            path = root / name / 'sample.png' if variant in ('a', 'b') else root / 'extra' / name / 'output-1.png'
            if not path.exists():
                continue
            if variant in ('a', 'b'):
                paths.append((f'{name} input', job / f'fixtures/structure_control/{name}.png'))
            else:
                input_image = root / 'inputs' / f'{name}.png'
                if input_image.exists():
                    paths.append((f'{name} input', input_image))
            paths.append((name, path))
            image = Image.open(path)
            row = {'native_fixture_frame': metric(image)}
            if variant == 'shift':
                row['shifted_fixture_frame'] = metric(image, shifted=True)
            comparisons[variant] = image
            measures[name] = row
        if 'a' in comparisons:
            for variant, image in comparisons.items():
                measures[f'{kind}-{variant}']['rgb_mae_vs_a_255'] = image_mae(comparisons['a'], image)
                if 'none' in comparisons:
                    diff = ImageChops.difference(comparisons['none'].convert('RGB'), image.convert('RGB'))
                    measures[f'{kind}-{variant}']['rgb_bbox_vs_no_control'] = diff.getbbox()
                    measures[f'{kind}-{variant}']['rgb_mae_vs_no_control_255'] = image_mae(
                        comparisons['none'], image,
                    )
    put(root / 'structure-measures.json', measures)
    if paths:
        contact_sheet(paths, root / 'structure-contact.png')
    angle_paths = sorted((root / 'extra').glob('angle-*/output-1.png'))
    if angle_paths:
        contact_sheet([('reference', root / 'inputs' / 'angle-reference.png'),
                       *[(path.parent.name, path) for path in angle_paths]], root / 'angle-contact.png', 3)


if __name__ == '__main__':
    main()
