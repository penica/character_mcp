"""Run #53's r03 review, existing-run continuation or disposable developer exercise."""

import argparse
from base64 import b64decode
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2

ROOT = Path(__file__).resolve().parent
SYNTHETIC_CONSENT = "SYNTHETIC TEST CONSENT for this disposable developer fixture only. No owner decision."


def require(condition, evidence):
    if not condition:
        raise RuntimeError(evidence)


def pin(value):
    return {key: value[key] for key in ("path", "sha256")}


def output(value, role="output"):
    return {"path": value[f"{role}_path"], "sha256": value[f"{role}_sha256"]}


def socket_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def launch(stack, argv, directory, port, log):
    with log.open("ab") as stream:
        process = subprocess.Popen(argv, cwd=directory, stdout=stream, stderr=stream,
                                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))

    def stop():
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    stack.callback(stop)
    for _ in range(300):
        require(process.poll() is None, f"Process stopped. See {log}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return process, stop
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Process did not start. See {log}")


class MCP:
    def __init__(self, client, endpoint, report):
        self.client = client
        self.endpoint = endpoint
        self.report = report
        self.headers = {"Accept": "application/json, text/event-stream"}
        self.index = 0
        self.report["protocol"]["initialize"] += 1
        response = self.post("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "r03-rehearsal", "version": "1"},
        })
        self.headers.update({
            "Mcp-Session-Id": response.headers["Mcp-Session-Id"],
            "MCP-Protocol-Version": response.json()["result"]["protocolVersion"],
        })
        self.post("notifications/initialized", {}, notify=True)
        self.report["protocol"]["tools/list"] += 1
        self.tools = self.post("tools/list", {}).json()["result"]["tools"]
        report["inventories"][urlsplit(endpoint).path] = self.tools

    def post(self, method, params, *, notify=False):
        self.index += 1
        data = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            data["id"] = self.index
        response = self.client.post(self.endpoint, json=data, headers=self.headers)
        response.raise_for_status()
        return response

    def call(self, tool, args=None, *, phase="review", kind="workflow", negative=False, lost=False, save_image=None):
        event = {"phase": phase, "kind": kind, "tool": tool, "negative": negative,
                 "arguments": args or {}}
        self.report["calls"].append(event)
        try:
            response = self.post("tools/call", {"name": tool, "arguments": args or {}})
        except httpx2.TransportError:
            event["transport_lost"] = True
            if lost:
                return None
            raise
        require(not lost, "Expected transport disconnect after seal")
        envelope = response.json()
        result = envelope.get("result") or {}
        body = result.get("structuredContent") or {}
        event.update({"wire_bytes": len(response.content), "response": body,
                      "base64_image_bytes": sum(len(block["data"]) for block in result.get("content", [])
                                                if block["type"] == "image")})
        if save_image:
            blocks = [block for block in result.get("content", []) if block["type"] == "image"]
            require(len(blocks) == 1, "Expected exactly one review image")
            save_image.write_bytes(b64decode(blocks[0]["data"], validate=True))
        if negative and (result.get("isError") or "error" in envelope):
            event["error"] = result.get("content") or envelope["error"]
            return body
        require("error" not in envelope and not result.get("isError"), envelope)
        return body

    def forward(self, call, **options):
        return self.call(call.get("name") or call["tool"], call.get("arguments"), **options)

    def inspect(self, ref, *, root="job", phase="review", **options):
        return self.call("inspect_file", {"root": root, "preview": False, "path": ref["path"],
                                         "expected_sha256": ref["sha256"], **options},
                         phase=phase, kind="verification")


def probe_tiles(mcp, fixture, proposed, base):
    oracle = fixture["oracle"]
    inputs = fixture["inputs"]
    probe = oracle["tolerance_probe"]

    def compare(source, comparison, *, count, maximum, bbox=None, analyzed=1572864, covered=1572864, **options):
        report = mcp.call("analyze_image_region", {"source": pin(source), "comparison": pin(comparison),
                          "save_report": True, **options}, phase="tiles", kind="verification")
        diff = report["difference"]
        require(report["covered_pixels"] == covered and report["analyzed_pixels"] == analyzed
                and sum(tile["covered_pixels"] for tile in report["tiles"]) == covered
                and sum(tile["analyzed_pixels"] for tile in report["tiles"]) == analyzed
                and diff["exact_mismatch_count"] == count and diff["max_delta"] == maximum
                and diff["bbox"] == bbox, report)
        reopened = mcp.inspect(report["report"], phase="tiles")
        require(reopened["json"]["difference"] == diff, reopened)
        return report

    compare(base, proposed, count=oracle["changed_rgb_pixels"], maximum=200, bbox=oracle["changed_box"])
    compare(proposed, oracle["ref"], count=0, maximum=0)
    seam = compare(oracle["ref"], inputs["comparison_probe"], count=5, maximum=7, bbox=probe["bbox"],
                   component_limit=2)
    require([(r["count"], r["bbox"]) for r in seam["components"]["items"]] ==
            [(r["pixels"], r["box"]) for r in probe["components"]], seam)
    seam_top, seam_bottom = probe["components"][0]["box"][1::2]
    width = oracle["box"][2]
    strip = compare(oracle["ref"], inputs["comparison_probe"], count=4, maximum=1,
                    bbox=probe["components"][0]["box"], covered=width * (seam_bottom - seam_top),
                    analyzed=width * (seam_bottom - seam_top),
                    box=[0, seam_top, width, seam_bottom], component_limit=1)
    require(strip["components"]["items"] == [seam["components"]["items"][0]], strip)
    unmasked = compare(oracle["ref"], inputs["comparison_probe"], count=5, maximum=7,
                       bbox=[800, 1100, 801, 1101], tolerance=1)
    masked = compare(oracle["ref"], inputs["comparison_probe"], count=2, maximum=1,
                     analyzed=probe["masked_covered"], mask=inputs["masked_roi"], tolerance=1)
    require(unmasked["difference"]["mismatch_count"] == 1 and masked["difference"]["mismatch_count"] == 0,
            "Tolerance probe mismatch")


