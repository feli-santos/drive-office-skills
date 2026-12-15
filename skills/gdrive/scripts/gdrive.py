#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "google-api-python-client>=2.100",
#   "google-auth-oauthlib>=1.2",
#   "google-auth-httplib2>=0.2",
#   "filelock>=3.32.7,<4",
# ]
# ///
"""Google Drive CLI. Multi-account, URL-aware.

Config dir: $GDRIVE_HOME or ~/.config/pi-gdrive
  client_secret.json        OAuth "Desktop app" client (shared by all accounts)
  tokens/<account>.json     one token per account alias (e.g. personal, team)
  config.json               {"default": "<alias>"}

All output is JSON on stdout; errors are JSON on stderr with exit code 1.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import tempfile
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HOME = Path(os.environ.get("GDRIVE_HOME", Path.home() / ".config" / "pi-gdrive"))
TOKENS = HOME / "tokens"
CLIENT = HOME / "client_secret.json"
CONFIG = HOME / "config.json"
SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER = "application/vnd.google-apps.folder"
FIELDS = ("id,name,mimeType,size,modifiedTime,headRevisionId,parents,webViewLink,trashed,driveId,"
          "shortcutDetails(targetId,targetMimeType)")
SHORTCUT = "application/vnd.google-apps.shortcut"

# Google-native type -> (export mime, extension)
EXPORT = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
    "application/vnd.google-apps.script": ("application/vnd.google-apps.script+json", ".json"),
}
EXPORT_ALT = {  # --format overrides
    "pdf": "application/pdf", "txt": "text/plain", "csv": "text/csv", "md": "text/markdown",
    "html": "text/html", "zip": "application/zip", "odt": "application/vnd.oasis.opendocument.text",
    "docx": EXPORT["application/vnd.google-apps.document"][0],
    "xlsx": EXPORT["application/vnd.google-apps.spreadsheet"][0],
    "pptx": EXPORT["application/vnd.google-apps.presentation"][0],
}
# which --format values each native type accepts
FORMATS_FOR = {
    "application/vnd.google-apps.document": {"docx", "pdf", "txt", "md", "html", "odt"},
    "application/vnd.google-apps.spreadsheet": {"xlsx", "pdf", "csv", "zip"},
    "application/vnd.google-apps.presentation": {"pptx", "pdf", "txt"},
    "application/vnd.google-apps.drawing": {"pdf"},
}
# Office extension -> Google-native type (for --convert)
IMPORT = {
    ".docx": "application/vnd.google-apps.document", ".doc": "application/vnd.google-apps.document",
    ".odt": "application/vnd.google-apps.document", ".txt": "application/vnd.google-apps.document",
    ".md": "application/vnd.google-apps.document", ".html": "application/vnd.google-apps.document",
    ".xlsx": "application/vnd.google-apps.spreadsheet", ".xls": "application/vnd.google-apps.spreadsheet",
    ".csv": "application/vnd.google-apps.spreadsheet", ".ods": "application/vnd.google-apps.spreadsheet",
    ".pptx": "application/vnd.google-apps.presentation", ".ppt": "application/vnd.google-apps.presentation",
    ".odp": "application/vnd.google-apps.presentation",
}
OFFICE_MIME = {
    ".docx": EXPORT_ALT["docx"], ".xlsx": EXPORT_ALT["xlsx"], ".pptx": EXPORT_ALT["pptx"],
    ".md": "text/markdown", ".csv": "text/csv",
}


class Fail(Exception):
    pass


def out(obj):
    # ASCII escapes keep JSON writable on legacy console/pipe encodings.
    print(json.dumps(obj, indent=2))


# ---------------------------------------------------------------- accounts / auth
def load_config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save_config(cfg: dict):
    write_secret(CONFIG, json.dumps(cfg, indent=2))


@contextmanager
def account_lock():
    from filelock import FileLock, Timeout

    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with FileLock(str(HOME / ".accounts.lock"), timeout=10, mode=0o600):
            yield
    except Timeout:
        raise Fail("account settings are busy; retry in a moment") from None


def write_secret(path: Path, data: str):
    fd, name = tempfile.mkstemp(dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def valid_alias(alias: str) -> bool:
    return alias != "auto" and bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", alias))


def alias_arg(alias: str) -> str:
    if not valid_alias(alias):
        raise argparse.ArgumentTypeError("use 1–64 lowercase letters, digits, '-' or '_'; 'auto' is reserved")
    return alias


def accounts() -> list[str]:
    return sorted(p.stem for p in TOKENS.glob("*.json") if valid_alias(p.stem) and not p.is_symlink())


def creds_for(alias: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    tok = TOKENS / f"{alias}.json"
    try:
        snapshot = tok.read_bytes()
        # Token JSON embeds client info, so refresh works with per-account clients too.
        creds = Credentials.from_authorized_user_info(json.loads(snapshot), SCOPES)
    except FileNotFoundError:
        raise Fail(f"account '{alias}' not authorized. Run: gdrive.py auth {alias}") from None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise Fail(f"saved credentials for '{alias}' are unreadable. Re-run: gdrive.py auth {alias}") from None
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:  # revoked / expired refresh token
                raise Fail(f"token for '{alias}' could not be refreshed. "
                           f"Re-run: gdrive.py auth {alias}") from None
            with account_lock():
                try:
                    unchanged = tok.read_bytes() == snapshot
                except FileNotFoundError:
                    unchanged = False
                if not unchanged:
                    raise Fail(f"credentials for '{alias}' changed during refresh; retry")
                write_secret(tok, creds.to_json())
        else:
            raise Fail(f"token for '{alias}' invalid. Re-run: gdrive.py auth {alias}")
    return creds


_services: dict = {}


def svc(alias: str):
    if alias not in _services:
        from googleapiclient.discovery import build
        _services[alias] = build("drive", "v3", credentials=creds_for(alias), cache_discovery=False)
    return _services[alias]


def cmd_auth(a):
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    client = HOME / f"client_secret.{a.alias}.json"  # optional per-account OAuth client
    if not client.exists():
        client = CLIENT
    if not client.exists():
        raise Fail(f"missing OAuth client file: {CLIENT}. See SKILL.md 'One-time setup'.")
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    TOKENS.mkdir(exist_ok=True, mode=0o700)
    cfg = load_config()
    bound_email = cfg.get("emails", {}).get(a.alias)
    if a.email and bound_email and a.email.strip().casefold() != bound_email.casefold():
        raise Fail("this alias is bound to another account; use a new alias")
    expected = bound_email or a.email
    kw = {"prompt": "consent select_account", "access_type": "offline"}
    if expected:
        kw["login_hint"] = expected.strip()
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
        with redirect_stdout(sys.stderr):
            creds = flow.run_local_server(port=8765 if a.no_browser else 0, open_browser=not a.no_browser,
                                          timeout_seconds=300,
                                          authorization_prompt_message=("Open this URL to authorize locally: {url}"
                                                                        if a.no_browser else None),
                                          **kw)
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
        email = service.about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]
    except HttpError as e:
        raise Fail(f"Drive account check failed (HTTP {e.resp.status}). Check that the Drive API is enabled.") from None
    except Exception as e:
        raise Fail(f"OAuth did not complete ({type(e).__name__}). Check the desktop client, "
                   "browser consent, and administrator policy; then retry.") from None
    with account_lock():
        cfg = load_config()
        current = cfg.get("emails", {}).get(a.alias)
        if any(e and email.casefold() != e.strip().casefold() for e in (expected, current)):
            raise Fail("the signed-in account does not match the expected account; saved credentials were not changed")
        if not cfg.get("default") and not accounts():
            cfg["default"] = a.alias
        cfg.setdefault("emails", {})[a.alias] = email
        # Persist the binding before installing the token; an interrupted attempt must not leave an unbound token.
        save_config(cfg)
        write_secret(TOKENS / f"{a.alias}.json", creds.to_json())
    out({"authorized": a.alias, "default": cfg["default"]})


def cmd_accounts(a):
    if a.set_default:
        with account_lock():
            cfg = load_config()
            if a.set_default not in accounts():
                raise Fail(f"unknown account '{a.set_default}'")
            cfg["default"] = a.set_default
            save_config(cfg)
    else:
        cfg = load_config()
    rows = [{"alias": x} for x in accounts()]
    if a.show_emails:
        for row in rows:
            row["email"] = cfg.get("emails", {}).get(row["alias"])
    out({"accounts": rows, "default": cfg.get("default")})


def cmd_logout(a):
    tok = TOKENS / f"{a.alias}.json"
    with account_lock():
        if not tok.exists():
            raise Fail(f"unknown account '{a.alias}'")
        cfg = load_config()
        tok.unlink()
        cfg.get("emails", {}).pop(a.alias, None)
        if cfg.get("default") == a.alias:
            cfg["default"] = None
        save_config(cfg)
    out({"removed": a.alias})


# ---------------------------------------------------------------- id / account resolution
FILE_ID = re.compile(r"[a-zA-Z0-9_-]{10,}")
GOOGLE_HOSTS = {"drive.google.com", "docs.google.com", "drive.usercontent.google.com"}


# Drive UI views that are not files/folders -> Drive 'q' for ls
VIEWS = {
    "shared-with-me": ("sharedWithMe = true and trashed = false", "sharedWithMeTime desc"),
    "recent": ("trashed = false and mimeType != 'application/vnd.google-apps.folder'", "viewedByMeTime desc"),
    "starred": ("starred = true and trashed = false", "folder,name"),
    "trash": ("trashed = true and 'me' in owners", "modifiedTime desc"),
    "shared-drives": (None, None),
}


def google_url(ref: str):
    try:
        parts = urlsplit(ref)
    except ValueError:
        return None
    if parts.scheme in ("http", "https") and parts.netloc.lower() in GOOGLE_HOSTS:
        return parts
    return None


def parse_view(ref: str) -> str | None:
    ref = ref.strip()
    if ref.lower() in VIEWS:
        return ref.lower()
    parts = google_url(ref)
    if parts and parts.hostname == "drive.google.com":
        m = re.fullmatch(r"/drive(?:/u/\d+)?/([a-z-]+)/?", parts.path)
        if m and m[1] in VIEWS:
            return m[1]
    return None


def parse_id(ref: str) -> str:
    ref = ref.strip()
    if parse_view(ref):
        raise Fail("a Drive view is not a file or folder; use ls with this link")
    if ref in ("root", "my-drive", "mydrive"):
        return "root"
    if FILE_ID.fullmatch(ref):
        return ref
    parts = google_url(ref)
    if parts:
        path = parts.path.rstrip("/")
        if parts.hostname == "drive.google.com" and (
            not path or re.fullmatch(r"/drive(?:/u/\d+)?(?:/(?:home|my-drive|root))?", path)
        ):
            return "root"
        if "/forms/d/e/" in path:
            raise Fail("published Form URLs do not include a Drive file ID; use the editor URL")
        m = re.search(r"/(?:d|folders)/([a-zA-Z0-9_-]{10,})(?:/|$)", path)
        if m:
            return m[1]
        ids = parse_qs(parts.query).get("id", [])
        if len(ids) == 1 and FILE_ID.fullmatch(ids[0]):
            return ids[0]
    raise Fail("use a supported Google Drive/editor URL or raw file ID")


def ordered_accounts(pref: str | None) -> list[str]:
    accs = accounts()
    if not accs:
        raise Fail("no accounts authorized. Run: gdrive.py auth <alias>  (see SKILL.md)")
    if pref and pref != "auto":
        if pref not in accs:
            raise Fail(f"unknown account '{pref}'. Known: {accs}")
        return [pref]
    d = load_config().get("default")
    return sorted(accs, key=lambda x: x != d)


def resolve(ref: str, pref: str | None, fields: str = FIELDS, follow: bool = True):
    """Return (account, file_metadata). With --account auto, tries each account.
    Shortcuts are followed to their target unless follow=False."""
    from googleapiclient.errors import HttpError

    fid = parse_id(ref)
    errors = {}
    aliases = [default_account(pref)] if fid == "root" else ordered_accounts(pref)
    for acc in aliases:
        try:
            meta = svc(acc).files().get(fileId=fid, fields=fields, supportsAllDrives=True).execute()
            if follow and meta.get("mimeType") == SHORTCUT:
                tid = meta["shortcutDetails"]["targetId"]
                meta = svc(acc).files().get(fileId=tid, fields=fields, supportsAllDrives=True).execute()
            return acc, meta
        except HttpError as e:
            errors[acc] = f"HTTP {e.resp.status}"
        except Fail as e:
            errors[acc] = str(e)
    raise Fail(f"file {fid} not accessible from any account: {errors}")


def default_account(pref: str | None) -> str:
    if pref and pref != "auto":
        return ordered_accounts(pref)[0]
    aliases = accounts()
    if not aliases:
        raise Fail("no accounts authorized. Run: gdrive.py auth <alias> (see SKILL.md)")
    default = load_config().get("default")
    if default not in aliases:
        raise Fail("no usable default account; pass -a <alias> or run accounts --set-default <alias>")
    return default


def short(m: dict, acc: str | None = None) -> dict:
    r = {k: m[k] for k in ("id", "name", "mimeType", "size", "modifiedTime", "webViewLink", "parents")
         if k in m}
    if m.get("trashed"):
        r["trashed"] = True
    if acc:
        r["account"] = acc
    return r


def q_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


def list_children(acc, parent_id, extra_q=None, limit=200):
    q = [f"'{parent_id}' in parents", "trashed = false"]
    if extra_q:
        q.append(extra_q)
    return paged(acc, " and ".join(q), limit)


def paged(acc, q, limit, order="folder,name"):
    files, token = [], None
    kw = {} if "fullText" in q else {"orderBy": order}  # Drive rejects orderBy with fullText
    while len(files) < limit:
        r = svc(acc).files().list(
            q=q, pageSize=min(1000, limit - len(files)), pageToken=token,
            fields=f"nextPageToken,incompleteSearch,files({FIELDS})", supportsAllDrives=True,
            includeItemsFromAllDrives=True, corpora="allDrives", **kw,
        ).execute()
        if r.get("incompleteSearch"):
            raise Fail("Drive reported an incomplete listing across shared drives")
        files += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            break
    return files


# ---------------------------------------------------------------- commands
def cmd_info(a):
    fields = (FIELDS + ",createdTime,shared,md5Checksum,version,capabilities(canEdit,canDelete,canTrash,"
              "canShare,canDownload,canMoveItemWithinDrive,canRename,canAddChildren)")
    acc, m = resolve(a.ref, a.account, fields=fields)
    r = {k: v for k, v in m.items() if k != "shortcutDetails"}
    r["account"] = acc
    r["native"] = m["mimeType"] in EXPORT
    if m["mimeType"] in EXPORT:
        r["exports_as"] = EXPORT[m["mimeType"]][1]
    out(r)


def cmd_ls(a):
    view = parse_view(a.ref) if a.ref else None
    if view == "shared-drives":
        acc = default_account(a.account)
        drives, token = [], None
        while len(drives) < a.limit:
            r = svc(acc).drives().list(pageSize=min(100, a.limit - len(drives)), pageToken=token,
                                      fields="nextPageToken,drives(id,name)").execute()
            drives += r.get("drives", [])
            token = r.get("nextPageToken")
            if not token:
                break
        out({"account": acc, "view": view, "count": len(drives), "drives": drives})
        return
    if view:
        acc = default_account(a.account)
        q, order = VIEWS[view]
        files = paged(acc, q, a.limit, order=order)
        out({"account": acc, "view": view, "count": len(files), "files": [short(f) for f in files]})
        return
    if a.ref and parse_id(a.ref) != "root":
        acc, m = resolve(a.ref, a.account)
        if m["mimeType"] != FOLDER:
            out([short(m, acc)])
            return
        pid = m["id"]
    else:
        acc, pid = default_account(a.account), "root"
    files = list_children(acc, pid, limit=a.limit)
    out({"account": acc, "folder": pid, "count": len(files),
         "files": [short(f) for f in files]})


def cmd_search(a):
    parent = parse_id(a.parent) if a.parent else None
    if parent == "root":
        accs = [default_account(a.account)]
    else:
        accs = ordered_accounts(a.account) if a.account not in (None, "auto") else accounts()
    if not accs:
        raise Fail("no accounts authorized")
    q = []
    if a.raw:
        q.append(a.query)
    else:
        q.append(f"(name contains '{q_escape(a.query)}'" +
                 (f" or fullText contains '{q_escape(a.query)}')" if a.fulltext else ")"))
    if a.type:
        t = {"doc": "application/vnd.google-apps.document",
             "sheet": "application/vnd.google-apps.spreadsheet",
             "slides": "application/vnd.google-apps.presentation",
             "folder": FOLDER, "pdf": "application/pdf"}.get(a.type, a.type)
        q.append(f"mimeType = '{q_escape(t)}'")
    if parent:
        q.append(f"'{parent}' in parents")
    if not a.trashed:
        q.append("trashed = false")
    from googleapiclient.errors import HttpError
    res, errors = [], {}
    for acc in accs:
        try:
            for f in paged(acc, " and ".join(q), a.limit, order="modifiedTime desc"):
                res.append(short(f, acc))
        except HttpError as e:
            errors[acc] = f"HTTP {e.resp.status}"
        except Fail as e:
            errors[acc] = str(e)
    if len(errors) == len(accs):
        raise Fail(f"search failed for every selected account: {errors}")
    r = {"count": len(res), "files": res}
    if errors:
        r["errors"] = errors
    out(r)


def safe_name(name: str) -> str:
    n = re.sub(r'[/\\:<>"|?*\x00-\x1f]', "_", name).strip().rstrip(".")
    if not n or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", n.split(".", 1)[0], re.I):
        n = "_" + n
    return n


def download_name(m, fmt):
    name = safe_name(m["name"])
    ext = ("." + fmt if fmt else EXPORT[m["mimeType"]][1]) if m["mimeType"] in EXPORT else ""
    return name + ext if ext and not name.lower().endswith(ext) else name


def check_format(m, fmt):
    if not fmt:
        return
    if m["mimeType"] not in EXPORT:
        raise Fail("--format only applies to supported Google-native files; download this file as-is")
    ok = FORMATS_FOR.get(m["mimeType"], set())
    if fmt not in ok:
        raise Fail(f"--format {fmt} not supported for {m['mimeType']}; choose from {sorted(ok)}")


def _download(acc, m, dest: Path, fmt: str | None, root: Path | None = None) -> Path:
    """dest: directory (or explicit file path if it isn't an existing dir)."""
    from googleapiclient.http import MediaIoBaseDownload

    s = svc(acc).files()
    mt = m["mimeType"]
    if mt == FOLDER:
        raise Fail("use 'pull --recursive' for folders")
    if mt in EXPORT:
        mime = EXPORT_ALT[fmt] if fmt else EXPORT[mt][0]
        req = s.export_media(fileId=m["id"], mimeType=mime)
    elif mt.startswith("application/vnd.google-apps."):
        raise Fail(f"{mt} has no downloadable/exportable content")
    else:
        req = s.get_media(fileId=m["id"], supportsAllDrives=True)
    path = dest / download_name(m, fmt) if dest.is_dir() else dest
    root = (root or path.parent).resolve()
    if not path.parent.resolve().is_relative_to(root):
        raise Fail("refusing to write outside the download directory")
    if path.exists() or path.is_symlink():
        raise Fail("download destination already exists; choose a new path")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".gdrive-", suffix=".part", dir=path.parent)
    part = Path(name)
    try:
        with os.fdopen(fd, "wb") as fh:
            dl = MediaIoBaseDownload(fh, req, chunksize=10 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk()
        try:
            os.link(part, path)
        except FileExistsError:
            raise Fail("download destination already exists; choose a new path") from None
    finally:
        part.unlink(missing_ok=True)
    return path


def cmd_pull(a):
    acc, m = resolve(a.ref, a.account)
    if a.format and a.format not in EXPORT_ALT:
        raise Fail(f"unknown --format {a.format}; choose from {sorted(EXPORT_ALT)}")
    if m["mimeType"] == FOLDER:
        if not a.recursive:
            raise Fail("target is a folder; pass --recursive")
        dest = Path(a.out).expanduser() if a.out else Path.cwd()
        root = dest.resolve() / safe_name(m["name"])
        if root.exists() or root.is_symlink():
            raise Fail("recursive download directory already exists; choose a new location")
        root.mkdir(parents=True, mode=0o700)
        got, skipped = [], []

        def walk(fid, d: Path):
            seen = set()
            children = list_children(acc, fid, limit=10001)
            if len(children) > 10000:
                skipped.append({"id": fid, "reason": "folder listing capped at 10000 children"})
            for c in children[:10000]:
                mt = c["mimeType"]
                if mt != FOLDER and mt.startswith("application/vnd.google-apps.") and mt not in EXPORT:
                    skipped.append({"id": c["id"], "name": c["name"], "reason": mt})
                    continue
                fmt = a.format if a.format in FORMATS_FOR.get(mt, ()) else None
                name = download_name(c, fmt)
                base, ext = os.path.splitext(name)
                suffix = 1
                while name.casefold() in seen or (d / name).exists() or (d / name).is_symlink():
                    suffix += 1
                    name = f"{base} ({suffix}){ext}"
                seen.add(name.casefold())
                target = d / name
                try:
                    if mt == FOLDER:
                        target.mkdir(mode=0o700)
                        walk(c["id"], target)
                    else:
                        got.append({"id": c["id"], "path": str(_download(acc, c, target, fmt, root))})
                except Exception as e:
                    skipped.append({"id": c["id"], "name": c["name"], "reason": type(e).__name__})
        walk(m["id"], root)
        out({"account": acc, "folder": str(root), "files": got, "skipped": skipped})
        return
    check_format(m, a.format)
    if a.out:
        dest = Path(a.out).expanduser()
        if a.out.endswith(("/", os.sep)):
            dest.mkdir(parents=True, exist_ok=True)
    else:
        dest = Path.cwd()
    p = _download(acc, m, dest, a.format).resolve()
    native = m["mimeType"] in EXPORT
    round_trip = not native or (IMPORT.get(p.suffix.lower()) == m["mimeType"]
                                and p.suffix.lower() == EXPORT[m["mimeType"]][1]
                                and (not a.format or "." + a.format == p.suffix.lower()))
    r = {"account": acc, "id": m["id"], "name": m["name"], "mimeType": m["mimeType"], "native": native,
         "path": str(p), "modifiedTime": m.get("modifiedTime"), "webViewLink": m.get("webViewLink")}
    if round_trip and r["modifiedTime"]:
        r["push_args"] = ["-a", acc, "push", str(p), m["id"], "--expect-modified", r["modifiedTime"]]
    out(r)


@contextmanager
def _media(path: Path):
    from googleapiclient.http import MediaIoBaseUpload

    with path.open("rb") as stream:
        yield MediaIoBaseUpload(stream, mimetype=_upload_mime(path),
                                resumable=path.stat().st_size > 5 * 1024 * 1024)


def _upload_mime(path: Path) -> str:
    return OFFICE_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] \
        or "application/octet-stream"


