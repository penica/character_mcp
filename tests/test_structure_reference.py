import unittest

from structure_reference import build_graph, readiness


class StructureReferenceTest(unittest.TestCase):
    def test_reference_conditions_both_branches_and_canvas_stays_independent(self):
        baseline = build_graph("A mannequin", 42)
        candidate = build_graph("A mannequin", 42, "synthetic_pose_a.png")
        added = candidate.keys() - baseline.keys()
        self.assertEqual(len(added), 4)
        for node in baseline.keys() - {"guide_sampling"}:
            self.assertEqual(baseline[node], candidate[node])
        for branch in ("positive", "negative"):
            ref_id, _ = candidate["guide_sampling"]["inputs"][branch]
            ref = candidate[ref_id]
            self.assertEqual(ref["class_type"], "ReferenceLatent")
            self.assertEqual(ref["inputs"]["latent"], ["encode_reference_map", 0])
            self.assertEqual(ref["inputs"]["conditioning"], baseline["guide_sampling"]["inputs"][branch])
        self.assertEqual(candidate["encode_reference_map"]["inputs"]["pixels"], ["load_reference_map", 0])
        self.assertEqual(candidate["sample_canvas"]["inputs"]["latent_image"], ["create_canvas", 0])

    def test_snapshot_findings(self):
        graph = build_graph("A mannequin", 42, "synthetic_pose_a.png")
        catalog = {
            node["class_type"]: {"input": {"required": {
                key: ["ANY"] for key in node["inputs"]
            }}}
            for node in graph.values()
        }
        loader = catalog["UNETLoader"]["input"]["required"]
        loader["unet_name"] = [["flux-2-klein-base-9b-fp8.safetensors"]]
        catalog["LoadImage"]["input"]["required"]["image"] = ["COMBO", {"options": []}]
        self.assertEqual(readiness(graph, catalog), [])
        loader["unet_name"] = [[]]
        del catalog["ReferenceLatent"]
        self.assertEqual(readiness(graph, catalog), [
            "Missing node ReferenceLatent",
            "Unavailable selection UNETLoader.unet_name = flux-2-klein-base-9b-fp8.safetensors",
        ])

    def test_rejects_nonfixture_paths_and_invalid_seeds(self):
        with self.assertRaises(ValueError):
            build_graph("Prompt", 42, "../synthetic_pose_a.png")
        with self.assertRaises(ValueError):
            build_graph("Prompt", -1)
