# Security

## Report a problem

Please do not open a public issue for a vulnerability. Use
[Report a vulnerability](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/security/advisories/new)
on GitHub. If that page is not available, open an issue that only asks for a private contact.

Only `main` is supported. The tag `v1.0.0` exists, but no release was published from it.

## What the proxy protects against

It judges tool calls that an agent, or text that misleads the agent, asks for. It assumes that the
client really asks the proxy and honours the answer: an agent that can reach a tool directly is not
protected.

Not covered: attacks on the host, a malicious operator, and tool *results* that carry injected text
to the agent. The README lists the current limits.

Defaults that matter:

- Missing checks deny. Each opt-out is marked `OPT-OUT` in `.env.example`.
- Without authentication the server listens on 127.0.0.1 and admin endpoints answer local requests
  only.
- With authentication, a caller can only act as the `agent_id` that matches its token's subject;
  admins can act for others.
- Arguments are not stored in the decision log, only the rules they matched.
- `/admin/policy/validate` runs submitted Python. Give the `admin` role accordingly.

## Releases

Pushing a tag `v*` runs `.github/workflows/release.yml`. It is written to:

1. run the tests, and stop if they fail
2. build and push the image to `ghcr.io`
3. list its components (Syft, SPDX and CycloneDX)
4. scan it with Trivy, and stop on HIGH or CRITICAL findings
5. sign it with Cosign, using the workflow's own identity
6. publish a GitHub release with those files

**No release has been made with it yet**, so none of these steps has been proven. The image is
pushed before the scan; use only images that have a GitHub release.

To verify a released image, check who signed it, not just that someone did:

```bash
cosign verify \
  --certificate-identity-regexp '^https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/stanchpillow55/safety-proxy-mcp-tools@sha256:<digest>
```

See also [DOCKER_SECURITY.md](DOCKER_SECURITY.md) and [POLICY_SIGNING.md](POLICY_SIGNING.md).
