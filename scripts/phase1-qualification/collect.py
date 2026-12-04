"""Reopen local receipts and the live gateway history, then write readiness evidence."""
from csv import DictReader
from datetime import datetime, timezone
from hashlib import sha256
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen

from PIL import Image, ImageChops, ImageOps

from run import backend, get, job_root, load, put, root

RECIPE_CASES = {
    'solid_color': 'solid_color',
    'upscale_detail': 'upscale_detail',
    'text_to_image': 'text_to_image',
    'image_to_image': 'image_to_image',
    'multi_reference_generate': 'multi_reference_generate',
    'qwen_reference': 'qwen_reference',
    'masked_inpaint': 'masked_inpaint',
    'reference_inpaint': 'reference_inpaint',
    'structure_control': 'contour-a',
}
SELECTORS = {'ckpt_name', 'clip_name', 'unet_name', 'vae_name', 'model_name', 'lora_name', 'bg_removal_name'}


def digest(raw):
    return sha256(raw).hexdigest()


def graph_models(graph):
    return sorted({value for node in graph.values() for key, value in node['inputs'].items()
                   if isinstance(value, str) and
                   (key in SELECTORS or (key == 'name' and node['class_type'] == 'ModelPatchLoader'))})


def backend_record(case, result, job):
    key = result.get('prompt_id')
    if not key:
        return None
    history_path = case / 'history.json'
    if not history_path.exists():
        history = get(f'/history/{key}').get(key)
        if history is None:
            return None
        put(history_path, history)
    history = load(history_path)
    graph = history['prompt'][2]
    states = {name: data.get('timestamp') for name, data in history['status']['messages']}
    end = states.get('execution_success') or states.get('execution_error')
    start = states.get('execution_start')
    exact = graph == result.get('graph')
    for artifact in result.get('inputs', []):
        if digest((job / artifact['path']).read_bytes()) != artifact['sha256']:
            raise ValueError(f'{case.name}: input pin mismatch')
        if artifact.get('upload_name'):
            with urlopen(backend + '/view?' + urlencode({'filename': artifact['upload_name'], 'type': 'input'}),
                         timeout=30) as response:
                if digest(response.read()) != artifact['sha256']:
                    raise ValueError(f'{case.name}: backend input pin mismatch')
    outputs = []
    for output in result.get('outputs', []):
        source = job / output['path']
        data = source.read_bytes()
        if digest(data) != output['sha256']:
            raise ValueError(f'{case.name}: output pin mismatch')
        (case / 'sample.png').write_bytes(data)
        with Image.open(source) as image:
            outputs.append({'pin': output, 'size': list(image.size), 'mode': image.mode})
    return {
        'prompt_id': key, 'graph_matches': exact, 'graph_models': graph_models(graph),
        'execution_seconds': (end - start) / 1000 if end and start else None,
        'execution_start_ms': start, 'execution_end_ms': end,
        'backend_state': history['status']['status_str'],
        'outputs': outputs, 'history_sha256': digest(history_path.read_bytes()),
    }


def observed_memory(history, samples):
    stamps = {name: data.get('timestamp') for name, data in history['status']['messages']}
    start = stamps.get('execution_start')
    end = stamps.get('execution_success') or stamps.get('execution_error')
    if not start or not end:
        return None
    day = datetime.fromtimestamp(start / 1000, tz=timezone.utc).date()
    in_window = []
    for row in samples:
        timestamp = row['Timestamp'].strip()
        clock = datetime.strptime(timestamp, '%H:%M:%S.%f').time()
        epoch = datetime.combine(day, clock, timezone.utc).timestamp() * 1000
        if start <= epoch <= end:
            in_window.append(float(row['memory.used (MiB)']))
    return {'samples': len(in_window), 'process_independent_vram_peak_sample_mib': max(in_window),
            'period_seconds': 1} if in_window else None


def read_memory_samples():
    path = root / 'gpu.csv'
    if not path.exists():
        return []
    with path.open() as handle:
        return [row for row in DictReader(handle, skipinitialspace=True)
                if row.get('Timestamp') and row.get('memory.used (MiB)')]


def iou(actual, expected):
    overlap = sum(a and b for a, b in zip(actual, expected, strict=True))
    union = sum(a or b for a, b in zip(actual, expected, strict=True))
    return overlap / union if union else None