def cmd_upload(a):
    path = Path(a.path).expanduser()
    if not path.is_file():
        raise Fail(f"not a file: {path}")
    if a.parent:
        acc, pm = resolve(a.parent, default_account(a.account))
        if pm["mimeType"] != FOLDER:
            raise Fail("--parent must be a folder")
        parent = pm["id"]
    else:
        acc, parent = default_account(a.account), "root"
    body = {"name": a.name or (path.stem if a.convert else path.name), "parents": [parent]}
    if a.convert:
        tgt = IMPORT.get(path.suffix.lower())
        if not tgt:
            raise Fail(f"no Google-native conversion for {path.suffix}")
        body["mimeType"] = tgt
    if a.replace:
        want = body.get("mimeType") or _upload_mime(path)
        q = f"name = '{q_escape(body['name'])}' and mimeType = '{want}'"
        existing = list_children(acc, parent, q, limit=5)
        if len(existing) > 1:
            raise Fail(f"--replace is ambiguous, {len(existing)} files match: "
                       f"{[short(e) for e in existing]}. Use 'push <path> <url>' on the right one.")
        if existing:
            with _media(path) as media:
                f = svc(acc).files().update(fileId=existing[0]["id"], media_body=media,
                                            fields=FIELDS, supportsAllDrives=True).execute()
            out({"action": "replaced", **short(f, acc)})
            return
    with _media(path) as media:
        f = svc(acc).files().create(body=body, media_body=media, fields=FIELDS,
                                    supportsAllDrives=True).execute()
    out({"action": "created", **short(f, acc)})


