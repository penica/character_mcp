# Artifact transfer packet v1

The shared [exchange transport module](../exchange_transport.py) transfers pinned bytes between operator-configured Blender and Character mailboxes. Either adapter can install the single Python module alongside its service. The module uses only the Python 3.11+ standard library and runs on Linux with procfs and a local case-sensitive filesystem that supports directory fsync and `renameat2(RENAME_NOREPLACE)`.

## Mailboxes and authority

Provision two distinct roots. Give Blender write access to its own outbound root and Character read and traversal access. Reverse the permissions on the Character outbound root. An adapter may also use a separate, scoped local inbox with the same packet format. Set the roots in operator configuration. The receiving adapter checks the expected source service and workspace and authorizes the exact destination and artifact policies against its own configuration.

Use a shared group or an inherited ACL to make the sealed directories and files readable by the receiving account. The transport creates directories with mode `0750` and files with mode `0640`, preserving directory setgid inheritance. Give the peer no write access to either the packet or the sender's mailbox root. The transport relies on the operator for that isolation and on the sending service to preserve sealed packets. Verify the manifest SHA-256 against the pin provided by the caller or another trusted handoff. A SHA-256 pin provides integrity and the OS mailbox permissions establish who can publish into the mailbox.

## Directory and manifest

```text
<mailbox>/<transfer_id>/manifest.json
<mailbox>/<transfer_id>/files/<artifact.name>
```

The packet directory contains exactly `manifest.json` and `files`. The latter contains exactly the listed payloads. Symlinks and special files are rejected, as are regular members with multiple hard links. The UUID is the lowercase hyphenated string returned by Python's `str(uuid.UUID(...))`.

The UTF-8 manifest uses sorted object keys, compact separators, literal non-ASCII characters, and finite numbers, with no trailing newline. The decoder rejects duplicate keys in any object and requires that encoding the decoded value produces identical bytes. Arrays retain their order.

| Required key | Value |
| --- | --- |
| `schema` | `mcp-artifact-transfer/v1` |
| `transfer_id` | Canonical UUID matching the directory name |
| `source_service` | `blender` or `character` |
| `source_build` | Nonempty string identifying the sending build |
| `source_workspace` | Nonempty string identifying the sending workspace |
| `destination` | An object for the opposite service, as described below |
| `artifacts` | Ordered array of artifact descriptors |
| `metadata` | JSON object for packet metadata, such as provenance and view order |

A Character destination contains exactly `service: "character"`, `project_id`, and `job_id`. A Blender destination contains exactly `service: "blender"` and `workspace_id`. IDs are nonempty strings. Adapters define their scope and syntax.

| Required artifact key | Value |
| --- | --- |
| `name` | Unique ASCII basename matching `[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}` with no trailing dot |
| `sha256` | 64 lowercase hex characters for the SHA-256 of exact file bytes |
| `size_bytes` | Nonnegative JSON integer |
| `role` | Nonempty string interpreted by the receiving adapter |
| `metadata` | JSON object interpreted by the receiving adapter |

Manifest, destination and descriptor objects have exactly the documented fields. The manifest is limited to 1 MiB, 1,024 artifacts, and JSON value depth 32 with the root at depth zero. The total limit is 64 MiB of manifest and payload bytes combined. Use separate UUIDs for larger groups and link them in adapter-defined metadata.

## Python API and recovery

- `canonical(value) -> bytes` encodes JSON-native values in the manifest format.
- `digest(data: bytes) -> str` computes a lowercase SHA-256 pin.
- `seal_packet(root, manifest, files) -> dict` accepts a manifest dictionary and a dictionary mapping each logical name to its bytes. It returns exactly `transfer_id` and `manifest_sha256`. Save both for readback or retry.
- `read_packet(root, transfer_id, expected_manifest_sha256) -> (manifest, files)` verifies the canonical manifest pin, exact directory shape, and each artifact's declared length and hash. The returned bytes dictionary follows manifest order.

Provide an existing mailbox path with real directory components or an open, operator-bound directory descriptor. The caller retains ownership of a supplied descriptor. A read opens directories relative to pinned descriptors and inspects each file before reading at most its validated size plus one byte. Packet validation raises `PacketError`, a subclass of `ValueError`. Filesystem errors, including a missing packet, use `OSError` subclasses.

A seal checks available bytes and stages the verified packet under a temporary name in the same mailbox. It syncs the files and directories, verifies the staged bytes, publishes the UUID directory with a no-replace rename, then syncs the mailbox. A retry with the same UUID and pins verifies every byte in the existing packet and returns the same receipt. An incompatible occupant raises `PacketConflict`, a subclass of `PacketError`. Keep the original UUID and inputs after an ambiguous failure, including a failure to sync the mailbox after publication. An abrupt writer exit before publication can leave a `.stage-*` directory. Readers use UUID paths, and an operator can remove abandoned stages once the producing process is confirmed stopped.
