"""Serialized disposable experiments. Requires the Phase 1 MCP run first."""
import json
import os
import sys
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from PIL import Image, ImageDraw, ImageOps

from run import backend, get, job_root, load, preflight, put, qualification_lock, root

REPO = Path(__file__).resolve().parents[2]
GATEWAY_INPUT = Path(os.environ.get('PHASE1_GATEWAY_INPUT', '/srv/ai/comfyui/input'))
ANGLES = ('front view', 'front-right quarter view', 'right side view', 'back-right quarter view',
          'back view', 'back-left quarter view', 'left side view', 'front-left quarter view')


def node(kind, **inputs):
    return {'class_type': kind, 'inputs': inputs}


def publish_input(name, image):
    source = root / 'inputs' / f'{name}.png'
    source.parent.mkdir(exist_ok=True)
    image.save(source)
    raw = source.read_bytes()
    digest = sha256(raw).hexdigest()
    filename = f'phase129-{name}-{digest[:16]}.png'
    target = GATEWAY_INPUT / filename
    try:
        with target.open('xb') as handle:
            handle.write(raw)
    except FileExistsError:
        pass
    if target.read_bytes() != raw:
        raise RuntimeError(f'Input collision: {filename}')
    return filename


def control_graph(kind, variant, job):
    arguments = load(root / f'{kind}-a' / 'arguments.json')
    graph = load(REPO / 'workflows/z_image_turbo_union_v1.json')
    graph['positive']['inputs']['text'] = arguments['prompt']
    graph['latent']['inputs'].update(width=512, height=512)
    graph['sample']['inputs'].update(seed=arguments['seed'], steps=arguments['steps'])
    if variant == 'none':
        graph['shift']['inputs']['model'] = ['unet', 0]
        for name in ('map', 'control', 'patch'):
            del graph[name]
        return graph
    with Image.open(job / arguments['control']['path']) as source:
        if variant == 'zero':
            image = source.copy()
            graph['control']['inputs']['strength'] = 0.0
        elif variant == 'invert':
            image = ImageOps.invert(source)
        elif variant == 'shift':
            image = Image.new(source.mode, source.size)
            image.paste(source.crop((0, 0, 464, 512)), (48, 0))
        else:
            raise ValueError(variant)
    graph['map']['inputs']['image'] = publish_input(f'{kind}-{variant}', image)
    return graph


def segmentation_fixture():
    # Alpha oracle contains a handle hole, narrow tubing and antialiased edges.
    alpha = Image.new('L', (2048, 2048))
    draw = ImageDraw.Draw(alpha)
    draw.rounded_rectangle((350, 560, 1310, 1540), radius=130, fill=255)
    draw.ellipse((1110, 690, 1690, 1370), fill=255)
    draw.ellipse((1270, 810, 1540, 1240), fill=0)
    draw.line([(480, 650), (280, 400), (650, 400)], width=27, fill=255)
    alpha = alpha.resize((512, 512), Image.Resampling.LANCZOS)
    art = Image.new('RGBA', alpha.size, '#f0802a')
    art.putalpha(alpha)
    background = Image.new('RGBA', alpha.size, '#2b4263')
    draw = ImageDraw.Draw(background)
    draw.ellipse((20, 330, 77, 387), fill='#65b563')
    background.alpha_composite(art)
    publish_input('segmentation-oracle', art)
    return publish_input('segmentation', background.convert('RGB'))


def segmentation_graph(kind, image):
    graph = {'image': node('LoadImage', image=image)}
    if kind == 'sam':
        graph.update(
            model=node('CheckpointLoaderSimple', ckpt_name='sam3.1_multiplex_fp16.safetensors'),
            text=node('CLIPTextEncode', text='orange mug with a handle', clip=['model', 1]),
            mask=node('SAM3_Detect', model=['model', 0], image=['image', 0], conditioning=['text', 0],
                      threshold=0.5, refine_iterations=2, individual_masks=False),
        )
    else:
        graph.update(
            model=node('LoadBackgroundRemovalModel', bg_removal_name='birefnet.safetensors'),
            mask=node('RemoveBackground', bg_removal_model=['model', 0], image=['image', 0]),
        )
    graph['mask_image'] = node('MaskToImage', mask=['mask', 0])
    graph['preview'] = node('PreviewImage', images=['mask_image', 0])
    return graph


def asymmetric_object():
    image = Image.new('RGB', (512, 512), '#c1c5cb')
    draw = ImageDraw.Draw(image)
    draw.ellipse((80, 357, 452, 423), fill='#989ea4')
    draw.polygon([(115, 210), (348, 210), (416, 162), (181, 162)], fill='#f1c351')
    draw.polygon([(348, 210), (416, 162), (416, 322), (348, 370)], fill='#265a99')
    draw.rectangle((115, 210, 348, 370), fill='#35aaa1')
    draw.rectangle((135, 233, 178, 278), fill='#cf2549')
    draw.ellipse((270, 297, 318, 345), fill='#f4eed2')
    draw.polygon([(174, 181), (198, 161), (198, 115), (174, 135)], fill='#862d51')
    draw.rectangle((150, 135, 174, 181), fill='#d84774')
    return publish_input('angle-reference', image)