def prepare_inputs(mcp, fixture):
    calls, inputs = fixture["calls"], fixture["inputs"]
    oracle = mcp.inspect(fixture["oracle"]["ref"], phase="discover", pixels=calls["inspect_oracle"]["pixels"])
    require(oracle["image"]["pixel_sha256"] == fixture["oracle"]["pixel_sha256"], oracle)
    expected_samples = [(sample["xy"], sample["rgba"]) for sample in fixture["oracle"]["samples"].values()]
    require([([sample["x"], sample["y"]], sample["value"]) for sample in oracle["image"]["samples"]] == expected_samples, oracle)
    stage = mcp.call("stage_project_inputs", calls["stage"], phase="stage")
    staged = mcp.call("stage_project_inputs", stage["write_arguments"], phase="stage")
    require(mcp.call("stage_project_inputs", stage["write_arguments"], phase="stage") == staged, staged)
    refs = {row["role"]: pin(row["ref"]) for row in staged["inputs"]}
    require(list(refs) == list(fixture["project_refs"]) and all(
        ref["sha256"] == fixture["project_refs"][role]["sha256"] for role, ref in refs.items()
    ), staged)
    donor = refs["primary"]
    has_comfy = any("r03_fixture" in tool["inputSchema"]["properties"]["workflow_id"].get("enum", [])
                    for tool in mcp.tools if tool["name"] == "comfy_generate")
    if has_comfy:
        key = str(uuid4())
        generation = mcp.call("comfy_generate", {
            "action": "submit", "submission_key": key, "workflow_id": "r03_fixture", "target_path": donor["path"],
        }, phase="generation")
        require(generation["inputs"][0]["sha256"] == donor["sha256"], generation)
        for _ in range(120):
            if generation["status"] != "submitted":
                break
            time.sleep(0.25)
            generation = mcp.call("comfy_generate", {"action": "status", "submission_key": key}, phase="generation")
        require(generation["status"] == "completed", generation)
        receipt = mcp.call("inspect_file", {"root": "job", "path": generation["record_path"], "preview": False},
                           phase="generation", kind="verification")
        require(receipt["json"]["prompt_id"] == generation["prompt_id"], receipt)
        donor = generation["outputs"][0]
        mcp.report["generation"] = "Completed deterministic ComfyUI RGBA fixture graph"
    else:
        mcp.report["generation"] = "Pending ComfyUI. Aligned staged donor control."
    aligned = mcp.call("align_reference", calls["alignment_geometry"] | {"source_path": donor["path"]},
                       phase="align_normalize")
    plan = mcp.call("normalize_image_color", {
        "source": output(aligned), "target": refs["base"], "source_assumption": "srgb",
    }, phase="align_normalize")
    normalized = mcp.call("normalize_image_color", plan["write_arguments"], phase="align_normalize")
    require(normalized["status"] == "verified" and
            not any(normalized[field] for field in ("changed_rgb_pixels", "max_rgb_delta", "changed_alpha_pixels")),
            normalized)
    normalized_ref = normalized["artifact"]
    actual = mcp.inspect(normalized_ref, phase="align_normalize")["image"]
    expected = mcp.inspect(inputs["aligned_donor_control"], phase="align_normalize")["image"]
    require(actual["pixel_sha256"] == expected["pixel_sha256"] and actual["png_header"]["srgb_intent"] == 0, actual)
    return refs["base"], normalized_ref


def edit_args(mcp, fixture, base, donor, mask, *, initial=False):
    inputs = fixture["inputs"]
    restoration = inputs["initial_restoration" if initial else "restoration"]
    prep = {
        "base": base, "donor": donor, "permission": output(mask, "mask"),
        "source_feature": inputs["source_feature"], "donor_feature": inputs["donor_feature"],
        "exclusions": output(mask, "exclusions"), "restoration": "solid_color",
        "external_restoration": restoration, "solid_color": "#14283c",
    }
    if initial:
        factor = inputs["duplicate_factor"]
        duplicate = mcp.call("prepare_donor", prep | {"matte": factor, "incoming_opacity": factor,
                             "samples": [fixture["geometry"]["partial_opacity"]["xy"]]},
                             phase="diagnostics", negative=True)
        sample = duplicate["opacity_diagnostics"]["samples"][0]
        require(["raw_alpha", "incoming_opacity"] in sample["repeated_attenuation"], sample)
    prepared = mcp.call("prepare_donor", prep, phase="diagnostics")
    args = prepared["next_call"]["arguments"]
    return args | {
        "opacity_path": mask["opacity_path"], "donor_feature_path": inputs["donor_feature"]["path"],
        "coverage_inspection": {
            "roi": inputs["roi"], "outgoing_sha256": inputs["source_feature"]["sha256"],
            "incoming_sha256": inputs["donor_feature"]["sha256"],
            "strands": {
                "samples": [fixture["geometry"]["partial_opacity"]["xy"]],
                "deliberate_blend": inputs["deliberate_blend"], "intentional_breaks": inputs["intentional_breaks"],
            },
        },
    }


