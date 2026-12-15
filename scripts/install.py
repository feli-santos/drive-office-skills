#!/usr/bin/env python3
"""Copy the five bundled skills without replacing an existing installation."""
import argparse
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("gdrive", "docx", "xlsx", "pptx", "pdf")
TARGETS = {"codex": ".agents", "claude": ".claude", "gemini": ".gemini", "copilot": ".copilot"}


def bundle_paths(name):
    script = "gdrive.py" if name == "gdrive" else f"{name}_tools.py"
    files = ["SKILL.md", "LICENSE", f"scripts/{script}"]
    if name == "gdrive":
        files.append("references/setup.md")
    return [Path(file) for file in files]


def bundled_file(root, relative):
    path = root / relative
    if any(p.is_symlink() for p in (path, path.parent, root)) or not path.is_file():
        raise ValueError(f"missing or unsafe bundle file: {root.name}/{relative}")
    return path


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
            files = {p: bundled_file(source, p) for p in bundle_paths(name)}
            if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
                conflicts.append(name)
            elif not dest.exists():
                pending.append((name, files))
            else:
                try:
                    equal = all(path.read_bytes() == bundled_file(dest, rel).read_bytes()
                                for rel, path in files.items())
                except ValueError:
                    equal = False
                if equal:
                    print(f"Already installed: {dest}")
                else:
                    conflicts.append(name)
        if conflicts:
            parser.exit(1, f"No changes made: existing skills differ: {', '.join(conflicts)}. Review them first.\n")
        for name, files in pending:
            dest = target / name
            if not args.dry_run:
                dest.mkdir(parents=True)
                for relative, source in files.items():
                    output = dest / relative
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with source.open("rb") as original, output.open("xb") as installed:
                        shutil.copyfileobj(original, installed)
                    shutil.copymode(source, output)
            print(f"{'Would install' if args.dry_run else 'Installed'}: {dest}")
    except (OSError, ValueError) as e:
        parser.exit(1, f"Install stopped: {e}\n")
    if not args.dry_run:
        print("Reload or restart the agent to discover the skills.")


if __name__ == "__main__":
    main()