def cmd_push(a):
    """Replace content of an existing Drive file (keeps id, URL, sharing, history)."""
    path = Path(a.path).expanduser()
    if not path.is_file():
        raise Fail(f"not a file: {path}")
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    if m["mimeType"] in (FOLDER, SHORTCUT):
        raise Fail("push requires a file ID, not a folder or shortcut; use the target ID returned by pull")
    suf = path.suffix.lower()
    if m["mimeType"] in EXPORT:
        exp_ext = EXPORT[m["mimeType"]][1]
        if suf != exp_ext:
            if IMPORT.get(suf) != m["mimeType"]:
                raise Fail(f"target is a {m['mimeType']}; upload a {exp_ext} (got {suf})")
            if not a.lossy:
                raise Fail(f"pushing {suf} onto a {m['mimeType']} replaces ALL content with that file "
                           f"(e.g. csv = single sheet, md/txt = no formatting). Pass --lossy if intended.")
    else:
        cur = Path(m["name"]).suffix.lower()
        if cur and suf != cur and not a.lossy:
            raise Fail(f"target is '{m['name']}' but local file is {suf}; pass --lossy to force")
    if a.expect_modified and m.get("modifiedTime") != a.expect_modified:
        raise Fail(f"file changed on Drive since pull (now {m.get('modifiedTime')}, "
                   f"expected {a.expect_modified}). Re-pull and re-apply edits, or drop --expect-modified "
                   f"to overwrite.")
    body = {"name": a.name} if a.name else {}
    with _media(path) as media:
        f = svc(acc).files().update(fileId=m["id"], body=body, media_body=media, fields=FIELDS,
                                    supportsAllDrives=True).execute()
    out({"action": "updated", "native": m["mimeType"] in EXPORT, **short(f, acc)})


