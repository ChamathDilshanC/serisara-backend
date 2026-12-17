# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## [Unreleased]

### Added

- Repository created with one bootstrap commit made directly on `main` (`chore: initialize repository`), because an empty repository has no branch to open a pull request against. Every later change goes through a task branch and pull request.
- Backend governance and service documentation.
- Service foundation: typed settings that fail fast, JSON logs with request IDs, RFC 9457 errors, 100 KB body limit, CORS closed by default, liveness and readiness endpoints.
- CI: lint, format, strict types, tests with coverage, dependency audit, secret scan and OpenAPI export.
- Vercel configuration (not deployed).
