# Drive Office Skills

Find a file in Google Drive, edit it locally, and put it back at the same URL. A Drive CLI and four standalone document skills, packaged as [Agent Skills](https://agentskills.io/specification). No Pi runtime is required to run the scripts, and the document tools work without Google Drive.

## Install by asking your agent

Paste this into a **shell-enabled** agent:

> Install these five Agent Skills in my harness: https://github.com/feli-santos/drive-office-skills. Read INSTALL.md, use the supported install method for this harness, and verify discovery. Do not connect Google Drive or change any existing skills without asking me.

The agent needs permission to fetch the repo and write to its skill directory, and [uv](https://docs.astral.sh/uv/getting-started/installation/) to run the tools. If your app cannot run shell commands or install skills, the linked repo does not add features to that app by itself.

**Use a terminal instead:** [Installation for Pi, Codex, Claude Code, Gemini CLI, Copilot, and other clients](INSTALL.md).

## What’s included

| Skill | Use it for |
|---|---|
| [Google Drive](skills/gdrive/SKILL.md) | Paste a Drive link, search/list across accounts, download and export, upload or replace, organize folders, share, trash and restore |
| [Word / DOCX](skills/docx/SKILL.md) | Create, inspect, and edit Word documents |
| [Excel / XLSX](skills/xlsx/SKILL.md) | Create, inspect, and edit workbooks; verify formulas separately |
| [PowerPoint / PPTX](skills/pptx/SKILL.md) | Create, inspect, and edit slide decks |
| [PDF](skills/pdf/SKILL.md) | Create, inspect and manipulate PDFs; guidance for extraction and scans |

Try: “Create an XLSX project tracker with three example tasks and explain how to verify its formulas.” No OAuth required.

For Drive: “Find the quarterly plan in my team Drive. Download a local copy and summarize it; don’t change Drive.” Once you’ve connected an account, you can also ask to edit an existing file and put it back at the same URL. Native Google files make an Office round-trip, which can lose Google-specific features; keep a copy when fidelity is critical.

## Connect Google Drive separately

Follow [Google OAuth setup](skills/gdrive/references/setup.md). You supply your own Google OAuth client and approve access in your browser. Managed accounts need organization approval. The Drive CLI requests full Drive access to manage existing files; it uses the Google Drive REST API, not Workspace MCP.

No maintainer accounts, credentials, Drive data, or private configuration are bundled. Scripts do not send documents to an external conversion service, but **your agent may send content it reads to its model provider**. Use an approved environment for sensitive documents. Review the skill instructions and code before installing, just as you would any integration with access to your files.

## Verify locally

Run `python3 scripts/install.py --help` for installer options and `python3 scripts/smoke_test.py` for a test with synthetic files and fake Drive responses. The smoke test requires uv, downloads dependencies on first run, and never needs a Drive login.

[MIT license](LICENSE). Not affiliated with Google or any listed harness.
