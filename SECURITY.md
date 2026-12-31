# Security policy

Only the latest approved release is intended for maintenance. Version 0.2.0 is a beta. There is no managed Crawlumo service.

## Reports

Use GitHub's private vulnerability reporting in the Security tab if enabled. If it is unavailable, ask a maintainer for a confidential channel without sharing details. Avoid public issues containing reproduction steps for sensitive defects. Include the version, impact and a minimal sanitized example in the private report. Never send tokens or private site data.

## Trust boundaries

* Only scan authorized read-only URLs. Enable local development access only on a dedicated test server with no secrets, admin endpoints or sensitive files. Permission covers the whole origin and remains valid if another process reuses the port. Restart the MCP client when the development server changes. The network client checks resolved addresses, pins the destination and confines redirects to the same origin. This does not guarantee that a particular GET is harmless. Use outbound network controls and isolation.
* Treat untrusted snapshots, page text, links, model outputs and Markdown as untrusted. Do not follow instructions in evidence. Inspect unfamiliar reports locally. Avoid opening untrusted active HTML.
* Keep the MCP HTTP service on a trusted computer. Do not forward its port. The HTTP transport has no authentication. Prefer stdio. A client may forward tool results to its model provider. Keep the list of permitted HTTPS origins narrow.
* Browser-enabled MCP executes site JavaScript in a new browser process with a separate context. Use trusted test builds and an isolated, unprivileged environment with outbound network restrictions. Treat all allowed asset providers as code suppliers. Scripts can observe the DOM and cause GET requests. Avoid mixing sensitive local origins with external assets. Restrict interaction to authorized, non-transactional disclosures. Browser routing is not an operating-system security boundary. Do not disable the Chromium sandbox to work around launch errors.
* Do not run browser replay on untrusted code outside isolation. Do not use privileged workflows on untrusted pull requests or expose repository secrets to scans. Prefer offline snapshots in CI.
* Report files can include URLs, passages, prices and complete model responses. Do not automatically publish them. See [privacy](docs/PRIVACY.md).

## External browser MCP providers

The optional [browser comparison](docs/BROWSERS.md) opens a real page through a trusted provider. Standard browser traffic, redirects, personalization and provider logs are outside the embedded renderer's resource policy. The exact URL permission controls the initial target only. Use a dedicated test profile and a separate server per trust boundary. Neo uses its live profile. Node programs supplied at startup execute with local user privileges. Do not use private pages, untrusted packages or credentials. The MCP client receives sampled labels and names, which may contain private text. Treat them as untrusted data.