def cmd_mkdir(a):
    if a.parent:
        acc, pm = resolve(a.parent, default_account(a.account))
        if pm["mimeType"] != FOLDER:
            raise Fail("--parent must be a folder")
        parent = pm["id"]
    else:
        acc, parent = default_account(a.account), "root"
    if a.exist_ok:
        ex = list_children(acc, parent, f"name = '{q_escape(a.name)}' and mimeType = '{FOLDER}'", 1)
        if ex:
            out({"action": "exists", **short(ex[0], acc)})
            return
    f = svc(acc).files().create(body={"name": a.name, "mimeType": FOLDER, "parents": [parent]},
                                fields=FIELDS, supportsAllDrives=True).execute()
    out({"action": "created", **short(f, acc)})


def cmd_cp(a):
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    if m["mimeType"] == FOLDER:
        raise Fail("Drive API cannot copy folders directly; pull --recursive then upload, or copy files individually")
    body = {"name": a.name or f"Copy of {m['name']}"}
    if a.parent:
        _, pm = resolve(a.parent, acc)
        if pm["mimeType"] != FOLDER:
            raise Fail("--parent must be a folder")
        body["parents"] = [pm["id"]]
    f = svc(acc).files().copy(fileId=m["id"], body=body, fields=FIELDS, supportsAllDrives=True).execute()
    out({"action": "copied", "from": m["id"], **short(f, acc)})


