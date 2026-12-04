"""Run bounded, read-only validation against one operator-bound project."""

from collections import Counter
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Annotated, Literal

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from project_validation_checks import (
    DATA_ERRORS, MAX_FINDINGS, TEXT_LIMIT, Budget, BudgetExhausted, Reader, json_value, repository_checks,
)
from project_validation_release import release_checks
from protected_edit import ActionableToolError


class RepositoryScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["repository"]


class ReleaseScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["release"]
    release_root: Annotated[str, Field(min_length=1, max_length=1024)]


class ValidationPin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Annotated[str, Field(min_length=1, max_length=1024)]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Finding(TypedDict):
    check_id: str
    root: Literal["project", "source", "transport"]
    path: str | None
    code: str
    severity: Literal["error", "warning", "unavailable"]
    detail: int | str | None
    fingerprint: str
    baseline: NotRequired[Literal["known", "new", "unknown"]]


class CheckResult(TypedDict):
    status: Literal["fail", "unavailable", "warning", "pass"]
    checked: int
    error: int
    warning: int
    unavailable: int


class BaselineComparison(TypedDict):
    ref: ValidationPin
    omitted_findings: int


class ValidationResult(TypedDict):
    schema_version: Literal[1]
    project_id: str
    scope: Annotated[RepositoryScope | ReleaseScope, Field(discriminator="mode")]
    status: Literal["fail", "incomplete", "pass_with_warnings", "pass"]
    checks: dict[str, CheckResult]
    counts: dict[str, int]
    findings: list[Finding]
    unavailable_checks: list[str]
    baseline: NotRequired[BaselineComparison]
    evidence: NotRequired[ValidationPin]


class Report:
    def __init__(self):
        self.checks = {}
        self.findings = []
        self.counts = Counter(error=0, warning=0, unavailable=0)

    def check(self, check_id):
        return self.checks.setdefault(check_id, dict(checked=0, error=0, warning=0, unavailable=0))

    def checked(self, check_id):
        self.check(check_id)["checked"] += 1

    def add(self, check_id, path, code, severity="error", *, root="project", detail=None):
        self.check(check_id)[severity] += 1
        self.counts[severity] += 1
        if code == "scan_budget_exhausted" and len(self.findings) == MAX_FINDINGS:
            self.findings.pop()
        if len(self.findings) < MAX_FINDINGS:
            identity = dict(check_id=check_id, root=root, path=path, code=code, severity=severity, detail=detail)
            self.findings.append({**identity, "fingerprint": plan_sha256(identity)})

    def result(self):
        for check in self.checks.values():
            check["status"] = (
                "fail" if check["error"] else "unavailable" if check["unavailable"]
                else "warning" if check["warning"] else "pass"
            )
        return {
            "status": "fail" if self.counts["error"] else "incomplete" if self.counts["unavailable"]
            else "pass_with_warnings" if self.counts["warning"] else "pass",
            "checks": self.checks,
            "counts": {**self.counts, "omitted_findings": self.counts.total() - len(self.findings)},
            "findings": self.findings,
            "unavailable_checks": [key for key, check in self.checks.items() if check["unavailable"]],
        }


def compare_baseline(job_fd, baseline, identity, result):
    raw = read_pinned(job_fd, baseline.path, baseline.sha256, TEXT_LIMIT)
    previous = json_value(raw)
    if not isinstance(previous, dict) or any(previous.get(key) != value for key, value in identity.items()):
        raise ValueError("Supply a validation result for the same project and scope.")
    rows = previous.get("findings")
    if not isinstance(rows, list) or len(rows) > MAX_FINDINGS:
        raise ValueError("Supply a bounded validation report as the baseline.")
    fields = ("check_id", "root", "path", "code", "severity", "detail")
    before = set()
    for row in rows:
        if not isinstance(row, dict) or any(key not in row for key in fields):
            raise ValueError("Supply a baseline with validation findings.")
        fingerprint = plan_sha256({key: row[key] for key in fields})
        if row.get("fingerprint") != fingerprint:
            raise ValueError("Supply a baseline with consistent finding fingerprints.")
        before.add(fingerprint)
    counts = previous.get("counts")
    omitted = counts.get("omitted_findings") if isinstance(counts, dict) else None
    if type(omitted) is not int or omitted < 0:
        raise ValueError("Supply a baseline with validation counts.")
    for row in result["findings"]:
        row["baseline"] = (
            "known" if row["fingerprint"] in before else "unknown" if omitted else "new"
        )
    result["baseline"] = {"ref": baseline.model_dump(), "omitted_findings": omitted}


def register_validate_project(mcp, config):
    policy = config.validation
    if policy is None or not (policy.repository or policy.release_roots):
        return

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
    def validate_project(
        project_id: str,
        scope: Annotated[RepositoryScope | ReleaseScope, Field(discriminator="mode")],
        baseline: ValidationPin | None = None,
        persist: StrictBool = False,
    ) -> ValidationResult:
        """Check the integrity of a bound project with scope.mode=repository for a granted
        repository scan, or scope.mode=release with an exact granted release_root.
        Set persist=true only when a saved job report is requested."""
        if project_id != config.project_id:
            raise ActionableToolError("Use the exact bound project_id.")
        if isinstance(scope, RepositoryScope):
            if not policy.repository:
                raise ActionableToolError("Repository mode requires an operator repository grant.")
        elif scope.release_root not in policy.release_roots:
            raise ActionableToolError("Use an exact authorized validation release_root.")

        identity = {"schema_version": 1, "project_id": project_id, "scope": scope.model_dump()}
        report = Report()
        budget = Budget(policy.work_budget)
        try:
            with config.project_root.open() as fd:
                reader = Reader(fd, budget)
                if isinstance(scope, RepositoryScope):
                    repository_checks(reader, report, policy)
                    for root in sorted(policy.release_roots):
                        release_checks(reader, report, config, root)
                else:
                    release_checks(reader, report, config, scope.release_root)
        except BudgetExhausted as exc:
            report.add("scan", None, "scan_budget_exhausted", "unavailable", detail=str(exc))
        except DATA_ERRORS:
            report.add("scan", None, "scan_interrupted", "unavailable")
        result = {**identity, **report.result()}
        if baseline or persist:
            try:
                with config.job_root.open() as job_fd:
                    if baseline:
                        if PurePosixPath(baseline.path).suffix != ".json":
                            raise ValueError("Use a job-relative JSON validation report.")
                        compare_baseline(job_fd, baseline, identity, result)
                    if persist:
                        data = canonical_json(result)
                        digest = sha256(data).hexdigest()
                        packet = publish_packet(
                            job_fd, "project-validation", digest, {"result.json": data},
                            verify_published=True, durable=True,
                        )
                        result["evidence"] = {"path": f"{packet}/result.json", "sha256": digest}
            except DATA_ERRORS as exc:
                raise ActionableToolError(
                    "Use a readable job-relative baseline with its exact pin and scope, and check job storage."
                ) from exc
        return result
