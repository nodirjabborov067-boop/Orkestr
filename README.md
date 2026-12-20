# orkestr

> One terminal. Multiple AI providers. Route tasks, fall back on errors, and review results.

**orkestr** is a lightweight multi-provider AI command-line tool built with the Python standard library. Route simple tasks to a preferred provider, use fallback providers when requests fail, run task lists in parallel, and optionally ask another model to review results.

![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)
![No runtime dependencies](https://img.shields.io/badge/runtime%20dependencies-none-2ea44f)

> Early project: provider integrations and packaging need broader testing before production use. No license has been selected yet.

## Features

- Providers: Gemini, Groq, OpenRouter, DeepSeek, OpenAI, Anthropic, Ollama, and custom OpenAI-compatible servers.
- Task routing across `easy`, `hard`, and `review` provider tiers.
- Provider fallback, cooldown after HTTP 429, retries for temporary failures, and parallel task execution.
- Optional independent review with `VERDICT: OK` or `VERDICT: FIX`.
- Interactive chat, task planning, streaming, response cache, and token usage tracking.
- API keys from environment variables, macOS Keychain, or a permission-restricted `~/.orkestr/keys.env` file.
- Optional file context with checks against common secret files and a configurable file size limit.
- No telemetry and no third-party runtime dependencies.

## Requirements

- Python 3.8 or newer
- macOS or Linux for the included installer; direct Python execution may work elsewhere, but Windows is not currently supported

## Install

Clone the repository, enter its directory, then run:

```bash
bash install.sh
```

The installer places the command in `~/.local/bin`. Open a new terminal if the installer adds that directory to your PATH. You can also run the script directly without installing:

```bash
python3 orkestr.py --help
```

Optional pipx installation:

```bash
pipx install .
```

## Quick start

Initialize local configuration and a sample task file:

```bash
orkestr init
```

Run the sample without API keys:

```bash
orkestr run tasks.txt --demo
```

Add a provider key securely. The key is entered at a hidden prompt; never put it in a command or chat:

```bash
orkestr keys set gemini
```

Check provider readiness and make a real API request:

```bash
orkestr providers
orkestr ping gemini
orkestr ask "Hello, briefly introduce yourself" --provider gemini
```

API requests may use paid quota. Check your provider's current pricing and terms before sending requests. A ChatGPT subscription does not automatically include API usage.

## Common commands

| Command | Purpose |
|---|---|
| `orkestr init` | Create local configuration and sample tasks |
| `orkestr keys set/list/remove NAME` | Manage provider credentials without displaying values |
| `orkestr providers` | Show configured providers and tier order |
| `orkestr ping [NAME]` | Send a small real request to check a provider |
| `orkestr models NAME` | Ask a provider for its available models, where supported |
| `orkestr ask "QUESTION" --provider NAME` | Ask one question |
| `orkestr ask "QUESTION" --file path/to/file.py` | Include a permitted text file as context |
| `orkestr chat` | Start an interactive conversation |
| `orkestr run tasks.txt --review` | Run tasks and ask another provider to review results |
| `orkestr plan "Build a small app" --n 6` | Create a task plan |
| `orkestr usage` | Show recorded token usage and configured cost estimates |
| `orkestr cache info` | Inspect local response cache |

## Task file format

Put one task per line. Lines beginning with `#` are ignored.

| Prefix | Meaning |
|---|---|
| `!` | Force the hard tier |
| `~` | Force the easy tier |
| `provider:` | Force a specific provider, for example `gemini: Explain recursion` |
| `---` | Separate multiline task blocks |

Unmarked tasks use a simple heuristic. Long prompts and prompts containing terms such as analysis, debugging, architecture, or security are treated as hard tasks.

Example:

```text
~Translate “good morning” into Uzbek.
!Review this function for security issues.
gemini: Explain how DNS works in three sentences.
```

## Configuration

Configuration is stored at `~/.orkestr/config.json`. Provider entries use `kind`, optional `base_url`, `key_env`, and `model`. For example, add a local OpenAI-compatible server under `providers`:

```json
"lmstudio": {
  "kind": "openai",
  "base_url": "http://localhost:1234/v1",
  "key_env": null,
  "model": "MODEL_ID"
}
```

Then add `"lmstudio"` to the desired tier list. Model identifiers and API capabilities vary by provider and change over time; use each provider's current documentation. Do not assume a model is free or available.

To set a model override for a configured provider:

```bash
export ORKESTR_MODEL_GEMINI="MODEL_ID"
```

Optional `prices` values are user-supplied USD per one million input and output tokens. The tool does not guess prices:

```json
"prices": {
  "gemini": [INPUT_USD_PER_1M, OUTPUT_USD_PER_1M]
}
```

## Security and privacy

- Never commit API keys, `.env` files, `keys.env`, personal task files, or generated reports.
- Keys entered with `orkestr keys set` are hidden while typing. The local key file is restricted to the current user where supported.
- Prompts and included files are sent to the selected provider. Review that provider's privacy policy and terms first.
- Common secret files (including `.env`, private key files, and `~/.orkestr`) are blocked from file context. This is a safeguard, not a substitute for reviewing what you send.
- Cached responses and usage records are stored locally. Avoid caching sensitive prompts.

## Development and tests

Run the offline test suite:

```bash
python3 -m unittest discover -s tests -v
```

The tests cover routing, fallback, budgeting, key handling, task parsing, file context, caching, retries, planning, and HTTP adapters using a local fake server. Environments that prohibit loopback server sockets will skip the HTTP server test groups; run them in a normal local or CI environment.

## Project status

The project is an early release. Real provider calls, actual provider streaming behavior, macOS Keychain interaction, and Windows support have not been fully verified. Review model IDs, provider terms, and pricing before use. Contributions and bug reports are welcome through GitHub Issues.

## License

No license has been selected. Until a `LICENSE` file is added, do not assume the code is available for reuse or redistribution.
