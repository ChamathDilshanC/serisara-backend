# Contributing to the Serisara - සැරිසරා backend

ChamathDilshanC is the sole listed maintainer. The [main contributing guide](https://github.com/ChamathDilshanC/serisara/blob/main/CONTRIBUTING.md) covers the workflow: branches, commits, pull requests, merging and permanent branch preservation. The binding rules are in [AGENTS.md](AGENTS.md) ([CLAUDE.md](CLAUDE.md) for Claude Code). This page adds what is specific to the service.

1. Install Git, [uv](https://docs.astral.sh/uv/), Node.js and Docker, then follow the [README](README.md).
2. Branch from an up-to-date `main`.
3. Write code and tests to the [coding standards](docs/CODING_STANDARDS.md).
4. Run every command in [quality gates](docs/QUALITY_GATES.md).
5. Update the affected documents and [CHANGELOG.md](CHANGELOG.md). An endpoint change always touches [docs/API_SPEC.md](docs/API_SPEC.md); a migration always touches [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md).
6. Open a pull request with the sections required by the main policy. After it merges, bump the pointer in the main repository.

Never put keys, tokens, personal data or exact user locations in code, tests, issues or logs.