def review(mcp, reconnect, fixture, base, donor, fault, workspace, *, developer):
    calls = fixture["calls"]
    source = {"source_path": base["path"], "recipe_version": 3}
    initial = mcp.call("build_edit_mask", source | calls["compact_mask"], phase="masks")
    initial_args = edit_args(mcp, fixture, base, donor, initial, initial=True)
    first = mcp.call("protected_edit", initial_args | {"request_id": "initial", "preview_mode": "metadata"},
                     phase="diagnostics")
    first_receipt = mcp.forward(first["inspect_receipt"], phase="diagnostics", kind="verification")["json"]
    independent = first_receipt["coverage"]["features"]["independent"]
    strands = independent["strands"]
    for found, kind in (("incoming_clipping", "incoming"), ("unresolved_outgoing", "outgoing")):
        expected = fixture["oracle"]["initial_omissions"][kind]
        observation = independent["verified"][found]["finding"]
        require(observation["pixels"] == expected["pixels"] and observation["bbox"] == expected["box"], observation)
        crop = first_receipt["preview_artifacts"][f"coverage-{found}-mask"]
        mcp.inspect(crop, phase="diagnostics")
    sample = strands["samples"][0]
    require(sample["weight"]["numerator"] == 16384 and sample["proposed"] == [100, 120, 130, 203], sample)

    if developer:
        reject_initial(mcp, reconnect, fixture, first, first_receipt)

    corrected = mcp.call("build_edit_mask", source | {"prior_definition": initial["definition_ref"],
                         "compact_revisions": calls["compact_revisions"]}, phase="masks")
    mcp.inspect(initial["definition_ref"], phase="masks")
    measure_geometry(mcp, fixture, source, corrected)
    args = edit_args(mcp, fixture, base, donor, corrected)
    request = args | {"request_id": "corrected", "preview_mode": "metadata", "include_difference": True}
    recover = {"stage": "recover_preview", "request_id": "corrected", "preview_mode": "metadata"}
    missing = mcp.call("protected_edit", recover, phase="recovery", negative=True)
    require(missing["recovery_status"] == "missing", missing)
    if fault:
        fault("request.json")
        mcp.call("protected_edit", request, phase="recovery", negative=True, lost=True)
        fault("restart")
        mcp = reconnect()
        pending = mcp.call("protected_edit", recover, phase="recovery", negative=True)
        require(pending["recovery_status"] == "pending", pending)
        mcp.report["recovered_transport_failures"] += 1
        fault("review.json")
        mcp.call("protected_edit", request, phase="recovery", lost=True)
        fault("restart")
    else:
        mcp.call("protected_edit", request, phase="recovery")
    mcp = reconnect()
    lookup = resume(mcp, fixture, phase="recovery", preview_request_id=request["request_id"])
    require(lookup["status"] == "preview_lookup_required" and lookup["next_call"]["arguments"] == recover, lookup)
    recovered = mcp.forward(lookup["next_call"], phase="recovery")
    require(recovered["recovery_status"] == "completed", recovered)
    retry = mcp.call("protected_edit", request, phase="recovery")
    require(retry["review_receipt"] == recovered["review_receipt"] and retry["apply_key"] == recovered["apply_key"], retry)
    if fault:
        mcp.report["recovered_transport_failures"] += 1
    conflict = mcp.call("protected_edit", request | {"include_difference": False}, phase="recovery", negative=True)
    require(conflict["recovery_status"] == "conflict", conflict)
    # Independent clients exercise simultaneous retries of the same sealed review.
    peers = [reconnect(), reconnect()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda peer: peer.call("protected_edit", request, phase="recovery", negative=True), peers,
        ))
    for result in results:
        for _ in range(20):
            if result["recovery_status"] != "pending":
                break
            time.sleep(0.25)
            result = mcp.call("protected_edit", recover, phase="recovery", negative=True)
        require(result["recovery_status"] == "completed", ("Concurrent preview recovery failed", result))
        require(all(result[key] == recovered[key] for key in ("review_receipt", "review_id", "apply_key")), result)
    require(recovered["delivery"]["compact"], recovered)
    light = {key: args[key] for key in ("base_path", "mask_path", "donor_path", "donor_blend", "opacity_path",
                                      "exclusions_path")}
    metadata = mcp.call("protected_edit", light | {"stage": "preview", "request_id": "delivery",
                        "preview_mode": "metadata", "include_overlay": False}, phase="recovery", negative=True)
    require(not metadata["delivery"]["compact"], metadata)
    selected = mcp.call("protected_edit", recover | {"request_id": "delivery", "preview_mode": "selected",
                        "preview_roles": ["proposed"]}, phase="recovery", negative=True)
    require(selected["review_receipt"] == metadata["review_receipt"] and not selected["delivery"]["omitted_images"],
            selected)
    receipt = mcp.forward(recovered["inspect_receipt"], phase="recovery", kind="verification")["json"]
    for artifact in receipt["preview_artifacts"].values():
        mcp.forward(artifact["inspect"], phase="recovery", kind="verification")
    proposed = receipt["preview_artifacts"]["proposed"]
    require(proposed["pixel_sha256"] == fixture["oracle"]["pixel_sha256"], proposed)
    require(all(receipt["counts"][key] == fixture["oracle"][key] for key in (
        "changed_rgb_pixels", "changed_exclusion_pixels", "changed_alpha_pixels", "changed_pixels_outside",
    )), receipt["counts"])
    probe_tiles(mcp, fixture, proposed, base)
    pending = resume(mcp, fixture, phase="review", review_receipt=recovered["review_receipt"])
    require(pending["status"] == "awaiting_owner_review" and not pending["owner_decisions"], pending)
    mcp.forward(pending["next_call"], phase="review", kind="verification", save_image=workspace / "proposed-display.png")
    approval_boundary = {
        **args, "stage": "apply", "include_difference": True, "review_id": recovered["review_id"],
        "apply_key": recovered["apply_key"], "review_receipt": recovered["review_receipt"],
    }
    mcp.report["review_stop"] = {"status": "awaiting_explicit_owner_approval", "apply_arguments_before_consent":
                                 approval_boundary, "proposed": proposed, "counts": receipt["counts"]}
    return mcp, approval_boundary