def angle_graph(angle, filename):
    condition = dict(clip=['clip', 0], vae=['vae', 0], image1=['image', 0])
    return {
        'image': node('LoadImage', image=filename),
        'model': node('UNETLoader', unet_name='qwen_image_edit_2511_fp8mixed.safetensors', weight_dtype='default'),
        'clip': node('CLIPLoader', clip_name='qwen_2.5_vl_7b_fp8_scaled.safetensors', type='qwen_image',
                     device='default'),
        'vae': node('VAELoader', vae_name='qwen_image_vae.safetensors'),
        'lightning': node('LoraLoaderModelOnly', model=['model', 0],
                          lora_name='Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors', strength_model=1.0),
        'angles': node('LoraLoaderModelOnly', model=['lightning', 0],
                       lora_name='qwen-image-edit-2511-multiple-angles-lora.safetensors', strength_model=1.0),
        'shift': node('ModelSamplingAuraFlow', model=['angles', 0], shift=3.0),
        'positive': node('TextEncodeQwenImageEditPlus', prompt=f'<sks> {angle} eye-level shot medium shot', **condition),
        'negative': node('TextEncodeQwenImageEditPlus', prompt='', **condition),
        'latent': node('EmptySD3LatentImage', width=512, height=512, batch_size=1),
        'sample': node('KSampler', model=['shift', 0], positive=['positive', 0], negative=['negative', 0],
                       latent_image=['latent', 0], seed=42, steps=4, cfg=1.0, sampler_name='euler',
                       scheduler='simple', denoise=1.0),
        'decode': node('VAEDecode', samples=['sample', 0], vae=['vae', 0]),
        'preview': node('PreviewImage', images=['decode', 0]),
    }


def execute(name, graph):
    out = root / 'extra' / name
    out.mkdir(parents=True, exist_ok=True)
    receipt = out / 'receipt.json'
    if receipt.exists():
        return
    intent = out / 'intent.json'
    started = time.monotonic()
    if intent.exists():
        request = load(intent)
        if request['prompt'] != graph:
            raise RuntimeError(f'{name} has a different graph in its recovery record')
    else:
        put(out / 'preflight.json', preflight())
        request = {'prompt': graph, 'prompt_id': str(uuid5(NAMESPACE_URL, f'phase129/{root.name}/{name}'))}
        put(intent, request)
        resource = Request(backend + '/prompt', data=json.dumps(request).encode(),
                           headers={'Content-Type': 'application/json'})
        with urlopen(resource, timeout=60) as response:
            accepted = json.load(response)
        put(out / 'accepted.json', accepted)
        if accepted['prompt_id'] != request['prompt_id']:
            raise RuntimeError(f'{name} prompt ID changed')
    key = request['prompt_id']
    while time.monotonic() - started < 900:
        history = get(f'/history/{key}').get(key)
        if history:
            break
        time.sleep(3)
    else:
        raise RuntimeError(f'Unresolved {name} via {key}. Inspect history before retrying.')
    put(out / 'history.json', history)
    if history['prompt'][2] != graph:
        raise RuntimeError(f'{name} backend graph differed')
    files = []
    for output in history['outputs'].values():
        for image in output.get('images', []):
            with urlopen(backend + '/view?' + urlencode(image), timeout=30) as response:
                raw = response.read()
            path = out / f'output-{len(files)+1}.png'
            path.write_bytes(raw)
            files.append({'path': path.name, 'sha256': sha256(raw).hexdigest()})
    put(receipt, {'status': history['status']['status_str'], 'outputs': files,
                  'observer_seconds': time.monotonic() - started, 'prompt_id': key})
    print(name, load(receipt), flush=True)


def main():
    job = job_root(load(root / 'run.json'))
    if sys.argv[1] == 'structure':
        for kind in ('contour', 'pose', 'depth'):
            for variant in ('zero', 'none', 'shift', *(['invert'] if kind != 'pose' else [])):
                execute(f'{kind}-{variant}', control_graph(kind, variant, job))
    elif sys.argv[1] == 'masks':
        filename = segmentation_fixture()
        for kind in ('sam', 'birefnet'):
            execute(kind, segmentation_graph(kind, filename))
    elif sys.argv[1] == 'angles':
        filename = asymmetric_object()
        for index, angle in enumerate(ANGLES):
            execute(f'angle-{index}', angle_graph(angle, filename))
    else:
        raise ValueError(sys.argv[1])


if __name__ == '__main__':
    with qualification_lock():
        main()