def cmd_mv(a):
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    _, pm = resolve(a.parent, acc)
    if pm["mimeType"] != FOLDER:
        raise Fail("destination must be a folder")
    f = svc(acc).files().update(fileId=m["id"], addParents=pm["id"],
                                removeParents=",".join(m.get("parents", [])), fields=FIELDS,
                                supportsAllDrives=True).execute()
    out({"action": "moved", **short(f, acc)})


def cmd_rename(a):
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    f = svc(acc).files().update(fileId=m["id"], body={"name": a.name}, fields=FIELDS,
                                supportsAllDrives=True).execute()
    out({"action": "renamed", "old": m["name"], **short(f, acc)})


def cmd_rm(a):
    if a.permanent and not a.yes:
        raise Fail("permanent delete requires --yes (confirm with the user first)")
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    if parse_id(a.ref) == "root" or not m.get("parents"):
        raise Fail("refusing to remove a Drive root or a file with no visible parent")
    s = svc(acc).files()
    if a.permanent:
        s.delete(fileId=m["id"], supportsAllDrives=True).execute()
        out({"action": "deleted_permanently", **short(m, acc)})
    else:
        f = s.update(fileId=m["id"], body={"trashed": True}, fields=FIELDS, supportsAllDrives=True).execute()
        out({"action": "trashed", **short(f, acc)})


