# Security Policy

Report suspected vulnerabilities privately through [GitHub private vulnerability reporting](https://github.com/penica/character_mcp/security/advisories/new) if available. If GitHub reporting is unavailable, contact the repository owner privately. Include the affected commit or version, impact, and reproduction details using synthetic data. Keep credentials, private artwork, and undisclosed vulnerability details out of public issues.

Security fixes target the current `main` branch. Supported release versions will be listed here once releases are published.

Use a dedicated `--edit-root` containing only inputs intended for MCP callers. The image tools can read those inputs and create job outputs under that root. Review confirmations are caller attestations. Limit access to trusted clients. `--comfy-url` accepts a loopback service URL. When `--enable-qwen-reference` is set, the generation tool uploads authorized job inputs to that local ComfyUI instance and retains raw output separately from protected candidates.

The server listens on loopback and has no built-in authentication. When using a reverse proxy, restrict access to the intended network. Use authentication and TLS for access beyond a trusted local network. Logs can contain client addresses and session identifiers. Redact those identifiers before sharing logs.
