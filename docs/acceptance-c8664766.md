# Independent coordinator acceptance and production runbook

Acceptance run `c8664766` passed on 2026-12-04 using disposable synthetic fixtures.

| Component | Accepted build | Production tools |
|---|---|---:|
| Character MCP | `992ec0d047ad0f963783827eb1cf4b551b7ea237` | 39 |
| Blender MCP | `3f69aabb7c7da3b9abf64bbb98b1ee86cb36cb3d` | 28 |
| Exchange protocol | `mcp-artifact-transfer/v1` | |

The coordinator independently accepted artifact registration, forward and reverse transfer, hash preservation, structural staging, ordered eight-view processing, and receipt recovery. After restarting only disposable Character MCP, all eight transfer receipts, 56 structural source references and 64 staged PNG hashes verified. Repeating the grouping operation returned the original receipt.

- Parent receipt SHA-256 `1712fdfb8d4c3cd0e3e9e1a4340511bcbe6e1a24da995e3ac38f3e1c4565b249`
- Review card SHA-256 `d7d9cf25b61647d628ae49adf0ecc212d61eda3ab9e19c36bff0a613b8950537`
- Operator-only evidence archive on HP Z4 `/var/lib/mcp-acceptance-evidence/c8664766/fixtures-and-receipts.tar.gz`
- Archive SHA-256 `178b5b398032485c587dac5e2c4545d479812c3b5f173e63f09a1cdfd597ac7f`

The operator matched both artifact digests against saved bytes, verified the archive checksum, and retired both disposable routes and services. Production service invocations did not change.

## Production operation

The accepted pair is already installed on the production endpoints and its release identities and inventories were independently confirmed before disposable acceptance. No redeployment is needed for this pair. Any future cutover is a separate operational step. Before it, preserve each service's current release, effective configuration and permissions, confirm protocol compatibility and sufficient storage, and wait for an idle service. Deploy and verify one service at a time through its own runbook. Preserve the existing endpoints, bindings, authentication, mailbox boundaries and GPU coordination.

Roll back only the affected service using its own documented prior release and configuration. If either side cannot speak a compatible protocol, disable optional exchange while retaining core tools, outboxes, completed artifacts and receipts. Check release identity, core tool inventory and exchange discovery after each change.

Live GPU generation from transferred maps remains unqualified. Native EXR decoding is outside the accepted scope. The acceptance used no Daisy artwork and conferred no artistic or publication approval.

- [Character exchange deployment and rollback](handoffs/blender-character-exchange.md)
- [Blender runbook and acceptance](https://github.com/penica/blender-mcp/blob/9ce5acf255fff53b784fdf5f136af92f2a263c0d/docs/acceptance-c8664766.md)
- [Tracking issue](https://github.com/penica/character_mcp/issues/135)
