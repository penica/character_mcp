"""Run the nine bundled recipes on an isolated Character MCP binding."""
import asyncio
import hashlib
import json
import os
import shutil
import time
from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from uuid import NAMESPACE_URL, uuid5

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageDraw

root = Path(os.environ.get('PHASE1_EVIDENCE', '/tmp/phase129-runtime')).resolve()
backend = 'http://127.0.0.1:8188'
mcp = os.environ.get('PHASE1_BOOTSTRAP', 'http://127.0.0.1:18896/character-validation/mcp')


@contextmanager
def qualification_lock():
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / 'gpu.lock').open('a') as lock:
        flock(lock, LOCK_EX | LOCK_NB)
        yield


def validation_endpoint(endpoint):
    address = urlsplit(endpoint)
    if address.scheme != 'http' or address.hostname != '127.0.0.1' or address.netloc != urlsplit(mcp).netloc:
        raise ValueError('Use the isolated loopback validation origin')
    return endpoint


def job_root(run):
    run_id = run['run_id']
    if not run_id.isascii() or not run_id.isalnum():
        raise ValueError('Invalid validation run ID')
    return root / 'validation' / run_id / 'job'


def load(path):
    return json.loads(path.read_text())


def put(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n')
    temporary.replace(path)


def get(path):
    with urlopen(backend + path, timeout=15) as result:
        return json.load(result)


def preflight():
    snapshot = {'free_bytes': {path: shutil.disk_usage(path).free for path in ('/tmp', '/srv/ai')},
                'queue': get('/queue'), 'system': get('/system_stats')}
    if min(snapshot['free_bytes'].values()) < 2 * 1024**3:
        raise RuntimeError('Free space below 2 GiB')
    queue = snapshot['queue']
    if not all(isinstance(queue.get(name), list) for name in ('queue_running', 'queue_pending')):
        raise RuntimeError('Gateway queue state is unavailable')
    if queue['queue_running'] or queue['queue_pending']:
        raise RuntimeError('Gateway queue is occupied')
    return snapshot


async def call(session, tool, args=None):
    response = await session.call_tool(tool, args or {})
    if response.structured_content:
        return response.structured_content
    return {'is_error': response.is_error, 'content': [block.text for block in response.content
                                                       if block.type == 'text']}


def prepare(job):
    folder = job / 'fixtures' / 'phase129'
    folder.mkdir(exist_ok=True)
    for name in ('target', 'appearance', 'detail', 'mask'):
        size = 64 if name == 'detail' else 512
        pic = Image.new('L' if name == 'mask' else 'RGB', (size, size), 0 if name == 'mask' else '#283342')
        draw = ImageDraw.Draw(pic)
        if name == 'mask':
            draw.rectangle((128, 128, 383, 383), fill=255)
        else:
            draw.rounded_rectangle((size//4, size//5, size*3//4, size*4//5), 10,
                                   fill='#ffd132' if name == 'appearance' else '#06bce8')
            draw.rectangle((size*5//8, size//4, size*7//8, size//3), fill='#e93758')
        pic.save(folder / (name + '.png'))
    return {p.stem: {'path': str(p.relative_to(job)), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in folder.glob('*.png')}


def cases(fixture, job):
    pins = prepare(job)
    target = pins['target']['path']
    appearance = pins['appearance']['path']
    prompt = 'A teal mechanical toy with a red tab on a dark background, studio image'
    native = dict(target_path=target, generation_mask=pins['mask'], prompt=prompt, seed=42, steps=4)
    yield 'solid_color', 'solid_color', {'color': '#336699'}
    yield 'upscale_detail', 'upscale_detail', {'source': pins['detail']}
    yield 'text_to_image', 'text_to_image', dict(prompt=prompt, seed=42, steps=4, width=256, height=256)
    yield 'image_to_image', 'image_to_image', dict(prompt=prompt, seed=42, steps=4, width=256, height=256,
                                                  source=pins['detail'], denoise=0.75)
    yield 'multi_reference_generate', 'multi_reference_generate', dict(
        prompt=prompt, seed=42, steps=4, references=[dict(role=role, **pins[role])
                                                    for role in ('target', 'appearance')])
    yield 'qwen_reference', 'qwen_reference', dict(target_path=target, reference_paths=[appearance, target],
                                                 prompt=prompt, seed=42, steps=4)
    yield 'masked_inpaint', 'masked_inpaint', native
    yield 'reference_inpaint', 'reference_inpaint', dict(native, reference_paths=[appearance])
    for kind, variants in fixture['structure_control'].items():
        for variant, data in variants.items():
            settings = dict(data['comfy_generate_arguments'])
            for key in ('action', 'workflow_id', 'submission_key'):
                settings.pop(key)
            yield f'{kind}-{variant}', 'structure_control', settings
            if variant == 'a':
                yield f'{kind}-zero', 'structure_control', dict(settings, control=dict(settings['control'],
                                                                                       strength=0.0))


async def main():
    run_file = root / 'run.json'
    if not run_file.exists():
        async with streamable_http_client(validation_endpoint(mcp)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                put(root / 'bootstrap-tools.json', (await session.list_tools()).model_dump(mode='json'))
                put(run_file, await call(session, 'open_validation_run'))
    run = load(run_file)
    job = job_root(run)
    async with streamable_http_client(validation_endpoint(run['endpoint'])) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            put(root / 'tools.json', (await session.list_tools()).model_dump(mode='json'))
            context = await call(session, 'get_context', {'detail': 'full'})
            if context.get('binding', {}).get('environment') != 'validation':
                raise RuntimeError('The selected Character MCP binding is not validation')
            put(root / 'context.json', context)
            fixture = await call(session, 'get_fixture_manifest')
            if fixture.get('run_id') != run['run_id']:
                raise RuntimeError('Fixture and disposable run IDs differ')
            put(root / 'fixture.json', fixture)
            if not job.is_dir():
                raise RuntimeError('Use the isolated validation storage directory under the evidence root')
            for name, workflow, settings in cases(fixture, job):
                case = root / name
                case.mkdir(exist_ok=True)
                final = case / 'result.json'
                if final.exists():
                    continue
                key = str(uuid5(NAMESPACE_URL, f'phase129/{run["run_id"]}/{name}'))
                request = dict(action='submit', submission_key=key, workflow_id=workflow, **settings)
                status = dict(action='status', submission_key=key)
                submitted = case / 'arguments.json'
                started = time.monotonic()
                if submitted.exists():
                    result = await call(session, 'comfy_generate', status)
                else:
                    put(case / 'preflight.json', preflight())
                    put(submitted, request)
                    result = await call(session, 'comfy_generate', request)
                    put(case / 'submission.json', result)
                accepted = {'queued', 'running', 'submitted', 'pending', 'submitting', 'received'}
                while result.get('status') in accepted and time.monotonic() - started < 900:
                    await asyncio.sleep(3)
                    result = await call(session, 'comfy_generate', status)
                    put(case / 'latest.json', result)
                if result.get('status') in accepted | {'busy', 'ambiguous', 'unavailable', 'output_error'}:
                    put(case / 'latest.json', result)
                    raise RuntimeError(f'{name} remains unresolved, recover by submission key {key}')
                put(final, result)
                put(case / 'timing.json', {'observer_seconds': time.monotonic() - started})
                print(name, result.get('status'), str(result)[:320], flush=True)


if __name__ == '__main__':
    with qualification_lock():
        asyncio.run(main())