def measure_geometry(mcp, fixture, source, corrected):
    features = fixture["calls"]["compact_mask"]["compact_recipe"]["features"]
    compact = {"features": [item if item["id"] != "tip" else
                           fixture["calls"]["compact_revisions"][0]["replacement"] | {"id": "tip"}
                           for item in features]}
    neck = next(item for item in features if item["id"] == "neck")
    left, top, right, bottom = fixture["geometry"]["neck_opacity_band"]
    start, end = neck["gradient"]["start"], neck["gradient"]["end"]
    rows = []
    for y, opacity in zip(range(top, bottom), fixture["geometry"]["neck_opacity_levels"], strict=True):
        rows.append({"id": f"neck-row-{y}", "role": "editable",
                     "shape": {"stroke": [[left, y], [right - 1, y]], "width_px": 1},
                     "gradient": {"start": start, "end": end, "stops": [
                         {"position": 0, "opacity": opacity}, {"position": 1000, "opacity": opacity},
                     ]}})
    expanded = {"features": [item for item in compact["features"] if item["id"] != "neck"] + rows}
    explicit = mcp.call("build_edit_mask", source | {"compact_recipe": expanded}, phase="masks")
    for role in ("mask", "opacity", "exclusions"):
        require(explicit[f"{role}_sha256"] == corrected[f"{role}_sha256"], f"Different expanded {role} raster")
    sizes = [len(json.dumps(recipe, separators=(",", ":")).encode()) for recipe in (compact, expanded)]
    mcp.report["geometry"] = {
        "manual_entries": 0, "compact": corrected["mark_counts"], "expanded": explicit["mark_counts"],
        "compact_bytes": sizes[0], "expanded_bytes": sizes[1], "reduction_bytes": sizes[1] - sizes[0],
        "equivalence": "Exact full raster. Expanded comparison replaces the neck gradient with nine native row marks.",
    }


def resume(mcp, fixture, *, phase, negative=False, **selectors):
    binding = {key: fixture["calls"]["stage"][key] for key in ("project_id", "job_id")}
    return mcp.call("resume_protected_workflow", binding | selectors, phase=phase, kind="verification", negative=negative)


def reject_initial(mcp, reconnect, fixture, preview, receipt):
    binding = {key: fixture["calls"]["stage"][key] for key in ("project_id", "job_id")}
    candidate = {"root": "job", **pin(receipt["preview_artifacts"]["proposed"])}
    plan = mcp.call("record_edit", binding | {"record_id": "initial-diagnostics", "version": 1, "provenance": {
        "phase": "reviewed", "candidate": candidate, "review_receipt": preview["review_receipt"],
        "artistic": {"state": "rejected", "owner_decision": {
            "caller_attested": True, "owner": "Synthetic test persona", "reviewed_candidate": candidate,
            **fixture["synthetic_rejection"],
        }},
        "next_action": {"action": "correct-strands", "instruction": "Rebuild tip permission and restoration."},
    }}, phase="rejected_probe", negative=True)
    record = mcp.call("record_edit", plan["write_arguments"], phase="rejected_probe", negative=True)
    rejected = resume(reconnect(), fixture, phase="rejected_probe", negative=True, record_ref=record["record_ref"])
    require(rejected["status"] == "rejected" and rejected["next_call"] is None, rejected)


def reopen_review(mcp, fixture, receipt_ref, review_id, evidence):
    receipt = mcp.inspect(receipt_ref, phase="continuation")["json"]
    require(receipt["review_id"] == review_id, "The supplied review ID differs from the pinned receipt.")
    require(receipt["preview_artifacts"]["proposed"]["pixel_sha256"] == fixture["oracle"]["pixel_sha256"],
            "The pinned review does not match the r03 oracle.")
    approval = {"scope": "reviewed_protected_edit", "review_sha256": receipt_ref["sha256"],
                "evidence": evidence}
    state = resume(mcp, fixture, phase="continuation", review_receipt=receipt_ref, owner_approval=approval)
    require(not state["blockers"] and state["evidence"].get("review_receipt") == receipt_ref and
            state["owner_decisions"].get("apply_attestation") == approval, state)
    if state["status"] in {"ready_to_apply", "apply_interrupted"}:
        call = state["next_call"]
        args = call["arguments"]
        require((call.get("name") or call.get("tool")) == "protected_edit" and args["stage"] == "apply" and args["confirmed"] is True and
                args["review_id"] == review_id and args["review_receipt"] == receipt_ref and
                args["owner_approval"] == approval, call)
    return state


