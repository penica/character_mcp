# Blender and Character MCP artifact exchange

[Tracking issue #135](https://github.com/penica/character_mcp/issues/135)

The Blender adapter and Character MCP use two local outboxes. Each service
owns its own outbox and can read the other's sealed packets. The coordinating
client passes opaque transfer UUIDs, manifest pins and exact selections through
MCP. It does not carry image bytes. Character owns the project and job grants,
its import authority record, and all later candidate or publication decisions.

## Deployment boundary

Install [Blender MCP](https://github.com/penica/blender-mcp) and Character MCP
as independent releases. Blender owns its runtime, packaging, exchange adapter,
and producer fixture setup. Character owns its project-bound exchange tools
and the canonical [v1 transfer protocol](../artifact-transfer-v1.md) and
[envelope schema](../schemas/artifact_transfer.v1.schema.json). Install each
service with its own code and dependencies. Configure the explicit Character
exchange policy outside the project, working job and outboxes. The feature is
opt-in. Production deployment requires separate owner authorization.

Place the outboxes on a local filesystem supporting Linux no-replace atomic
rename and group permissions. Use root-owned parent directories, service-owned
outboxes with the setgid bit and a shared read group, and give the peer account
read and traverse access only. Keep the Character receipt directory private
to its service account and outside all input roots. Grant the Blender unit
write access only to its own outbox and existing workspace destinations.
Retain existing GPU, authentication, reverse proxy and sandbox controls.
Never add the Blender service account to a group that can read the project
repository. Do not mount the other service's whole workspace.

The Phase 1 standalone structural tool remains separate. The project-bound
tool stages only a pinned manifest and exact member pins from a verified
transfer. It produces distinct source and conditioning references. Importing
a mask grants no editing permission. Candidate and publication tooling retains
its separate technical and owner-approval workflow.

## Storage and recovery

Budget for each service's temporary and sealed copies, its receipts, and any
structural derivatives. Use independent packets per view when needed. The
64 MiB limit applies to a transport packet and separately to a structural
staging packet, including its inputs and derivatives. Preserve a 23 GiB
shared storage reserve. Filesystem space checks are point-in-time checks and
cannot reserve space against other services.

A transfer UUID represents one immutable selection. Keep the source manifest,
reviewed manifest pin, ordered view metadata and destination receipt together.
After a lost response, repeat the same pins or check the committed status
through MCP. A conflicting UUID or target must be investigated before choosing
a new UUID. Stop dependent actions if a packet is missing or fails a hash
check. Keep interrupted or unfinalized staging out of normal artifact discovery.

Retain completed job imports and receipts with their normal job evidence.
There is no automatic garbage collection. An operator may remove intermediary
copies after destination readback and reconciliation of any dependent receipt.
Never use intermediary cleanup to delete original Blender renders, Character
references, or the only retained provenance record.

## Compatibility

Preserve exact native originals and record any conversion as a derivative.
For example, Blender-rendered PNGs may include EXIF. Keep the original file and
export a separate structural copy whose orientation is described in the v1
manifest. Transfer cannot legitimately infer anatomical left or right from file
names. Keep each framing category and camera identity explicit. Structural maps
and beauty images of different dimensions belong in different packets.

Structural depth supports existing untagged grayscale PNG and little-endian
arrays. Normals and categorical label maps follow structural v1 restrictions.
A staged depth image can feed a supported depth-control recipe, whose occlusion
limits still apply. Normal map exchange alone adds no normal-conditioned
generation recipe. Pose JSON is metadata. A pose-conditioning PNG is a separate
artifact. EXR decode and animation sequences remain outside this release.

## Rollback

Stop new transfers and retain receipts and complete packets. Restore the prior
service release and remove only the exchange-specific overrides from both
services. Restore the previous effective service argument lists and filesystem
grants. Restart the affected MCP services in the approved maintenance window,
then reconnect and check their prior tool inventories and bindings. Preserve
the detached outboxes and receipt state so an authorized re-enable can recover
the same transfers. The render broker and GPU scheduler require no changes.

## Independent coordinator procedure

1. Follow the [Blender MCP install and producer instructions](https://github.com/penica/blender-mcp)
   to configure a disposable Blender endpoint. Use workspace ID
   `exchange-blender` and bind the destination to project `exchange-test`,
   job `media`. Enable Blender import for the reverse test. Prepare eight
   catalogued structural views in the disposable workspace. To reproduce the
   original synthetic fixture, save the [pinned fixture producer](https://github.com/penica/character_mcp/blob/5154a23ab2d5e54db74ffd9e56c6f3201274c206/scripts/make-blender-exchange-fixture.py)
   as a standalone file outside both installations. Run it with the installed
   Blender binary against an empty directory configured as Blender's
   `workspace_exports`. The producer writes a catalog for each view.

```bash
"$blender_binary" --background --factory-startup --threads 2 \
  --python-exit-code 1 --python "$fixture_script" -- "$workspace_exports"
```

   Start Blender MCP and check that its own endpoint lists the catalogs.
2. Start a separate Character endpoint using the [opt-in configuration](../mcp-guides/import_blender_transfer.md#disposable-operator-example)
   with those same IDs and both mailbox paths. Enable geometry review. For
   reverse acceptance, put a synthetic RGB PNG named `synthetic-approved.png`
   in the disposable project root. Add the following row to a `registry.json`
   array, configure `"registry_paths":["registry.json"]` in the project
   binding, and add `"approved_assets":{"SYNTHETIC-REFERENCE":"registry.json"}`
   to the exchange policy. Use the exact PNG SHA-256.

```json
{"asset_id":"SYNTHETIC-REFERENCE","relative_path":"synthetic-approved.png","sha256":"<exact PNG SHA-256>","approval_status":"APPROVED_REGIONAL_ONLY","approved_scope":"synthetic prop outline only","approval_evidence":"test fixture","superseded_by":null}
```

Connect an MCP client to both disposable endpoints using their advertised
transport. Keep the discovered project, job, and workspace IDs. Replace
placeholder pins with exact values from the preceding call. The steps below
require only MCP access after the operator starts the services and seeds the
fixtures. Save the two reported builds, endpoint URLs, tool inventories and
returned pins with the acceptance record.

1. Call Blender `blender_artifact_exchange` with `{"action":"discover"}`.
   Follow the guide resource returned by discovery. List tools on both peers.
   Expect 39 on the full Character profile and 28 on the full Blender
   profile with exchange enabled. A minimal Character binding should list
   all four exchange tools. Call Character
   `get_context` with `{"detail":"full"}` and check its configured
   Blender transfer capability and advertised guides.
2. On Blender call `blender_artifact_exchange` with
   `{"action":"list_sources","offset":0,"limit":16}`. Inspect a source
   with `{"action":"inspect_source","workspace_source_id":"view-000"}`.
   Catalogs identify the exact filenames, roles, pins and native canvas.
3. Plan the Blender export. For one image use `"artifact_names":["original-render.png"]`.
   For a whole structural view omit `artifact_names` to include all catalog
   entries and the exact referenced structural members.

```json
{"action":"plan","transfer_id":"13500000-0000-4000-8000-000000000001","source":"catalog","workspace_source_id":"view-000","source_manifest_sha256":"<catalog_sha256>"}
```

4. Review the manifest and commit using the same options. Check that the
   committed manifest retains the planned artifact order and SHA-256 pins.

```json
{"action":"commit","transfer_id":"13500000-0000-4000-8000-000000000001","source":"catalog","workspace_source_id":"view-000","source_manifest_sha256":"<catalog_sha256>","manifest_sha256":"<planned manifest_sha256>"}
```

5. On Character call `import_blender_transfer`. The first call is read-only.
   Repeat with `"execution":"commit"` and
   `"expected_plan_sha256":"<plan_sha256>"` to import. Inspect the returned
   exact job-root references. Match each imported SHA-256 to its Blender
   manifest entry.

```json
{"project_id":"exchange-test","job_id":"media","transfer_id":"13500000-0000-4000-8000-000000000001","manifest_sha256":"<committed Blender manifest_sha256>","execution":"plan"}
```

6. For structural views, call Character `stage_transferred_structure`. Repeat
   with `"operation":"stage"` and `"expected_plan_sha256":"<plan_sha256>"`.
   Check for a verified receipt, the expected camera metadata, and the
   conditioning ref for float depth.

```json
{"project_id":"exchange-test","job_id":"media","transfer_id":"13500000-0000-4000-8000-000000000001","manifest_sha256":"<committed Blender manifest_sha256>","structural_manifest":"manifest.json","operation":"validate"}
```

7. Inspect an imported PNG with Character `inspect_file` using
   `{"root":"job","path":"<ref.path>","expected_sha256":"<ref.sha256>","preview":false}`.
   Repeat steps 2–6 for each selected view with a unique transfer UUID.
   Link the committed packets in the desired order using the
   `link_blender_transfers` tool. Supply `views` as ordered objects
   containing `view_id`, `transfer_id`, and `manifest_sha256`.

```json
{"project_id":"exchange-test","job_id":"media","group_id":"13500000-0000-4000-8000-000000000020","expected_views":["view-000"],"views":[{"view_id":"view-000","transfer_id":"13500000-0000-4000-8000-000000000001","manifest_sha256":"<committed Blender manifest_sha256>"}]}
```

   Use all eight expected IDs `view-000`, `view-045`, `view-090`,
   `view-135`, `view-180`, `view-225`, `view-270`, and `view-315`
   for the complete fixture. A missing member blocks the group unless
   `allow_partial` is explicitly true. Use a new group UUID when completing
   a previously sealed partial group.

8. On Character call `build_review_card` with `views` in the same order,
   pairing each imported beauty and clay ref. For eight views use
   `"presentation":{"layout":"eight_view","sheet_size":[1024,1024]}`.

```json
{"views":[{"label":"0 deg","reference":{"path":"<beauty job path>","sha256":"<beauty pin>"},"candidate":{"path":"<clay job path>","sha256":"<clay pin>"}}],"presentation":{"layout":"regional","sheet_size":[1024,1024]}}
```

   Call `compare_native_views` for one view using the staged beauty
   `source_ref` as `reference` and the imported beauty ref as `candidate`.
   Use the staged alpha `conditioning_ref` for both masks and confirm the
   comparison accepts both job-relative refs. If the Blender fixture
   includes a separate native RGB source, use the same plan, commit, import,
   and inspection sequence to verify its exact pin and native dimensions.

9. For recovery, use Blender `blender_artifact_exchange` with
   `{"action":"status","transfer_id":"<UUID>","manifest_sha256":"<pin>"}`
   and Character `import_blender_transfer` with the original project, job,
   transfer and manifest pins plus `"execution":"status"`. Retry the exact
   commit arguments if a response was lost before the receipt became visible.
   Verify that an incorrect job ID and stale import plan pin fail, and that
   grouping with a missing required view fails. Restart disposable Character
   with the same roots and config, reconnect, and confirm the same committed
   import receipt and pins through status.
10. To reverse-transfer the fixture, call Character `inspect_file` with
    `{"root":"project","path":"synthetic-approved.png","preview":false}`
    and use the exact resulting pin and granted registry identity in
    `export_character_transfer`. Plan, then repeat with
    `"execution":"write"` and `"expected_manifest_sha256":"<plan pin>"`.

```json
{"project_id":"exchange-test","job_id":"media","transfer_id":"13500000-0000-4000-8000-000000000030","execution":"plan","artifacts":[{"root":"project","path":"synthetic-approved.png","sha256":"<native source pin>","asset_id":"SYNTHETIC-REFERENCE","name":"reference.png","role":"reference"}]}
```

    Call Blender `blender_artifact_exchange` with
    `{"action":"import","transfer_id":"13500000-0000-4000-8000-000000000030","manifest_sha256":"<committed Character pin>"}`.
    Verify the returned workspace-relative ref and the preserved registry scope
    in the manifest. Repeat the import with the same UUID and pin and confirm
    the same result. Scene placement is a separate Blender action.

### Consumer compatibility

- `inspect_file` accepts the final job ref directly. Use header mode for
  native bit depth. `discover_artifacts` can reopen supported job-relative
  artifacts within its normal search and read limits.
- `stage_transferred_structure` uses transfer-receipt pins. The standalone
  `stage_structural_exchange` stays limited to standalone jobs.
- `compare_native_views` and `build_review_card` accept compatible RGB8 or
  RGBA8 images and separately supplied accepted mask layouts. Transfer
  preserves 16-bit beauty bytes even for consumers that require an 8-bit
  derivative.
- `comfy_generate` and `generation_batch` can use validated compatible
  job-relative image/control refs when the selected recipe supports their role,
  format and dimensions. Structural depth accepts a separate conditioning PNG.
  No normals-conditioned or segmentation-conditioned recipe is introduced.
- `protected_edit` retains its existing alignment, permission mask, preview
  and approval requirements. Transferred mask roles record proposals only.
- `prepare_candidates`, `record_edit` and `export_job_results` retain their
  existing authorization and phase rules. Export supported job results through
  the normal pinned candidate and QC destinations. The transfer receipt can
  accompany applicable provenance. Nothing automatically becomes a candidate.

## Release-candidate evidence

The [historical release-candidate evidence](blender-character-exchange-evidence.json)
comes from the mixed harness recorded at Character RC `5154a23`. Its Blender
overlay, producer script and mixed harness remain available in that Git
revision. Use the two-endpoint procedure above for the independent releases.

The record includes
eight ordered Blender CPU views, structural receipts, an import group,
a native 1024 × 1536 RGB readback, and the approved regional-scope reverse
import. The harness rejected wrong job IDs, a stale commit plan and a
missing requested view. It independently reopened a committed packet after
a Character server restart and repeated the Blender reverse import. Separate
Blender SDK qualification used the existing broker code with disposable
completed records and a fresh Unix socket. It submitted no GPU workload.

Deployment would expose four additional Character tools (35 to 39 on the
recorded Daisy baseline) and one additional Blender tool (27 to 28 on the
previously observed Blender baseline). The public Blender route requires
its existing authentication.

Qualification covered project-bound consumption through native inspection and
review cards. A native comparison consumed the staged beauty and alpha derivative
through the same project binding. A production render, live generation against staged structures,
and Study 02 were outside these tests. The configured outboxes and service
permissions still require operator verification during a separately authorized
deployment. Discovery lists Blender's producer-catalogued workspace outputs
and operator-granted completed broker jobs. Arbitrary pre-existing files
without producer metadata are excluded from workspace discovery. Producer
timestamps and scene/camera provenance are carried when supplied. Packets
remain operator-retained and do not have an automatic expiry time.
