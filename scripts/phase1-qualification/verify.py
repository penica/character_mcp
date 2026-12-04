"""Fresh MCP readback of stored recipes, readiness and external mask proposals."""
import asyncio
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageChops, ImageDraw

from collect import RECIPE_CASES, segmentation_metrics
from run import call, job_root, load, put, root, validation_endpoint


def stage(job, name, raw):
    path = job / 'fixtures' / 'phase129' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != raw:
        raise ValueError(f'Existing staged bytes differ: {name}')
    if not path.exists():
        with path.open('xb') as handle:
            handle.write(raw)
    return {'path': str(path.relative_to(job)), 'sha256': sha256(raw).hexdigest()}


async def inspect(session, pin, *, pixels=None, mode='decoded'):
    result = await call(session, 'inspect_file', dict(root='job', path=pin['path'],
                                                     expected_sha256=pin['sha256'], preview=False,
                                                     pixels=pixels, mode=mode))
    if result.get('sha256') != pin['sha256']:
        raise ValueError(f'MCP readback failed: {result}')
    return result


def revise_selection(image):
    corrected = image.convert('L').point(lambda value: 255 if value >= 128 else 0)
    draw = ImageDraw.Draw(corrected)
    draw.line([(119, 162), (70, 100), (162, 100)], width=5, fill=255)
    draw.ellipse((318, 203, 384, 310), fill=0)
    return corrected


async def mask_handoffs(session, job):
    source = stage(job, 'segmentation-source.png', (root / 'inputs' / 'segmentation.png').read_bytes())
    await inspect(session, source)
    # The disposable preview has its own manually chosen region and exclusion.
    permission_record = root / 'manual-permission.json'
    if permission_record.exists():
        groups = load(permission_record)
    else:
        existing = sorted((root / 'extra').glob('*/mask-handoff.json'))
        if existing:
            groups = load(existing[0])['manual_permission']
        else:
            groups = await call(session, 'build_edit_mask', {
                'source_path': source['path'],
                'editable': [{'polygon': [[80, 120], [340, 120], [340, 400], [80, 400]]}],
                'exclusions': [{'polygon': [[135, 212], [193, 212], [193, 275], [135, 275]]}],
            })
        if 'mask_path' in groups.get('paths', groups):
            put(permission_record, groups)
    permission_result = groups.get('paths', groups)
    if 'mask_path' not in permission_result:
        raise ValueError(f'Permission mask creation failed: {groups}')
    permission_path = permission_result['mask_path']
    exclusions_path = permission_result['exclusions_path']
    permission = Image.open(job / permission_path).convert('L')
    exclusions = Image.open(job / exclusions_path).convert('L')
    oracle = Image.open(root / 'inputs' / 'segmentation-oracle.png')
    for kind in ('sam', 'birefnet'):
        case = root / 'extra' / kind
        original = case / 'output-1.png'
        if not original.exists():
            continue
        model_mask = stage(job, f'{kind}-selection.png', original.read_bytes())
        await inspect(session, model_mask, pixels=[[350, 255], [95, 100], [48, 355]])
        corrected = revise_selection(Image.open(original))
        corrected.save(case / 'corrected.png')
        bounded = ImageChops.multiply(ImageChops.multiply(corrected, permission), ImageChops.invert(exclusions))
        bounded.save(case / 'bounded-selection.png')
        if ImageChops.multiply(bounded, ImageChops.invert(permission)).getbbox():
            raise ValueError('Corrected opacity exceeds permission')
        if ImageChops.multiply(bounded, exclusions).getbbox():
            raise ValueError('Corrected opacity overlaps a hard exclusion')
        opacity = stage(job, f'{kind}-bounded.png', (case / 'bounded-selection.png').read_bytes())
        await inspect(session, opacity)
        preview = await call(session, 'protected_edit', {
            'stage': 'preview', 'base_path': source['path'], 'mask_path': permission_path,
            'exclusions_path': exclusions_path, 'opacity_path': opacity['path'], 'color': '#7645B4',
            'include_overlay': False, 'save_review_receipt': True,
            'request_id': str(uuid5(NAMESPACE_URL, f'phase129/{job.parent.name}/{kind}/preview')),
        })
        if not preview.get('review_id'):
            raise ValueError(f'Mask preview failed: {preview}')
        put(case / 'mask-handoff.json', {'source': source, 'model_selection': model_mask, 'opacity': opacity,
                                        'manual_permission': groups, 'preview': preview,
                                        'corrected_measures': segmentation_metrics(corrected, oracle)})


async def main():
    run = load(root / 'run.json')
    job = job_root(run)
    async with streamable_http_client(validation_endpoint(run['endpoint'])) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            fixture = await call(session, 'get_fixture_manifest')
            if fixture.get('run_id') != run['run_id']:
                raise RuntimeError('Fixture and disposable run IDs differ')
            status_checks = {}
            for workflow, name in RECIPE_CASES.items():
                path = root / name / 'result.json'
                if not path.exists():
                    continue
                old = load(path)
                current = await call(session, 'comfy_generate',
                                     {'action': 'status', 'submission_key': old['submission_key']})
                if old.get('outputs') != current.get('outputs') or old.get('prompt_id') != current.get('prompt_id'):
                    raise ValueError(f'Fresh status differs for {workflow}')
                for pin in current.get('outputs', []):
                    await inspect(session, pin, mode='hash')
                status_checks[workflow] = dict(prompt_id=current['prompt_id'], status=current['status'])
            readiness_bytes = (root / 'readiness.json').read_bytes()
            readiness = stage(job, f'generation-readiness-{sha256(readiness_bytes).hexdigest()[:16]}.json',
                              readiness_bytes)
            await inspect(session, readiness)
            put(root / 'fresh-readback.json', {'status_checks': status_checks, 'readiness': readiness})
            await mask_handoffs(session, job)


if __name__ == '__main__':
    asyncio.run(main())
