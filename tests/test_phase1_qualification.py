"""Install-free checks for fixture analysis and the serialized preflight."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'phase1-qualification'))
try:
    from collect import graph_models, iou, observed_memory
    from measure import contour_metrics
    from run import preflight
finally:
    sys.path.pop(0)


class Phase1QualificationTest(unittest.TestCase):
    def test_preflight_rejects_bad_queue_busy_queue_and_low_disk(self):
        for queue, free, expected in [
            ({}, 3 * 1024**3, 'unavailable'),
            ({'queue_running': [], 'queue_pending': [1]}, 3 * 1024**3, 'occupied'),
            ({'queue_running': [], 'queue_pending': []}, 1024**3, 'Free space'),
        ]:
            with self.subTest(queue=queue, free=free),                     patch('run.get', side_effect=[queue, {}]),                     patch('run.shutil.disk_usage', return_value=type('Disk', (), {'free': free})()):
                with self.assertRaisesRegex(RuntimeError, expected):
                    preflight()

    def test_contour_discriminates_shape_order_from_alignment(self):
        image = Image.new('L', (512, 512))
        draw = ImageDraw.Draw(image)
        draw.ellipse((120, 176, 280, 336), fill=255)
        draw.rectangle((328, 176, 488, 336), fill=255)
        score = contour_metrics(image, shifted=True)['order_iou']
        self.assertEqual(score['circle_left'], 1)
        self.assertLess(score['circle_right'], 0.8)
        self.assertLess(contour_metrics(image)['order_iou']['circle_left'], 0.65)
        self.assertIsNone(iou([0, 0], [0, 0]))

    def test_memory_is_a_sampled_device_peak_in_the_execution_window(self):
        start = int(datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp() * 1000)
        history = {'status': {'messages': [
            ['execution_start', {'timestamp': start}],
            ['execution_success', {'timestamp': start + 2000}],
        ]}}
        samples = [{'Timestamp': clock, 'memory.used (MiB)': value} for clock, value in (
            ('23:59:59.999', '99'), ('00:00:00.500', '1'), ('00:00:01.500', '4'), ('00:00:02.500', '55'),
        )]
        self.assertEqual(observed_memory(history, samples), {
            'samples': 2, 'process_independent_vram_peak_sample_mib': 4.0, 'period_seconds': 1,
        })
        self.assertIsNone(observed_memory(history, []))

    def test_selected_model_names_include_patch_and_lora(self):
        graph = {
            'a': {'class_type': 'ModelPatchLoader', 'inputs': {'name': 'patch.safetensors'}},
            'b': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'lora_name': 'angle.safetensors'}},
            'c': {'class_type': 'SaveImage', 'inputs': {'name': 'ignored'}},
        }
        self.assertEqual(graph_models(graph), ['angle.safetensors', 'patch.safetensors'])
