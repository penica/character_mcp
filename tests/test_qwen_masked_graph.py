import unittest

from PIL import Image

from qwen_masked_graph import build_graph, validate_working_images


class QwenMaskedGraphTests(unittest.TestCase):
    def test_graph_routes_mask_to_sampling_and_reference_to_conditioning(self):
        graph = build_graph(
            target="target.png", generation_mask="mask.png", visual_reference="reference.png",
            prompt="Use the second image as a swatch.", negative_prompt="texture", seed=87,
        )
        self.assertEqual(graph["load_mask"]["inputs"]["image"], "mask.png")
        self.assertEqual(graph["mask"]["inputs"], {"image": ["load_mask", 0], "channel": "red"})
        self.assertEqual(graph["source"]["inputs"]["pixels"], ["target", 0])
        self.assertEqual(graph["masked"], {
            "class_type": "SetLatentNoiseMask", "inputs": {"samples": ["source", 0], "mask": ["mask", 0]},
        })
        condition = graph["condition"]["inputs"]
        self.assertEqual(condition["resolution"], 0)
        self.assertEqual(condition["images.image_1"], ["target", 0])
        self.assertEqual(condition["images.image_2"], ["reference", 0])
        self.assertEqual(graph["reference"]["inputs"]["image"], "reference.png")
        sample = graph["sample"]["inputs"]
        self.assertEqual(sample["latent_image"], ["masked", 0])
        self.assertEqual(sample["positive"], ["condition", 0])
        self.assertEqual(sample["negative"], ["condition", 1])
        self.assertEqual(graph["decode"]["inputs"]["samples"], ["sample", 0])
        self.assertEqual(graph["preview"], {"class_type": "PreviewImage", "inputs": {"images": ["decode", 0]}})

    def test_working_geometry_and_polarity(self):
        target = Image.new("RGB", (64, 32))
        reference = Image.new("RGB", (32, 64))
        mask = Image.new("L", target.size)
        validate_working_images(target, mask, reference)
        mask.putpixel((0, 0), 255)
        validate_working_images(target, mask, reference)

        mask.putpixel((0, 0), 128)
        with self.assertRaisesRegex(ValueError, "binary"):
            validate_working_images(target, mask, reference)
        with self.assertRaisesRegex(ValueError, "target's working size"):
            validate_working_images(target, Image.new("L", reference.size), reference)
        with self.assertRaisesRegex(ValueError, "grayscale"):
            validate_working_images(target, Image.new("RGBA", target.size), reference)
        with self.assertRaisesRegex(ValueError, "multiples of 32"):
            validate_working_images(target, mask, Image.new("RGB", (33, 64)))
