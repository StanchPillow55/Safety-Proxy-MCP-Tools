# Style Notes - Safety-Proxy

**Source Analysis:** README.md, docs/PROJECT_CONTEXT.md, docs/RUNBOOK.md

---

## Observed Style Rules

### Headings
- **Emoji prefixes** on H2 headers (🛡️, 🤖, 📊, ⚡)
- GitHub badges in header section
- H1 for project title; H2-H4 for sections

### Code Blocks
- Language-tagged blocks (python, bash, json, yaml)
- Inline backticks for file paths, env vars, metrics
- Command examples with copy-paste ready format

### Architecture Diagrams
- Simple ASCII flow: `Agent ⇄ MCP shim → Proxy → Engine → Models → Tool`
- Arrow characters: `→`, `⇄`, `↓`

### Documentation Structure
- `docs/` contains detailed guides per topic
- README is concise overview with links to deep-dives
- Separate playbooks in `docs/playbooks/`

### SLO Presentation
- Bullet list with specific targets (e.g., "p95 ≤ 150ms")
- Percentages and thresholds clearly stated

### Evidence
- README badges: `README.md:3-6`
- Emoji headers: `README.md:14-21`
- ASCII diagram: `README.md:67-72`
- SLO list: `README.md:232-236`