def developer_apply(mcp, reconnect, fixture, args, fault, offline):
    absent = len(mcp.report["calls"])
    mcp.call("protected_edit", args, phase="apply", negative=True)
    require("error" in mcp.report["calls"][absent], "Apply without consent was accepted")
    ready = reopen_review(reconnect(), fixture, args["review_receipt"], args["review_id"], SYNTHETIC_CONSENT)
    require(ready["status"] == "ready_to_apply", ready)
    approved = ready["next_call"]["arguments"]
    fault("intent.json")
    mcp.forward(ready["next_call"], phase="apply", lost=True)
    fault("restart")
    mcp = reconnect()
    interrupted = reopen_review(mcp, fixture, args["review_receipt"], args["review_id"], SYNTHETIC_CONSENT)
    require(interrupted["status"] == "apply_interrupted" and interrupted["next_call"] == ready["next_call"],
            interrupted)
    mcp.report["recovered_transport_failures"] += 1
    applied = mcp.forward(interrupted["next_call"], phase="apply")
    require(applied["status"] == "verified" and
            applied["output_pixel_sha256"] == fixture["oracle"]["pixel_sha256"], applied)
    mcp = reconnect()
    retried = mcp.call("protected_edit", approved, phase="apply")
    require(retried["apply_receipt"] == applied["apply_receipt"] and output(retried) == output(applied), retried)
    state = reopen_review(mcp, fixture, args["review_receipt"], args["review_id"], SYNTHETIC_CONSENT)
    post_apply(mcp, reconnect, fixture, state, offline=offline)
    mcp.report["developer_verdict"] = "Synthetic post-apply chain passed"


def post_apply(mcp, reconnect, fixture, resumed, *, offline=None):
    require(resumed["status"] == "applied" and not resumed["blockers"], resumed)
    evidence = resumed["evidence"]
    binding = {key: fixture["calls"]["stage"][key] for key in ("project_id", "job_id")}
    mcp.inspect(evidence["review_receipt"], phase="apply_readback")
    mcp.inspect(evidence["apply_receipt"], phase="apply_readback")
    candidate = evidence["candidate"]
    saved = mcp.inspect(candidate, phase="apply_readback")
    require(saved["image"]["pixel_sha256"] == fixture["oracle"]["pixel_sha256"], saved)
    replay_args = resumed["next_call"]["arguments"]
    replay = mcp.forward(resumed["next_call"], phase="replay", kind="verification")
    require(replay["metrics"]["pixel_match"] and replay["metrics"]["file_match"], replay)
    verified = mcp.call("artifact_verify_replay", replay_args | {
        "execution": "write", "expected_plan_sha256": replay["plan_sha256"],
    }, phase="replay", kind="verification")
    require(verified["status"] == "written" and verified["metrics"]["file_match"], verified)
    replay_evidence = mcp.call("inspect_file", {"root": "job", "path": verified["artifacts"]["evidence.json"],
                                              "preview": False}, phase="replay", kind="verification")
    require(replay_evidence["json"]["metrics"]["pixel_match"], replay_evidence)

    governance = fixture["governance"]
    provenance = {
        "phase": "verified", "candidate": {"root": "job", **candidate},
        "technical": {"state": "passed", "candidate": {"root": "job", **candidate},
                      "independent_verification": {"root": "job", **pin(replay_evidence)}},
        "sources": [{"role": "base", "ref": {"root": "project", **fixture["project_refs"]["base"]},
                     "authority": "synthetic fixture", "scope": "base image", "status": "supplied"}],
        "review_receipt": evidence["review_receipt"], "apply_receipt": evidence["apply_receipt"],
        "next_action": {"action": "verify-candidate", "instruction": "Recover the portable evidence and check pins."},
    }
    record_args = binding | {"record_id": "r03", "version": 1, "provenance": provenance}
    record = mcp.call("record_edit", record_args, phase="record")
    written = mcp.call("record_edit", record["write_arguments"], phase="record")
    require(written["status"] == "written", written)
    record_ref = written["record_ref"]
    rows = [{"role": item["role"], "group": "verification", "job_path": item["ref"]["path"],
             "destination": item["destination"], "expected_sha256": item["ref"]["sha256"]}
            for item in fixture["bundle"]["members"]]
    rows.append({"role": "candidate", "job_path": candidate["path"], "expected_sha256": candidate["sha256"],
                 "destination": governance["candidate_destination"]})
    request = binding | {"outputs": rows, "bundle": {
        "bundle_id": "r03", "portable": True, "automatic": True, "generate_markdown": True,
        "record_ref": record_ref,
    }}
    bad = binding | {"outputs": [rows[-1] | {"destination": "Synthetic Release/SET_MANIFEST.json"}]}
    require(mcp.call("export_job_results", bad, phase="export", kind="export", negative=True)["status"] == "blocked",
            "Reserved destination was accepted")
    plan = mcp.call("export_job_results", request, phase="export", kind="export")
    export = mcp.call("export_job_results", plan["write_arguments"], phase="export", kind="export")
    require(export["status"] == "complete", export)
    repeat = mcp.call("export_job_results", plan["write_arguments"], phase="export", kind="export")
    require(repeat["bundle_ref"] == export["bundle_ref"], repeat)
    lookup = binding | {"bundle_ref": export["bundle_ref"]}
    successor = record_args | {"version": 2, "previous_sha256": record_ref["sha256"], "provenance": provenance | {
        "phase": "exported", "bundle_refs": [export["bundle_ref"]],
    }}
    planned = mcp.call("record_edit", successor, phase="record")
    saved_record = mcp.call("record_edit", planned["write_arguments"], phase="record")
    require(saved_record["status"] == "written", saved_record)
    require(mcp.inspect(saved_record["record_ref"], phase="record")["json"]["provenance"]["bundle_refs"] ==
            [export["bundle_ref"]], saved_record)

    qc_args = binding | {"outputs": [{"role": "proof", "job_path": candidate["path"],
                                      "expected_sha256": candidate["sha256"],
                                      "destination": governance["qc_destination"]}]}
    qc_plan = mcp.call("export_job_results", qc_args, phase="export", kind="export")
    qc = mcp.call("export_job_results", qc_plan["write_arguments"], phase="export", kind="export")
    require(qc["status"] == "complete", qc)
    summary = next(item for item in export["outputs"] if item["role"] == "edit-summary")
    mcp.inspect({"path": summary["destination"], "sha256": summary["destination_sha256"]},
                root="project", phase="project_recovery")
    job_sentinel = next(ref for ref in fixture["untouched"] if ref["root"] == "job")
    mcp.inspect(job_sentinel, phase="project_recovery")
    reconcile_bundle(reconnect(), fixture, lookup)
    if offline:
        with offline(recovered_path=fixture["bundle"]["members"][0]["destination"]):
            partial = reconnect().call("export_job_results", lookup, phase="project_recovery", kind="bulk",
                                       negative=True)
            require(partial["status"] == "partial", partial)
        with offline():
            reconcile_bundle(reconnect(), fixture, lookup, job_sentinel=job_sentinel)
    govern(reconnect(), binding, fixture, candidate)


