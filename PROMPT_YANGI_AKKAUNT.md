# Continuation notes for orkestr

This is an internal handoff document. The public project documentation is in README.md.

## Project overview

orkestr is a Python 3.8+ standard-library-only multi-provider AI command-line tool. It supports OpenAI-compatible APIs, Gemini, Anthropic, and a fake provider for offline tests. Features include tier routing, fallback, retries, parallel tasks, optional review, file context, token budgets, planning, streaming, caching, model listing, and macOS Keychain support.

## Safety and collaboration

- Never ask the user to paste an API key, password, or token into chat. Use `orkestr keys set NAME` for interactive hidden input.
- Before editing, briefly state the intended changes. Provide complete files or precise patches when the user needs to apply them.
- Run offline tests after code changes and clearly report what was and was not tested. Do not claim unverified behavior works.
- Do not guess provider prices, model IDs, or free-tier limits. Verify current provider documentation when needed.
- Explain provider privacy and service terms where relevant.

## Current release status

Version 0.2.1. Core behavior and most offline tests have been exercised. Real provider requests, live provider streaming, macOS Keychain interaction, pipx installation, and Windows support have not been fully verified. In the current restricted environment, two HTTP test groups may skip because loopback server sockets cannot be opened.

## Follow-up priorities

1. Review user-provided `ping` and `models` output without requesting secret values.
2. Verify packaging and Keychain behavior on a normal macOS machine.
3. Consider Retry-After handling, cache TTL, and plan editing.
4. Add platform support only with tests.

## Test command

```bash
python3 -m unittest discover -s tests -v
```
