# Contributing to Muse Gateway

English and Portuguese are welcome. **Pode abrir uma issue ou enviar um PR em português.** Veja o [guia do projeto](docs/README.md) e o [mapa do código](docs/pt-BR/architecture.md#mapa-do-código).

## Report a problem

Search [existing issues](https://github.com/Echiiiro453/muse-gateway/issues) first. For a new report, include the gateway version, OS, client version, endpoint, streaming mode, minimal steps and expected result. Replace account data with synthetic values. A request ID and HTTP status are usually enough to start.

Never post cookies, API keys, raw logs, private media links, real conversations or state files. [Report vulnerabilities privately](SECURITY.md#reporting-a-vulnerability).

## Develop locally

Use a clean checkout, separate from a running gateway. The offline tests use synthetic providers. You don't need a Muse session, microphone, browser, scheduled task or real key.

1. Fork the project, clone your fork and create a branch from `main`.
2. Use Python 3.11–3.13 and Node.js 24 for the full test suite. Create a virtual environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on Linux/macOS or `.\.venv\Scripts\Activate.ps1` in PowerShell.
3. Install runtime and test dependencies:

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
```

For the optional WebRTC tests, install `python -m pip install -r requirements-rtc.txt` on Python 3.11. Use a fresh terminal without production `MUSE_*` settings. Never point tests at a live state directory.

## Verify changes

Run the most relevant checks first. All commands below start at the repository root.

| Area | Command |
| --- | --- |
| Documentation links and examples | `python -m pytest tests/test_documentation.py tests/test_sdk_contract.py::test_documented_tool_example -q` |
| API and tool calls | `python -m pytest tests/test_sdk_contract.py tests/test_bateria_api_adapters.py tests/test_issue12_anthropic.py -q` |
| Turn recovery | `python -m pytest tests/test_turn_policy_repro.py -q` |
| Windows assistant | `python -m unittest discover -s tests -p test_muse_facil.py -v` |
| Full suite | `python -m pytest tests -q -ra` |

Add a failing regression case for a bug, then verify it with the fix. Keep existing assertions. Use fake clients and isolated temporary state. Live benchmarks, attachment probes and voice calls use the real account and require a separate decision by its owner.

## Submit a pull request

- Keep one purpose per PR. Describe the user impact, tests, skips and any change to compatibility or privacy.
- Keep the Python gateway browser-free. Preserve local authentication, per-request tool permissions and the client's control over execution.
- Update both landing pages for shared entry points. Put detailed guides in [`docs/`](docs/README.md) and link them from the index. Keep generated logs and local reports out of Git.
- Bump `__version__` in [`muse/__init__.py`](muse/__init__.py) using SemVer and add the matching entry to [CHANGELOG.md](CHANGELOG.md). Check it against the base branch before merge.
- Review `git diff --cached --stat` and `git diff --cached --check`. Stage files explicitly. Wait for CI before merging.

Maintainers verify the deployed version and record the commit after deployment. Tags and GitHub releases require separate approval. Pushing a version tag triggers the Docker publication workflow.