def reconcile_bundle(mcp, fixture, lookup, *, job_sentinel=None):
    if job_sentinel:
        unavailable = mcp.call("inspect_file", {"root": "job", "path": job_sentinel["path"], "preview": False},
                               phase="project_recovery", kind="verification", negative=True)
        require(unavailable.get("sha256") != job_sentinel["sha256"], "Job sentinel remained available offline.")
    recovered = mcp.call("export_job_results", lookup, phase="project_recovery", kind="bulk")
    require(recovered["status"] == "complete" and len(recovered["outputs"]) >= 64, recovered)
    state = resume(mcp, fixture, phase="project_recovery", bundle_ref=lookup["bundle_ref"])
    require(state["status"] == "project_evidence_verified", state)
    mcp.report.update(verified_bundle_members=len(recovered["outputs"]), bundle_ref=lookup["bundle_ref"])


def govern(mcp, binding, fixture, candidate):
    fixture_gov = fixture["governance"]
    candidate = candidate | {"path": fixture_gov["candidate_destination"]}
    qc = candidate | {"path": fixture_gov["qc_destination"]}
    operations = {
        "register_candidate": {"entry_id": "r03", "candidate": candidate, "provenance": "Pinned r03 disposable fixture replay and QC."},
        "register_qc": {"entry_id": "r03-qc", "candidate": candidate, "evidence": [qc], "outcome": "pass"},
        "development_status": {"entry_id": "r03-status", "workstream": "rear", "state": "ready_for_review",
                               "summary": "Synthetic technical rehearsal passed."},
        "decision": {"entry_id": "r03-decision", "disposition": "recorded", "subject": "Disposable r03 rehearsal",
                     "rationale": "Retain the fixture result for technical verification."},
        "update_registry": {"asset_id": "prior-fixture", "artifact": fixture_gov["registry_artifact"],
                            "known_limitations": ["Historical working reference. Synthetic rehearsal completed."]},
    }
    for kind, fields in operations.items():
        seed = fixture_gov["seeds"][kind]
        request = binding | {"operation": {"kind": kind, "target": seed["path"], **fields}}
        plan = mcp.call("govern_project", request, phase="governance")
        require(plan["status"] == "planned" and plan["before_sha256"] == seed["sha256"], plan)
        write = plan["write_arguments"]
        stale = write | {"review": write["review"] | {"before_sha256": "0" * 64}}
        require(mcp.call("govern_project", stale, phase="governance", negative=True)["status"] == "blocked", stale)
        saved = mcp.call("govern_project", write, phase="governance")
        require(saved["status"] == "verified", saved)
        retried = mcp.call("govern_project", write, phase="governance")
        require(saved["receipt"] == retried["receipt"], retried)
        mcp.inspect(saved["receipt"], phase="governance")
        mcp.inspect({"path": seed["path"], "sha256": plan["after_sha256"]}, root="project", phase="governance")
    decision = operations["decision"]
    decision_target = fixture_gov["seeds"]["decision"]["path"]
    for operation in ({"kind": "decision", "target": decision_target, **decision},
                      {"kind": "decision", "target": "../Log.md", **decision}):
        blocked = mcp.call("govern_project", binding | {"operation": operation},
                           phase="governance", negative=True)
        require(blocked["status"] == "blocked", blocked)
    for ref in fixture["untouched"]:
        path = Path(ref["path"])
        if path.name.startswith("._") or path.suffix == ".txt":
            read = mcp.call("inspect_fixture_file", {"root": ref["root"], "path": ref["path"]},
                            phase="governance", kind="verification")
        else:
            read = mcp.inspect(ref, root=ref["root"], phase="governance",
                               mode="hash" if path.suffix == ".png" else "decoded")
        require(read["sha256"] == ref["sha256"], read)


