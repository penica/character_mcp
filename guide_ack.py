"""Issue and verify short-lived acknowledgments for reviewed lifecycle writes."""

import base64
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import time
from typing import Annotated, Literal, get_args

from pydantic import Field
from typing_extensions import TypedDict

from artifact_io import canonical_json, plan_sha256
from skill_catalog import read_packaged_file

GuideOperation = Literal["publish_approved_set", "govern_project"]
GUIDE_SELECTORS = frozenset(get_args(GuideOperation))
GuideToken = Annotated[str, Field(
    strict=True, max_length=2048, description="Opaque value returned by the guide acknowledgment exchange.",
)]
GUIDE_DIRECTORY = Path(__file__).resolve().parent / "docs" / "mcp-guides"
POLICY_VERSION = 1
TTL_SECONDS = 600
_SIGNING_KEY = secrets.token_bytes(32)


class GuideBlockerFields(TypedDict, total=False):
    code: Literal["GUIDE_ACKNOWLEDGMENT_REQUIRED", "GUIDE_ACKNOWLEDGMENT_UNAVAILABLE"]
    next_call: dict[str, object]
    retry_field: Literal["guide_ack"]


class GuideBlocker(GuideBlockerFields):
    status: Literal["blocked"]
    message: str


def guide_policy(config):
    return dict(config.guide_acknowledgment) if config else {}


def read_guide(selector):
    try:
        return read_packaged_file(GUIDE_DIRECTORY, f"{selector}.md").decode("utf-8")
    except (OSError, ValueError):
        return None


def _binding(config):
    return plan_sha256([
        config.project_id, config.job_id, config.project_root.identity, config.job_root.identity,
    ])


def _sign(kind, claims):
    payload = base64.urlsafe_b64encode(canonical_json(claims)).decode("ascii")
    mac = hmac.new(_SIGNING_KEY, f"{kind}.{payload}".encode("ascii"), "sha256").hexdigest()
    return f"{payload}.{mac}"


def _verify(kind, token):
    if not isinstance(token, str) or len(token) > 2048 or not token.isascii():
        return None
    payload, dot, mac = token.partition(".")
    expected = hmac.new(_SIGNING_KEY, f"{kind}.{payload}".encode("ascii"), "sha256").hexdigest()
    if not dot or not hmac.compare_digest(mac, expected):
        return None
    try:
        claims = json.loads(base64.b64decode(payload, altchars=b"-_", validate=True))
        if claims["expires"] > time.monotonic():
            return claims
    except (ValueError, KeyError, TypeError):
        pass
    return None


def _guide_pin(markdown):
    return hashlib.sha256(markdown.encode("utf-8")).hexdigest()


def write_blocker(config, operation, write_identity, token) -> GuideBlocker | None:
    selector = guide_policy(config).get(operation)
    if selector is None:
        return None
    markdown = read_guide(selector)
    if not markdown:
        return {
            "status": "blocked",
            "code": "GUIDE_ACKNOWLEDGMENT_UNAVAILABLE",
            "message": "The required packaged guide is unavailable. Ask the operator to restore it.",
        }
    scope = {
        "version": POLICY_VERSION,
        "binding": _binding(config),
        "operation": operation,
        "guide": selector,
        "write": write_identity,
    }
    receipt = _verify("receipt", token)
    if receipt and receipt == {**scope, "guide_sha256": _guide_pin(markdown), "expires": receipt["expires"]}:
        return None
    return {
        "status": "blocked",
        "code": "GUIDE_ACKNOWLEDGMENT_REQUIRED",
        "message": "Read the required guide and add its acknowledgment to the exact reviewed write.",
        "next_call": {
            "name": "get_tool_guide",
            "arguments": {
                "tool_name": selector,
                "acknowledgment_challenge": _sign("challenge", {**scope, "expires": int(time.monotonic()) + TTL_SECONDS}),
            },
        },
        "retry_field": "guide_ack",
    }


def issue_ack(config, selector, challenge, markdown):
    scope = _verify("challenge", challenge)
    if (not scope or not markdown or config is None or scope["version"] != POLICY_VERSION
            or scope["guide"] != selector or guide_policy(config).get(scope["operation"]) != selector
            or scope["binding"] != _binding(config)):
        return None
    return _sign("receipt", {**scope, "guide_sha256": _guide_pin(markdown), "expires": int(time.monotonic()) + TTL_SECONDS})
