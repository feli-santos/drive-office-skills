# Install Drive Office Skills

1. Identify the current harness and whether the user wants user-wide or project-only installation. If not specified, use user-wide where supported. Do not assume the agent can write outside its workspace; ask before requesting escalation.
2. Fetch this repository from its GitHub HTTPS URL. Review the five `SKILL.md` files and scripts before installation. Only install these skills, not all settings from another harness. If a skill with the same name already exists, keep it and report the conflict; ask the user before replacing or disabling it.
3. Check `uv --version`. If absent, use the [official uv installation methods](https://docs.astral.sh/uv/getting-started/installation/) with the user's approval; do not silently install system packages. uv supplies the Python dependencies on first use. Rendering or OCR may need extra tools noted by the individual skills.
4. Use the harness's native method when available, or copy the five intact skill directories. Then reload or restart the harness and verify it sees `gdrive`, `docx`, `xlsx`, `pptx` and `pdf`. Try a local document sample; don't read Drive as a test unless requested.

## Pi

After checking for existing names, install as a Pi package:

```sh
pi install git:github.com/feli-santos/drive-office-skills
```

Then run `/reload` or restart. The package declares skills only, with no extension hooks or npm runtime dependencies. On Pi, keep one copy per skill name; do not use both the Pi package and the copy installer below.

## Other clients

Clone to a location you own:

```sh
git clone https://github.com/feli-santos/drive-office-skills.git
cd drive-office-skills
```

Run the command for **your** client, or use its UI to install the directories in `skills/`. The installer requires Python 3.10+, copies only the bundle, does not overwrite an existing skill directory, and does not install dependencies, change agent settings, or connect accounts. On Windows, use `py -3` instead of `python3` as needed.

| Client | User-wide install | Destination |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills) | `python3 scripts/install.py --harness codex` | `~/.agents/skills` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `python3 scripts/install.py --harness claude` | `~/.claude/skills` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `python3 scripts/install.py --harness gemini` | `~/.gemini/skills` |
| [GitHub Copilot](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) | `python3 scripts/install.py --harness copilot` | `~/.copilot/skills` |
| Other Agent Skills client | `python3 scripts/install.py --target <client-skill-directory>` | Per client docs |

For a project install, pass the **project's own path** as `--target`, e.g. `/path/to/project/.agents/skills` (Codex or Gemini CLI), or `/path/to/project/.claude/skills` (Claude Code). Do not use `--harness` and `--target` together. A dry run with `--dry-run` shows the paths and detects conflicts without writing.

If your agent supports shell commands and reading files but does not discover `SKILL.md`, keep the clone and tell the agent to read the relevant `skills/<name>/SKILL.md` explicitly each time. If the agent cannot write to its skill directory, run the installer in your own terminal. A sandboxed agent may not be able to run OAuth; complete it in a trusted environment with local browser and loopback access.

## Updates and removal

For Pi, use its normal package update/removal commands. For a copied install, first inspect what’s installed; to update, back up the old directories and copy a reviewed newer version to their place. To remove, delete **only** the skill directories you installed in that target. Credentials live separately and are not removed by uninstalling skills. See [Drive setup](skills/gdrive/references/setup.md) for logout and revocation.