def local_server(stack, directory, comfy, report):
    directory.mkdir()
    storage = directory / "runs"
    trigger = directory / "drop-after-seal"
    port = socket_port()
    build = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, text=True).strip():
        build += "+working-tree"
    argv = [sys.executable, "-c", """
import os
from pathlib import Path
import sys
import artifact_io
import validation_server
trigger = Path(sys.argv.pop(1))
rename = artifact_io._rename_new
def rename_and_disconnect(parent, staging, destination):
    rename(parent, staging, destination)
    if trigger.exists() and (Path(f"/proc/self/fd/{parent}/{destination}") / trigger.read_text()).is_file():
        trigger.unlink()
        os._exit(79)
artifact_io._rename_new = rename_and_disconnect
validation_server.main()
""", str(trigger), "--storage-root", str(storage), "--port", str(port),
            "--fixture-mode", "r03", "--server-version", build]
    if comfy:
        argv.extend(["--comfy-url", comfy])
    process, stop = launch(stack, argv, ROOT, port, directory / "mcp.log")

    def fault(action):
        nonlocal process, stop
        if action != "restart":
            trigger.write_text(action)
        else:
            require(process.wait(timeout=45) == 79, "Loss did not occur at the post-seal hook")
            process, stop = launch(stack, argv, ROOT, port, directory / "mcp.log")
            report["injected_transport_failures"] += 1

    @contextmanager
    def offline(recovered_path=None):
        run = storage / report["run_id"]
        item = run / "job" if recovered_path is None else run / "project" / recovered_path
        parked = directory / "offline-fixture-item"
        item.rename(parked)
        try:
            yield
        finally:
            parked.rename(item)

    return f"http://127.0.0.1:{port}/character-validation/mcp", fault, offline


def totals(report):
    phases = defaultdict(Counter)
    for event in report["calls"]:
        row = phases[event["phase"]]
        row["attempts"] += 1
        row["negative" if event["negative"] else "continuous"] += 1
        row[event["kind"]] += 1
        row["transport_lost"] += bool(event.get("transport_lost"))
    for row in phases.values():
        for key in ("manual_paths", "manual_hashes", "manual_geometry", "export", "verification", "bulk"):
            row.setdefault(key, 0)
    return {"phases": phases, "total": {key: sum(row.get(key, 0) for row in phases.values())
                                       for key in {key for row in phases.values() for key in row}}}


def https_continuation(client, options, report, evidence):
    report["run_id"] = options.run_id
    report["operator_inputs"] = {"manual_paths": 1, "manual_hashes": 1, "manual_geometry": 0,
                                 "review_ids": 1, "owner_attestations": 1}
    report["unsupported_checks"] = {
        "transport_fault_injection": "Developer-only. HTTPS did not inject preview or apply transport faults.",
        "partial_bundle_fault": "Developer-only. HTTPS did not remove a project bundle member.",
        "job_filesystem_offline": "Developer-only. HTTPS reconciliation uses a fresh session with the job online.",
        "apply_and_retry": "Coordinator-owned. This command never sends a protected_edit apply call.",
    }

    def reconnect():
        return MCP(client, options.run_endpoint, report)

    mcp = reconnect()
    context = mcp.call("get_context", phase="discover")
    ids = {"project_id": f"r03-{options.run_id}", "job_id": f"job-{options.run_id}"}
    require(context["environment"] == "validation" and
            context["binding"] == ids | {"environment": "validation"},
            "The endpoint is not bound to the exact disposable r03 run.")
    fixture = mcp.call("get_fixture_manifest", phase="discover")
    require(fixture["fixture_mode"] == "r03" and fixture["run_id"] == options.run_id and
            all(fixture["calls"]["stage"][key] == value for key, value in ids.items()),
            "The fixture manifest does not match the disposable r03 binding.")
    receipt_ref = {"path": options.review_receipt_path, "sha256": options.review_receipt_sha256}
    state = reopen_review(mcp, fixture, receipt_ref, options.review_id, evidence)
    report["continuation_status"] = state["status"]
    if options.finish:
        require(state["status"] == "applied", "The coordinator must apply the exact reviewed edit first.")
        post_apply(mcp, reconnect, fixture, state)
        report["https_verdict"] = "Committed apply readback, replay, bundle reconciliation and fixture governance passed."
    else:
        require(state["status"] in {"ready_to_apply", "apply_interrupted"},
                "Use --finish for an already committed apply.")
        report["coordinator_apply_call"] = state["next_call"]
        report["https_verdict"] = "Exact coordinator apply call verified. Post-apply checks pending."


