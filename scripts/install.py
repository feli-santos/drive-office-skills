#!/usr/bin/env python3
"""Copy the five bundled skills without replacing an existing installation."""
import argparse
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("gdrive", "docx", "xlsx", "pptx", "pdf")
TARGETS = {"codex": ".agents", "claude": ".claude", "gemini": ".gemini", "copilot": ".copilot"}


def contents(root):
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("refusing to compare or copy a skill containing symlinks")
        if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
            result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--harness", choices=TARGETS)
    where.add_argument("--target", type=Path, help="existing or new skills directory")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    target = (args.target or Path.home() / TARGETS[args.harness] / "skills").expanduser()
    try:
        pending, conflicts = [], []
        for name in SKILLS:
            source, dest = ROOT / "skills" / name, target / name
            if not (source / "SKILL.md").is_file():
                raise ValueError(f"bundle is missing {name}/SKILL.md")
            source_files = contents(source)
            if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
                conflicts.append(name)
            elif not dest.exists():
                pending.append(name)
            else:
                dest_files = contents(dest)
                if source_files == dest_files:
                    print(f"Already installed: {dest}")
                else:
                    conflicts.append(name)
        if conflicts:
            parser.exit(1, f"No changes made: existing skills differ: {', '.join(conflicts)}. Review them first.\n")
        for name in pending:
            dest = target / name
            if not args.dry_run:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copytree(ROOT / "skills" / name, dest, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
            print(f"{'Would install' if args.dry_run else 'Installed'}: {dest}")
    except (OSError, ValueError) as e:
        parser.exit(1, f"Install stopped: {e}\n")
    if not args.dry_run:
        print("Reload or restart the agent to discover the skills.")


if __name__ == "__main__":
    main()