def cmd_restore(a):
    acc, m = resolve(a.ref, default_account(a.account), follow=False)
    f = svc(acc).files().update(fileId=m["id"], body={"trashed": False}, fields=FIELDS,
                                supportsAllDrives=True).execute()
    out({"action": "restored", **short(f, acc)})


def cmd_share(a):
    if a.anyone and (not a.yes or a.role == "organizer"):
        raise Fail("public sharing requires --anyone --yes and a non-organizer role")
    if a.notify and not a.email:
        raise Fail("--notify requires --email")
    account = a.account if a.list else default_account(a.account)
    acc, m = resolve(a.ref, account, follow=False)
    s = svc(acc).permissions()
    if a.list:
        permissions, token = [], None
        while True:
            r = s.list(fileId=m["id"], fields="nextPageToken,permissions(id,type,role,emailAddress,domain)",
                       pageSize=100, pageToken=token, supportsAllDrives=True).execute()
            permissions += r.get("permissions", [])
            token = r.get("nextPageToken")
            if not token:
                break
        out({"account": acc, "id": m["id"], "permissions": permissions})
        return
    if a.email:
        body = {"type": "user", "role": a.role, "emailAddress": a.email}
    elif a.domain:
        body = {"type": "domain", "role": a.role, "domain": a.domain, "allowFileDiscovery": False}
    elif a.anyone:
        body = {"type": "anyone", "role": a.role, "allowFileDiscovery": False}
    else:
        raise Fail("pass --email, --domain, --anyone or --list")
    notify = {"sendNotificationEmail": a.notify} if a.email else {}
    p = s.create(fileId=m["id"], body=body, supportsAllDrives=True,
                 fields="id,type,role,emailAddress,domain", **notify).execute()
    out({"action": "shared", "id": m["id"], "permission": p, "webViewLink": m.get("webViewLink")})


