#!/usr/bin/env python3
"""Exercise installation and local document tools with synthetic data."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def run(command, *, env=None, expected=0):
    # A cold uv run may download Python or build dependencies before the CLI starts.
    try:
        result = subprocess.run(command, env=env, encoding="utf-8", capture_output=True, timeout=300)
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.stdout or b"").decode("utf-8", errors="replace")
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
        raise RuntimeError(f"{command} timed out after {exc.timeout}s\n{stdout}\n{stderr}") from exc
    if result.returncode != expected:
        raise RuntimeError(f"{command} returned {result.returncode}:\n{result.stdout}\n{result.stderr}")
    return result.stdout


def require(condition, description):
    if not condition:
        raise RuntimeError(description)


def main():
    with TemporaryDirectory(prefix="drive-office-smoke-") as tmp:
        work = Path(tmp)
        skills = work / "skills"
        env = {**os.environ, "GDRIVE_HOME": str(work / "empty-drive-config"), "UV_PYTHON": sys.executable}
        bundle = work / "checkout"
        shutil.copytree(ROOT / "skills", bundle / "skills")
        (bundle / "scripts").mkdir()
        installer = bundle / "scripts/install.py"
        shutil.copyfile(ROOT / "scripts/install.py", installer)
        (bundle / "skills/gdrive/client_secret.json").write_text("synthetic local file")
        install = [sys.executable, str(installer), "--target", str(skills)]
        run([*install, "--dry-run"])
        require(not skills.exists(), "dry run wrote to the target")
        run(install)
        run(install)
        require(len(list(skills.glob("*/SKILL.md"))) == 5, "expected five installed skills")
        require(not (skills / "gdrive/client_secret.json").exists(), "installer copied a non-bundle file")
        manifest = skills / "gdrive/SKILL.md"
        manifest.write_text("existing skill\n")
        run(install, expected=1)
        require(manifest.read_text() == "existing skill\n", "installer overwrote a conflict")
        print("Installer: dry run, all five skills, idempotence, conflict protection")

        drive = skills / "gdrive/scripts/gdrive.py"
        run(["uv", "run", "--script", str(drive), "--help"], env=env)
        accounts = run(["uv", "run", "--script", str(drive), "accounts"], env=env)
        require(json.loads(accounts) == {"accounts": [], "default": None}, "non-empty account inventory")
        run(["uv", "run", "--script", str(drive), "auth", "../escape"], env=env, expected=2)
        run(["uv", "run", "--with", "google-api-python-client>=2.100", "--with", "google-auth-oauthlib>=1.2",
             "--with", "filelock>=3.32.7,<4", "python", "-m", "unittest", "discover", "-s", str(ROOT / "tests")], env=env)
        print("Drive: clean account inventory and offline OAuth, URL, download, edit and mutation tests")

        for kind in ("docx", "xlsx", "pptx", "pdf"):
            script = skills / kind / "scripts" / f"{kind}_tools.py"
            tool = ["uv", "run", "--script", str(script)]
            source = str(work / f"source.{kind}")
            edited = str(work / f"edited.{kind}")
            run([*tool, "sample", source], env=env)
            before = json.loads(run([*tool, "inspect", source], env=env))
            if kind in ("docx", "pptx"):
                selector, index, count = ("--block", "2", "1") if kind == "docx" else ("--slide", "2", "2")
                run([*tool, "replace", source, edited, "KIT-17", "KIT-24", selector, index, "--expect", count], env=env)
            elif kind == "xlsx":
                run([*tool, "set-cell", source, edited, "Inventory", "B2", "20"], env=env)
            else:
                run([*tool, "rotate", source, edited, "2", "90"], env=env)
            after = json.loads(run([*tool, "inspect", edited], env=env))
            if kind in ("docx", "pptx"):
                require("KIT-17" in json.dumps(before) and "KIT-24" in json.dumps(after), f"{kind} edit missing")
            elif kind == "xlsx":
                row = after["sheets"][0]["preview"][1]
                require(row[1] == 20 and row[3] == "=B2*C2", "XLSX edit or formula preservation failed")
            else:
                require(after["page_count"] == 2 and after["pages"][1]["rotation"] == 90, "PDF rotation failed")
            require(before == json.loads(run([*tool, "inspect", source], env=env)), f"{kind} source changed")
            print(f"{kind.upper()}: create, inspect, edit, verify")


if __name__ == "__main__":
    main()
