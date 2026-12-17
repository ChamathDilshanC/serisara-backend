# Coding standards

General principles are in the [main policy](https://github.com/ChamathDilshanC/serisara/blob/main/AGENTS.md); layer boundaries and framework rules are in [AGENTS.md](../AGENTS.md). This page covers style.

- **Format and lint:** Ruff, 100 columns. Do not hand-format.
- **Types:** `mypy --strict`. Use `X | None`, built-in generics, `Protocol` for provider interfaces, and Pydantic models at the edges.
- **Names:** modules and functions `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`. Put units in names: `distance_m`, `duration_s`.
- **Headers:** every substantial Python, SQL and JavaScript file starts with module name, description, author, created and last-modified dates. Skip empty `__init__.py` files.
- **Docstrings:** Google style on public functions and classes: purpose, then `Args`, `Returns` and `Raises` when they add something the signature does not say.
- **Comments:** explain why. No decorative separators and no commented-out code.
- **Errors:** raise a subclass of `AppError`. Catch narrow exceptions. Never use a bare `except`.
- **SQL:** lower-case keywords, qualified names in functions, numbered parameters, no string building from input.
- **Tests:** names describe behaviour, for example `test_non_owner_gets_403`. One behaviour per test.

## Adding a routing provider

Services know only the `RoutingProvider` protocol in `app/services/routing/base.py`. A new adapter implements it in its own module, records billable calls, and raises `ProviderError` or `ProviderQuotaError`. Then add its name to `ROUTING_PROVIDER` in `app/core/config.py` and choose it in `app/api/resources.py`. Cache keys contain the provider name, and `trip_routes` already accepts `mapbox`. A Mapbox adapter is **Proposed**; nothing of it exists.
