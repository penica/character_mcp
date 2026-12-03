"""Build offline FLUX.2 reference-conditioning candidates for synthetic review."""

import argparse
import json
import re
from pathlib import Path


def build_graph(prompt, seed, reference=None):
    """Use a prepared 512×512 RGB map or omit it for the matched text baseline."""
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if reference is not None and not re.fullmatch(r"synthetic_[A-Za-z0-9_-]+\.png", reference):
        raise ValueError("reference must be a synthetic_*.png basename")

    graph = {}

    def add(node_id, class_type, **inputs):
        graph[node_id] = {"class_type": class_type, "inputs": inputs,
                          "_meta": {"title": node_id.replace("_", " ").capitalize()}}
        return [node_id, 0]

    model = add("load_diffusion_model", "UNETLoader",
                unet_name="flux-2-klein-base-9b-fp8.safetensors", weight_dtype="default")
    clip = add("load_text_encoder", "CLIPLoader",
               clip_name="qwen_3_8b_fp8mixed.safetensors", type="flux2", device="default")
    vae = add("load_vae", "VAELoader", vae_name="full_encoder_small_decoder.safetensors")
    positive = add("encode_prompt", "CLIPTextEncode", clip=clip, text=prompt)
    negative = add("encode_empty_prompt", "CLIPTextEncode", clip=clip, text="")
    if reference is not None:
        image = add("load_reference_map", "LoadImage", image=reference)
        latent = add("encode_reference_map", "VAEEncode", pixels=image, vae=vae)
        positive = add("attach_positive_reference", "ReferenceLatent",
                       conditioning=positive, latent=latent)
        negative = add("attach_negative_reference", "ReferenceLatent",
                       conditioning=negative, latent=latent)

    canvas = add("create_canvas", "EmptyFlux2LatentImage", width=512, height=512, batch_size=1)
    sigmas = add("schedule_denoising", "Flux2Scheduler", width=512, height=512, steps=12)
    sampler = add("select_sampler", "KSamplerSelect", sampler_name="euler")
    guider = add("guide_sampling", "CFGGuider", model=model, positive=positive,
                 negative=negative, cfg=5.0)
    noise = add("seed_noise", "RandomNoise", noise_seed=seed)
    samples = add("sample_canvas", "SamplerCustomAdvanced", noise=noise, guider=guider,
                  sampler=sampler, sigmas=sigmas, latent_image=canvas)
    pixels = add("decode_canvas", "VAEDecode", samples=samples, vae=vae)
    add("preview_candidate", "PreviewImage", images=pixels)
    return graph


def readiness(graph, object_info):
    """Report registered classes, required inputs and static selector mismatches."""
    findings = []
    for node in graph.values():
        class_type = node["class_type"]
        schema = object_info.get(class_type)
        if schema is None:
            findings.append(f"Missing node {class_type}")
            continue
        required = schema["input"]["required"]
        for field in required.keys() - node["inputs"].keys():
            findings.append(f"Missing input {class_type}.{field}")
        fields = required | schema["input"].get("optional", {})
        for field, value in node["inputs"].items():
            if field not in fields:
                findings.append(f"Unknown input {class_type}.{field}")
                continue
            selector, *metadata = fields[field]
            if selector == "COMBO":
                selector = metadata[0]["options"]
            if isinstance(selector, list) and value not in selector and class_type != "LoadImage":
                findings.append(f"Unavailable selection {class_type}.{field} = {value}")
    return sorted(set(findings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("object_info", type=Path)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reference", help="Prepared synthetic PNG basename. Omit for baseline.")
    args = parser.parse_args()
    graph = build_graph(args.prompt, args.seed, args.reference)
    findings = readiness(graph, json.loads(args.object_info.read_bytes()))
    if findings:
        parser.exit(1, "\n".join(findings) + "\n")
    print(json.dumps(graph, indent=2))


if __name__ == "__main__":
    main()