def continuation_evidence(parser, options):
    names = ("run_id", "review_receipt_path", "review_receipt_sha256", "review_id", "owner_attestation_file")
    if not options.run_endpoint:
        if options.finish or any(getattr(options, name) is not None for name in names):
            parser.error("Continuation options require --run-endpoint.")
        return None
    if options.bootstrap or options.developer_synthetic_consent or options.comfy_main or options.comfy_python:
        parser.error("An existing run endpoint cannot be combined with bootstrap, ComfyUI or synthetic consent.")
    if not all(getattr(options, name) for name in names):
        parser.error("Supply --run-id, --review-receipt-path, --review-receipt-sha256, --review-id and "
                     "--owner-attestation-file with --run-endpoint.")
    endpoint = urlsplit(options.run_endpoint)
    if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None or
            endpoint.query or endpoint.fragment or not re.fullmatch(r"[a-f0-9]{48}", options.run_id) or
            not endpoint.path.endswith(f"/runs/{options.run_id}/mcp")):
        parser.error("Supply the private HTTPS MCP endpoint for the exact existing validation run.")
    if not all(re.fullmatch(r"[a-f0-9]{64}", value)
               for value in (options.review_receipt_sha256, options.review_id)):
        parser.error("Supply the exact lowercase receipt SHA-256 and review ID.")
    try:
        evidence = options.owner_attestation_file.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        parser.error(f"Cannot read the owner attestation as UTF-8. {exc}")
    if not evidence.strip() or len(evidence) > 2048 or "synthetic test consent" in evidence.casefold():
        parser.error("Supply actual owner attestation text of 1–2048 characters for the exact review receipt.")
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="New directory for rehearsal logs and fixtures")
    parser.add_argument("--bootstrap", help="Registered disposable HTTPS r03 bootstrap for coordinator review only")
    parser.add_argument("--comfy-main", type=Path, help="Local ComfyUI main.py. Start a fresh isolated CPU instance.")
    parser.add_argument("--comfy-python", type=Path, help="Python for the local ComfyUI installation")
    parser.add_argument("--developer-synthetic-consent", action="store_true", help="Local fixture-only apply and follow-up")
    parser.add_argument("--run-endpoint", help="Private HTTPS MCP endpoint for an existing disposable r03 run")
    parser.add_argument("--run-id")
    parser.add_argument("--review-receipt-path")
    parser.add_argument("--review-receipt-sha256")
    parser.add_argument("--review-id")
    parser.add_argument("--owner-attestation-file", type=Path)
    parser.add_argument("--finish", action="store_true", help="Verify committed apply and run fixture evidence writes")
    options = parser.parse_args()
    evidence = continuation_evidence(parser, options)
    if options.bootstrap and (options.developer_synthetic_consent or options.comfy_main):
        parser.error("Remote coordinator mode accepts only a disposable HTTPS bootstrap and stops at review.")
    if options.bootstrap and urlsplit(options.bootstrap).scheme != "https":
        parser.error("Use a registered disposable HTTPS bootstrap or omit --bootstrap for isolated loopback.")
    workspace = options.workspace.absolute()
    workspace.mkdir(mode=0o700)
    report = {
        "mode": ("HTTPS owner continuation" if options.run_endpoint else "developer synthetic consent"
                 if options.developer_synthetic_consent else "coordinator review"),
        "endpoint_class": "HTTPS" if options.bootstrap or options.run_endpoint else "disposable loopback",
        "protocol": Counter(), "calls": [], "inventories": {}, "recovered_transport_failures": 0,
        "injected_transport_failures": 0,
    }
    try:
        with ExitStack() as stack:
            client = stack.enter_context(httpx2.Client(timeout=90, trust_env=False))
            if options.run_endpoint:
                https_continuation(client, options, report, evidence)
                return
            comfy = None
            if options.comfy_main:
                directory = workspace / "comfy"
                (directory / "user").mkdir(parents=True)
                port = socket_port()
                argv = [str(options.comfy_python or sys.executable), str(options.comfy_main.absolute()),
                        "--port", str(port), "--listen", "127.0.0.1", "--cpu", "--offline",
                        "--disable-all-custom-nodes", "--disable-assets", "--disable-metadata",
                        "--base-directory", str(directory), "--temp-directory", str(directory / "temp"),
                        "--user-directory", str(directory / "user"), "--database-url", "sqlite:///:memory:"]
                launch(stack, argv, directory, port, workspace / "comfy.log")
                comfy = f"http://127.0.0.1:{port}"
            bootstrap, fault, offline = (options.bootstrap, None, None) if options.bootstrap else local_server(
                stack, workspace / "validation", comfy, report,
            )
            boot = MCP(client, bootstrap, report)
            context = boot.call("get_context", phase="discover")
            opened = boot.forward(context["first_call"], phase="discover")
            report["run_id"] = opened["run_id"]
            require(urlsplit(bootstrap).netloc == urlsplit(opened["endpoint"]).netloc and
                    urlsplit(bootstrap).scheme == urlsplit(opened["endpoint"]).scheme, opened)

            def reconnect():
                return MCP(client, opened["endpoint"], report)

            mcp = reconnect()
            context = mcp.forward(opened["first_call"], phase="discover")
            require(context["binding"]["environment"] == "validation", context)
            for name in ("character-protected-edit", "protected_edit", "analyze_image_region", "build_edit_mask",
                         "prepare_donor", "export_job_results", "record_edit", "govern_project", "resume_protected_workflow"):
                mcp.forward(context["guide_calls"][name], phase="discover")
            fixture = mcp.call("get_fixture_manifest", phase="discover")
            require(fixture["fixture_mode"] == "r03" and fixture["run_id"] == opened["run_id"], fixture)
            base, donor = prepare_inputs(mcp, fixture)
            mcp, args = review(mcp, reconnect, fixture, base, donor, fault, workspace,
                               developer=options.developer_synthetic_consent)
            if options.developer_synthetic_consent:
                report["review_stop"]["status"] = "synthetic developer test boundary"
                developer_apply(mcp, reconnect, fixture, args, fault, offline)
            else:
                print("STOP: exact sealed review awaits actual owner approval.", args["review_receipt"]["sha256"])
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        report["metrics"] = totals(report)
        (workspace / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(workspace / "report.json")


if __name__ == "__main__":
    main()
