# GitHub release guide

## Repository description

**Description:** Multi-provider AI orchestration CLI in Python. Route tasks, fall back on errors, review outputs, and track token usage.

**Topics:** `python`, `cli`, `llm`, `ai`, `multi-provider`, `openai-compatible`, `gemini`, `ollama`, `automation`

## First push

Replace `GITHUB_USERNAME` and `REPO_NAME` with your values. Never commit API keys, `.env`, `keys.env`, personal task files, or generated reports.

```bash
cd "/path/to/orkestr"
```

```bash
git init
git branch -M main
git add .
git status --short
```

Review the status output for secrets before committing:

```bash
git commit -m "Prepare orkestr for public review"
```

Create an empty repository on GitHub, then connect and push:

```bash
git remote add origin https://github.com/GITHUB_USERNAME/REPO_NAME.git
git push -u origin main
```

## Before announcing a release

- Run tests on Python 3.8 and a current Python version.
- Confirm local HTTP adapter tests pass in CI.
- Check provider model IDs and terms against current official documentation.
- Make sure no credentials, personal prompts, or generated reports are in Git history.
- Choose a license and add its `LICENSE` file before describing the project as open source.
- Ensure README claims match tested behavior.

## Announcement draft

```text
orkestr is a Python command-line tool for working with multiple AI providers from one interface.

It supports task routing, provider fallback, parallel task execution, optional result review, and local token usage tracking. It uses the Python standard library at runtime and does not include telemetry.

This is an early project. Provider integrations and platform support still need broader testing. Feedback and bug reports are welcome through GitHub Issues.
```
