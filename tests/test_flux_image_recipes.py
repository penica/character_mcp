import unittest

from flux_image_recipes import build_img2img_graph, build_multi_reference_graph


def inputs(graph, node_id, class_type):
    node = graph[node_id]
    if node["class_type"] != class_type:
        raise AssertionError(f"Expected {class_type} at {node_id}")
    return node["inputs"]


class FluxImageRecipeTests(unittest.TestCase):
    def setUp(self):
        self.target = {"role": "target", "upload_name": "canvas.png"}
        self.appearance = {"role": "appearance", "upload_name": "swatch.png"}
        self.references = [self.target, self.appearance]

    def test_img2img_source_and_denoise_reach_sampler(self):
        base = dict(source_upload_name="source.png", prompt="Change the color", width=512, height=768, seed=42, steps=16)
        graph = build_img2img_graph("job", denoise=0.25, **base)
        sampler = inputs(graph, "75:64", "SamplerCustomAdvanced")
        self.assertEqual(sampler["latent_image"], ["78", 0])
        self.assertEqual(inputs(graph, "78", "VAEEncode"), {"pixels": ["77", 0], "vae": ["75:72", 0]})
        self.assertEqual(inputs(graph, "77", "ImageScale")["image"], ["76", 0])
        self.assertEqual(inputs(graph, "76", "LoadImage")["image"], "source.png")
        self.assertEqual(sampler["sigmas"], ["79", 1])
        self.assertEqual(inputs(graph, "79", "SplitSigmasDenoise"), {"sigmas": ["75:62", 0], "denoise": 0.25})
        scheduler = inputs(graph, "75:62", "Flux2Scheduler")
        scale = graph["77"]["inputs"]
        for axis, value in (("width", 512), ("height", 768)):
            self.assertEqual(scheduler[axis], scale[axis])
            self.assertEqual(inputs(graph, scale[axis][0], "PrimitiveInt")["value"], value)
        self.assertEqual(scheduler["steps"], 16)
        self.assertEqual(inputs(graph, "75:73", "RandomNoise")["noise_seed"], 42)
        self.assertEqual(inputs(graph, "75:74", "CLIPTextEncode")["text"], "Change the color")
        self.assertEqual(inputs(graph, "75:65", "VAEDecode")["samples"], ["75:64", 0])
        self.assertEqual(inputs(graph, "9", "SaveImage"), {"images": ["75:65", 0], "filename_prefix": "job"})
        self.assertTrue(all(node["class_type"] != "EmptyFlux2LatentImage" for node in graph.values()))
        changed = build_img2img_graph("job", denoise=1, **base)
        graph["79"]["inputs"]["denoise"] = 1.0
        self.assertEqual(changed, graph)

    def test_two_independent_reference_latents_feed_both_conditioning_branches(self):
        graph = build_multi_reference_graph("job", references=self.references, prompt="Use the swatch color")
        guider = inputs(graph, "75:63", "CFGGuider")
        for branch, first, second, text_node in (
            ("positive", "75:124", "75:126", "75:74"),
            ("negative", "75:122", "75:127", "75:67"),
        ):
            self.assertEqual(guider[branch], [second, 0])
            self.assertEqual(inputs(graph, second, "ReferenceLatent"), {
                "conditioning": [first, 0], "latent": ["75:125", 0],
            })
            self.assertEqual(inputs(graph, first, "ReferenceLatent"), {
                "conditioning": [text_node, 0], "latent": ["75:123", 0],
            })
        self.assertEqual(inputs(graph, "75:123", "VAEEncode")["pixels"], ["75:80", 0])
        self.assertEqual(inputs(graph, "75:80", "ImageScaleToTotalPixels")["image"], ["76", 0])
        self.assertEqual(inputs(graph, "75:125", "VAEEncode")["pixels"], ["81", 0])
        sampler = inputs(graph, "75:64", "SamplerCustomAdvanced")
        self.assertEqual(sampler["guider"], ["75:63", 0])
        self.assertEqual(sampler["latent_image"], ["75:66", 0])
        canvas = inputs(graph, "75:66", "EmptyFlux2LatentImage")
        self.assertEqual((canvas["width"], canvas["height"]), (["75:100", 0], ["75:100", 1]))
        self.assertEqual(inputs(graph, "75:100", "GetImageSize")["image"], ["75:80", 0])

    def test_swapping_references_swaps_uploads_and_prompt_roles_only(self):
        prompt = "Make an edit"
        graph = build_multi_reference_graph("job", references=self.references, prompt=prompt)
        reverse = build_multi_reference_graph("job", references=self.references[::-1], prompt=prompt)
        self.assertEqual(inputs(graph, "76", "LoadImage")["image"], "canvas.png")
        self.assertEqual(inputs(graph, "81", "LoadImage")["image"], "swatch.png")
        self.assertEqual(inputs(graph, "75:74", "CLIPTextEncode")["text"], (
            "The first image is the target canvas. The second image is the appearance reference.\n\nMake an edit"
        ))
        self.assertEqual(inputs(reverse, "76", "LoadImage")["image"], "swatch.png")
        self.assertEqual(inputs(reverse, "81", "LoadImage")["image"], "canvas.png")
        self.assertEqual(inputs(reverse, "75:74", "CLIPTextEncode")["text"], (
            "The first image is the appearance reference. The second image is the target canvas.\n\nMake an edit"
        ))
        differing_nodes = {node_id for node_id in graph if graph[node_id] != reverse[node_id]}
        self.assertEqual(differing_nodes, {"76", "81", "75:74"})
        replacement = {"role": "appearance", "upload_name": "new-swatch.png"}
        replaced = build_multi_reference_graph("job", references=[self.target, replacement], prompt=prompt)
        self.assertEqual({node_id for node_id in graph if graph[node_id] != replaced[node_id]}, {"81"})

    def test_rejects_bad_counts_roles_duplicate_uploads_and_nested_settings(self):
        for references in (
            [], [self.target], [*self.references, self.target], tuple(self.references),
            [self.target, dict(self.appearance, role="pose")],
            [self.target, dict(self.appearance, role="target")],
            [self.target, dict(self.appearance, upload_name="canvas.png")],
            [self.target, dict(self.appearance, upload_name="../swatch.png")],
            [self.target, dict(self.appearance, weight=0.8)],
            [self.target, dict(self.appearance, crop=[0, 0, 256, 256])],
            [self.target, {"role": "appearance"}],
        ):
            with self.subTest(references=references), self.assertRaises(ValueError):
                build_multi_reference_graph("job", references=references, prompt="Edit")

    def test_rejects_invalid_img2img_values(self):
        base = dict(source_upload_name="source.png", prompt="Edit")
        for settings in (
            {"denoise": 0}, {"denoise": 0.01}, {"denoise": 1.1}, {"denoise": True},
            {"denoise": float("nan")}, {"denoise": 0.5, "steps": 1},
            {"denoise": float("inf")}, {"width": 513}, {"height": 2048},
            {"source_upload_name": "/source.png"}, {"seed": -1}, {"seed": 2**64},
            {"steps": 21}, {"steps": True}, {"prompt": " "}, {"prompt": "é" * 4097},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                build_img2img_graph("job", **(base | settings))
        with self.assertRaises(ValueError):
            build_img2img_graph("../job", **base)

    def test_rejects_unsupported_settings_on_each_recipe(self):
        for name, value in (("sampler", "dpmpp_2m"), ("scheduler", "normal"), ("guidance", 4), ("mask", "mask.png")):
            with self.subTest(name=name), self.assertRaises(TypeError):
                build_img2img_graph("job", source_upload_name="source.png", prompt="Edit", **{name: value})
        for name, value in (("denoise", 0.5), ("width", 512), ("reference_weight", 1)):
            with self.subTest(name=name), self.assertRaises(TypeError):
                build_multi_reference_graph("job", references=self.references, prompt="Edit", **{name: value})
