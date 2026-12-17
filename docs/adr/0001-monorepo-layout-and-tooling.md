# ADR 0001: Monorepo layout and tooling

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
Campus Drop by INNOVENTORS has a Django API, a React web app, a fake Swiggy MCP server and a generated TypeScript client. Three students ship it in seven days. The backend and frontend engineers work in parallel against one OpenAPI contract, so the generated types must be in the same repository as both consumers. The repository is private (BUILD_PROMPT §2.8).

## Decision
One private monorepo, laid out as in BUILD_PROMPT §4 and `docs/plans/M0-plan.md`:

```
apps/api/        uv project (Python 3.12): Django 5 + Django Ninja, project "config"; apps core, swiggy, campus (M0)
apps/fake-mcp/   separate uv project (Python 3.12): FastMCP server on :8765, mounts /food /im /dineout /scenes + fake OAuth
apps/web/        pnpm package: React 19 + TS strict + Vite (port 5173)
packages/api-client/  pnpm package: openapi-typescript output, committed
infra/           docker-compose.yml (api, web, fake-mcp; no DB service, see ADR 0003), Dockerfiles
docs/            adr/, PROGRESS.md, CHANGELOG.md, api.md, api-contract-m0.md, runbook.md, design-system.md
.github/workflows/ci.yml
```

Tooling versions are pinned:

| Tool | Version | Pinned in |
|---|---|---|
| Python | 3.12 | `.python-version` in each uv project, `requires-python = ">=3.12,<3.13"` |
| uv | current stable | CI action version |
| Node | 24 (LTS line) | `.nvmrc`, root `package.json` `engines.node` |
| pnpm | 12 (12.29.0) | root `package.json` `packageManager: "pnpm@12.29.0"` (corepack) |

- **pnpm workspace** (`pnpm-workspace.yaml`): `apps/web`, `packages/*`. The Python apps are not pnpm packages.
- **Two independent uv projects** (`apps/api`, `apps/fake-mcp`), each with its own `pyproject.toml` and `uv.lock`. They are not a uv workspace: the fake server must not import API code, so parity is proven by contract tests, not shared modules.
- Lint and format: ruff + `mypy --strict` (Python); ESLint + Prettier + `tsc --noEmit` (TS).
- Secret hygiene: gitleaks in CI and pre-commit; a CI bundle-string check on `apps/web/dist` (strings listed in the `ship-check` skill).
- Conventional commits on feature branches; no direct commits to `main`.

## Alternatives
- **Separate repositories per app.** Rejected: the contract and generated client would drift, and cross-cutting changes need several PRs.
- **uv workspace covering api and fake-mcp.** Rejected: shared lockfile and accidental imports would weaken the "fake is an independent server" property.
- **Turborepo or Nx.** Rejected for M0: two JS packages do not justify another tool. Revisit if build times hurt.
- **npm or yarn.** Rejected: the team already installed pnpm 12 via corepack and the kit's commands assume pnpm.

## Consequences
- One `docker compose -f infra/docker-compose.yml up` runs api, web and fake-mcp.
- After every API change, `pnpm -C packages/api-client generate` must run with the API up, and the generated file is committed. CI fails if the regenerated client differs from the committed one.
- Node 24 and pnpm 12 are recent; CI must pin the same versions to avoid lockfile churn.
- Python dependencies outside BUILD_PROMPT §3 still need team approval (the M0 list was approved on 15 Dec).