def cmd_transfer(a):
    """Copy a file from one account to another (download from src, upload to dst)."""
    src_acc, m = resolve(a.ref, default_account(a.account))
    dst_acc = a.to_account
    if dst_acc not in accounts():
        raise Fail(f"unknown destination account '{dst_acc}'")
    if m["mimeType"] == FOLDER:
        raise Fail("transfer only copies individual files")
    parent = "root"
    if a.parent:
        _, pm = resolve(a.parent, dst_acc)
        if pm["mimeType"] != FOLDER:
            raise Fail("--parent must be a folder in the destination account")
        parent = pm["id"]
    with tempfile.TemporaryDirectory() as td:
        p = _download(src_acc, m, Path(td), None)
        body = {"name": a.name or m["name"], "parents": [parent]}
        if m["mimeType"] in ("application/vnd.google-apps.document", "application/vnd.google-apps.spreadsheet",
                             "application/vnd.google-apps.presentation"):
            body["mimeType"] = m["mimeType"]  # re-convert to native on the other side
        with _media(p) as media:
            f = svc(dst_acc).files().create(body=body, media_body=media, fields=FIELDS,
                                            supportsAllDrives=True).execute()
    out({"action": "transferred", "from": {"account": src_acc, "id": m["id"]}, **short(f, dst_acc)})