def segmentation_metrics(prediction, oracle):
    mask = prediction.convert('L')
    expected = oracle.getchannel('A')
    if mask.size != expected.size:
        raise ValueError('Mask dimensions differ')
    estimated = list(mask.getdata())
    known = list(expected.getdata())
    rectangles = {'handle_hole': (323, 208, 376, 302), 'thin_tube': (82, 98, 156, 103),
                  'distractor': (30, 341, 69, 377)}
    return {
        'iou_at_128': iou([v >= 128 for v in estimated], [v >= 128 for v in known]),
        'alpha_mae_255': mean(abs(a-b) for a, b in zip(estimated, known, strict=True)),
        'partial_edge_mae_255': mean(abs(a-b) for a, b in zip(estimated, known, strict=True) if 0 < b < 255),
        'roi_mean_of_predicted_and_oracle': {key: [mean(image.crop(box).getdata()) for image in (mask, expected)]
                                             for key, box in rectangles.items()},
    }


def image_mae(first, second):
    if first.size != second.size:
        return None
    diff = ImageChops.difference(first.convert('RGB'), second.convert('RGB'))
    return mean(mean(channel.getdata()) for channel in diff.split())


def main():
    job = job_root(load(root / 'run.json'))
    context = load(root / 'context.json')
    memory = read_memory_samples()
    observed = {}
    for result_file in sorted(root.glob('*/result.json')):
        result = load(result_file)
        case = result_file.parent
        backend_observation = backend_record(case, result, job)
        if backend_observation:
            backend_observation['memory'] = observed_memory(load(case / 'history.json'), memory)
        observed[case.name] = {
            'mcp_status': result.get('status', 'tool_error'),
            'receipt_sha256': digest(result_file.read_bytes()),
            'backend': backend_observation,
        }
    rows = {}
    for workflow, case in RECIPE_CASES.items():
        evidence = observed.get(case)
        backend_observation = evidence['backend'] if evidence else None
        configured = workflow in context['generation_workflows']
        tested = bool(configured and evidence and backend_observation and evidence['mcp_status'] == 'completed'
                      and backend_observation['graph_matches'] and backend_observation['outputs']
                      and backend_observation['backend_state'] == 'success')
        rows[workflow] = {
            'configured': configured,
            'installed_on_observed_backend': True if tested else None,
            'test_state': 'verified' if tested else (
                'no_verified_output' if evidence else 'unavailable'
            ),
            'production_qualified': None,
            'case': case, 'evidence': evidence,
        }
    put(root / 'readiness.json', {
        'scope': 'disposable_synthetic_only', 'binding': context['binding'],
        'server_version': context['server_version'], 'workflows': rows, 'all_mcp_cases': observed,
    })
    extras = {}
    local_inputs = {digest(path.read_bytes())[:16]: path for path in (root / 'inputs').glob('*.png')}
    for case in sorted((root / 'extra').glob('*')):
        if not (case / 'receipt.json').is_file():
            continue
        receipt = load(case / 'receipt.json')
        history = load(case / 'history.json')
        graph = history['prompt'][2]
        stamps = {name: data.get('timestamp') for name, data in history['status']['messages']}
        end = stamps.get('execution_success') or stamps.get('execution_error')
        start = stamps.get('execution_start')
        input_pins = {}
        for graph_node in graph.values():
            if graph_node['class_type'] == 'LoadImage':
                filename = graph_node['inputs']['image']
                prefix = filename.rsplit('-', 1)[-1].removesuffix('.png')
                input_pins[filename] = digest(local_inputs[prefix].read_bytes())
        for output in receipt['outputs']:
            if digest((case / output['path']).read_bytes()) != output['sha256']:
                raise ValueError(f'{case.name}: altered raw preview')
        extras[case.name] = dict(receipt, model_selectors=graph_models(graph), input_pins=input_pins,
                                 execution_seconds=(end-start)/1000 if end and start else None,
                                 memory=observed_memory(history, memory),
                                 graph_matches=graph == load(case / 'intent.json')['prompt'],
                                 history_sha256=digest((case / 'history.json').read_bytes()))
    put(root / 'gateway-experiments.json', extras)
    for name in ('sam', 'birefnet'):
        case = root / 'extra' / name
        predicted = case / 'output-1.png'
        if predicted.exists():
            put(case / 'measures.json', segmentation_metrics(
                Image.open(predicted), Image.open(root / 'inputs' / 'segmentation-oracle.png')))
    angle_paths = sorted((root / 'extra').glob('angle-*/output-1.png'))
    if angle_paths:
        images = [Image.open(path) for path in angle_paths]
        flipped = [ImageOps.mirror(image) for image in images]
        reference = Image.open(root / 'inputs' / 'angle-reference.png')
        put(root / 'angle-pairwise-rgb-mae.json', {
            'views': [path.parent.name for path in angle_paths],
            'mae_255': [[image_mae(first, second) for second in images] for first in images],
            'horizontal_reflection_mae_255': [[image_mae(first, second) for second in flipped]
                                              for first in images],
            'reference_mae_255': [image_mae(reference, image) for image in images],
        })


if __name__ == '__main__':
    main()
