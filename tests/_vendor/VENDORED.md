# Vendored: onebot-stub

`onebot_stub/` is a verbatim copy of `src/onebot_stub/` from the private repository
`mouse9527/onebot-stub` (our own code, same owner as this fork):

- commit: `640279e4d737a483d9d79c23966d4d51f2a910fd`
- copied by: `scripts/vendor-stub.sh`

Why: the integration tests in `tests/test_stub_integration.py` replay OneBot v11 scenarios with the
real stub, and CI's `GITHUB_TOKEN` cannot read another private repository. Vendoring a pinned commit
avoids adding tokens, deploy keys or secrets to this repository.

Do not edit files under `onebot_stub/` by hand. To update: `scripts/vendor-stub.sh <ref>` on a
machine with SSH read access to the stub repository, then commit the result.

Runtime dependencies of the stub: `aiohttp`, `PyYAML` (CI installs them next to the Hermes venv).