# ---------------------------------------------------------------- cli
def main():
    ap = argparse.ArgumentParser(prog="gdrive.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-a", "--account", default="auto",
                    help="account alias, or 'auto' (default: try default account, then the others)")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        p = sp.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        p.add_argument("-a", "--account", default=argparse.SUPPRESS, help="account alias or 'auto'")
        return p

    p = add("auth", cmd_auth, "authorize an account alias via browser OAuth")
    p.add_argument("alias", type=alias_arg)
    p.add_argument("--email", help="login hint and expected primary account address")
    p.add_argument("--no-browser", action="store_true", help="print URL instead of opening a browser")
    p = add("accounts", cmd_accounts, "list authorized accounts")
    p.add_argument("--set-default", type=alias_arg)
    p.add_argument("--show-emails", action="store_true", help="include local account email addresses")
    p = add("logout", cmd_logout, "remove an account token")
    p.add_argument("alias", type=alias_arg)

    p = add("info", cmd_info, "metadata for a URL/id")
    p.add_argument("ref")
    p = add("ls", cmd_ls, "list a folder (default: My Drive root)")
    p.add_argument("ref", nargs="?")
    p.add_argument("--limit", type=int, default=200)
    p = add("search", cmd_search, "search by name (all accounts unless -a)")
    p.add_argument("query")
    p.add_argument("--fulltext", action="store_true", help="also match file contents")
    p.add_argument("--raw", action="store_true", help="query is a raw Drive 'q' expression")
    p.add_argument("--type", help="doc|sheet|slides|folder|pdf|<mimeType>")
    p.add_argument("--parent")
    p.add_argument("--trashed", action="store_true")
    p.add_argument("--limit", type=int, default=50)

    p = add("pull", cmd_pull, "download (Google files exported to docx/xlsx/pptx)")
    p.add_argument("ref")
    p.add_argument("-o", "--out", help="dir or file path (default: cwd)")
    p.add_argument("--format", help="export format for Google files: pdf|txt|csv|md|html|zip|docx|xlsx|pptx|odt")
    p.add_argument("-r", "--recursive", action="store_true")
    p = add("push", cmd_push, "replace content of an existing file in place (keeps URL)")
    p.add_argument("path")
    p.add_argument("ref")
    p.add_argument("--name", help="also rename")
    p.add_argument("--expect-modified", help="fail if Drive modifiedTime differs (from pull output)")
    p.add_argument("--lossy", action="store_true",
                   help="allow pushing a non-matching format (csv/md/txt onto native, or other ext)")
    p = add("upload", cmd_upload, "upload a new file")
    p.add_argument("path")
    p.add_argument("--parent", help="folder URL/id (default: My Drive root)")
    p.add_argument("--name")
    p.add_argument("--convert", action="store_true", help="convert office file to Google Docs/Sheets/Slides")
    p.add_argument("--replace", action="store_true", help="overwrite same-named file in parent if present")

    p = add("mkdir", cmd_mkdir, "create a folder")
    p.add_argument("name")
    p.add_argument("--parent")
    p.add_argument("-p", "--exist-ok", action="store_true")
    p = add("cp", cmd_cp, "copy a file (same account)")
    p.add_argument("ref")
    p.add_argument("--parent")
    p.add_argument("--name")
    p = add("mv", cmd_mv, "move to a folder")
    p.add_argument("ref")
    p.add_argument("parent")
    p = add("rename", cmd_rename, "rename")
    p.add_argument("ref")
    p.add_argument("name")
    p = add("rm", cmd_rm, "move to trash (or --permanent --yes)")
    p.add_argument("ref")
    p.add_argument("--permanent", action="store_true")
    p.add_argument("--yes", action="store_true")
    p = add("restore", cmd_restore, "restore from trash")
    p.add_argument("ref")
    p = add("share", cmd_share, "share or list permissions")
    p.add_argument("ref")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--email")
    mode.add_argument("--domain")
    mode.add_argument("--anyone", action="store_true")
    mode.add_argument("--list", action="store_true")
    p.add_argument("--role", default="reader", choices=["reader", "commenter", "writer", "organizer"])
    p.add_argument("--notify", action="store_true")
    p.add_argument("--yes", action="store_true", help="confirm anyone-with-the-link sharing")
    p = add("transfer", cmd_transfer, "copy a file from one account to another")
    p.add_argument("ref")
    p.add_argument("to_account", type=alias_arg)
    p.add_argument("--parent", help="destination folder id/URL in the target account")
    p.add_argument("--name")

    a = ap.parse_args()
    try:
        a.fn(a)
    except Fail as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
    except Exception as e:  # HttpError etc.
        from googleapiclient.errors import HttpError
        message = f"Drive request failed (HTTP {e.resp.status})" if isinstance(e, HttpError) else (
            f"{type(e).__name__}: operation failed; check local inputs, permissions, and connectivity"
        )
        print(json.dumps({"error": message}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
