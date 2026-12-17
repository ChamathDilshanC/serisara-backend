# Quality gates

**Status: Proposed.** The tools arrive with the service foundation. Until then this repository has no automated check.

| Gate | Threshold |
| --- | --- |
| Format and lint (Ruff) | No findings |
| Types (`mypy --strict` on `app`) | No errors |
| Tests | All pass |
| Coverage on `app` | At least 85 percent |
| Dependency audit (`pip-audit`) | No known vulnerability |
| Secret scan (Gitleaks) | No finding |

A pull request merges only when every gate passes on its latest commit.
