"""Offline regression checks; no real credentials or Drive traffic."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock, patch
import importlib.util
import json
import tempfile


spec = importlib.util.spec_from_file_location(
    "gdrive", Path(__file__).resolve().parents[1] / "skills/gdrive/scripts/gdrive.py"
)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
FID = "syntheticFileID"
FOLDER_ID = "syntheticFolder"
DOC = "application/vnd.google-apps.document"
MODIFIED = "2026-01-01T00:00:00Z"


class DriveTests(TestCase):
    def test_file_links_views_and_lookalikes(self):
        for ref in (FID, f"https://docs.google.com/document/u/1/d/{FID}/edit",
                    f"https://drive.google.com/drive/u/1/folders/{FID}",
                    f"https://drive.usercontent.google.com/download?id={FID}"):
            self.assertEqual(g.parse_id(ref), FID)
        self.assertEqual(g.parse_id("https://drive.google.com/drive/u/0/home"), "root")
        self.assertEqual(g.parse_view("https://drive.google.com/drive/u/2/starred"), "starred")
        for ref in (f"https://drive.google.com.example.com/file/d/{FID}",
                    f"https://example.com/?id={FID}", f"https://drive.google.com@host.net/d/{FID}",
                    f"https://docs.google.com/forms/d/e/{FID}/viewform"):
            with self.assertRaises(g.Fail):
                g.parse_id(ref)

    def test_home_url_uses_only_the_default_account(self):
        url = "https://drive.google.com/drive/u/4/home"
        with (patch.object(g, "default_account", return_value="team"),
              patch.object(g, "ordered_accounts") as ordered, patch.object(g, "svc") as service):
            service.return_value.files.return_value.get.return_value.execute.return_value = {"id": FOLDER_ID}
            self.assertEqual(g.resolve(url, "auto"), ("team", {"id": FOLDER_ID}))
            service.assert_called_once_with("team")
            ordered.assert_not_called()

    def test_search_home_does_not_include_other_accounts(self):
        args = SimpleNamespace(parent="https://drive.google.com/drive/u/4/home", account="auto", raw=False,
                               query="plan", fulltext=False, type=None, trashed=False, limit=10)
        with (patch.object(g, "default_account", return_value="team"),
              patch.object(g, "accounts", return_value=["team", "personal"]),
              patch.object(g, "paged", return_value=[]) as paged, redirect_stdout(StringIO())):
            g.cmd_search(args)
        paged.assert_called_once_with("team", "(name contains 'plan') and 'root' in parents and trashed = false",
                                      10, order="modifiedTime desc")

    def test_json_output_survives_legacy_pipe_encoding(self):
        with TextIOWrapper(BytesIO(), encoding="cp1252") as legacy:
            with redirect_stdout(legacy):
                g.out({"name": "資料"})
            legacy.flush()
            self.assertEqual(json.loads(legacy.buffer.getvalue()), {"name": "資料"})

    def test_missing_default_does_not_redirect_a_write(self):
        args = SimpleNamespace(parent=None, account="auto", exist_ok=False, name="Plan")
        with (patch.object(g, "accounts", return_value=["personal"]),
              patch.object(g, "load_config", return_value={"default": "team"}),
              patch.object(g, "svc") as service):
            with self.assertRaisesRegex(g.Fail, "no usable default"):
                g.cmd_mkdir(args)
            service.assert_not_called()
            self.assertEqual(g.default_account("personal"), "personal")

    def test_logout_leaves_default_unset(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            tokens = home / "tokens"
            tokens.mkdir()
            for name in ("team", "personal"):
                (tokens / f"{name}.json").touch()
            cfg = home / "config.json"
            cfg.write_text(json.dumps({"default": "team"}))
            with (patch.object(g, "HOME", home), patch.object(g, "TOKENS", tokens),
                  patch.object(g, "CONFIG", cfg), redirect_stdout(StringIO())):
                g.cmd_logout(SimpleNamespace(alias="team"))
                self.assertIsNone(g.load_config()["default"])
                with self.assertRaisesRegex(g.Fail, "no usable default"):
                    g.default_account("auto")
                g.cmd_accounts(SimpleNamespace(set_default="personal", show_emails=False))
                self.assertEqual(g.default_account("auto"), "personal")

    def test_corrupt_token_does_not_block_other_accounts(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / "broken.json").write_text("corrupt synthetic token")
            service = MagicMock()
            service.files.return_value.get.return_value.execute.return_value = {"id": FID}

            def get_service(alias):
                if alias == "broken":
                    g.creds_for(alias)
                return service

            with (patch.object(g, "TOKENS", home),
                  patch.object(g, "ordered_accounts", return_value=["broken", "team"]),
                  patch.object(g, "svc", side_effect=get_service) as mocked):
                self.assertEqual(g.resolve(FID, "auto"), ("team", {"id": FID}))
                self.assertEqual([c.args[0] for c in mocked.call_args_list], ["broken", "team"])
                with self.assertRaisesRegex(g.Fail, "saved credentials.*unreadable"):
                    g.creds_for("broken")

    def test_valid_alias(self):
        self.assertTrue(g.valid_alias("team-2"))
        for value in ("auto", "../escape", "x/y", "x\\y", "", "name;other"):
            self.assertFalse(g.valid_alias(value))

    def test_oauth_mismatch_keeps_existing_grant(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            tokens = home / "tokens"
            tokens.mkdir()
            token = tokens / "team.json"
            token.write_text("synthetic sentinel")
            client = home / "client_secret.json"
            client.touch()
            cfg = home / "config.json"
            cfg.write_text(json.dumps({"emails": {"team": "expected@example.com"}}))
            args = SimpleNamespace(alias="team", email=None, no_browser=False)
            with (patch.object(g, "HOME", home), patch.object(g, "TOKENS", tokens),
                  patch.object(g, "CLIENT", client), patch.object(g, "CONFIG", cfg),
                  patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file"),
                  patch("googleapiclient.discovery.build") as build):
                build.return_value.about.return_value.get.return_value.execute.return_value = {
                    "user": {"emailAddress": "other@example.com"}
                }
                with self.assertRaisesRegex(g.Fail, "does not match"):
                    g.cmd_auth(args)
            self.assertEqual(token.read_text(), "synthetic sentinel")

    def test_oauth_reloads_bindings_written_during_consent(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            tokens = home / "tokens"
            client = home / "client_secret.json"
            client.touch()
            cfg = home / "config.json"
            args = SimpleNamespace(alias="team", email=None, no_browser=False)
            got = MagicMock()
            got.to_json.return_value = "synthetic team token"

            def sign_in(*_args, **_kwargs):
                # Simulate a separate auth completing while the browser is open.
                with g.account_lock():
                    g.save_config({"default": "personal", "emails": {"personal": "personal@example.com"}})
                    g.write_secret(tokens / "personal.json", "synthetic personal token")
                return got

            with (patch.object(g, "HOME", home), patch.object(g, "TOKENS", tokens),
                  patch.object(g, "CLIENT", client), patch.object(g, "CONFIG", cfg),
                  patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file") as flow,
                  patch("googleapiclient.discovery.build") as build, redirect_stdout(StringIO())):
                flow.return_value.run_local_server.side_effect = sign_in
                build.return_value.about.return_value.get.return_value.execute.return_value = {
                    "user": {"emailAddress": "team@example.com"}
                }
                g.cmd_auth(args)
                self.assertEqual(g.load_config(), {"default": "personal", "emails": {
                    "personal": "personal@example.com", "team": "team@example.com"
                }})
                self.assertEqual(g.accounts(), ["personal", "team"])

    def test_oauth_refuses_a_conflicting_binding_written_during_consent(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            tokens = home / "tokens"
            client = home / "client_secret.json"
            client.touch()
            cfg = home / "config.json"
            args = SimpleNamespace(alias="team", email=None, no_browser=False)

            def sign_in(*_args, **_kwargs):
                with g.account_lock():
                    g.save_config({"default": "team", "emails": {"team": "first@example.com"}})
                    g.write_secret(tokens / "team.json", "synthetic first token")
                return MagicMock()

            with (patch.object(g, "HOME", home), patch.object(g, "TOKENS", tokens),
                  patch.object(g, "CLIENT", client), patch.object(g, "CONFIG", cfg),
                  patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file") as flow,
                  patch("googleapiclient.discovery.build") as build):
                flow.return_value.run_local_server.side_effect = sign_in
                build.return_value.about.return_value.get.return_value.execute.return_value = {
                    "user": {"emailAddress": "second@example.com"}
                }
                with self.assertRaisesRegex(g.Fail, "does not match"):
                    g.cmd_auth(args)
                self.assertEqual((tokens / "team.json").read_text(), "synthetic first token")

    def test_pull_collision_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            existing = base / "Plan.docx"
            existing.write_bytes(b"original")
            item = {"id": FID, "name": "Plan", "mimeType": DOC}
            with patch.object(g, "svc"), self.assertRaisesRegex(g.Fail, "exists"):
                g._download("team", item, base, None)
            self.assertEqual(existing.read_bytes(), b"original")

    def test_edit_round_trip(self):
        def downloader(fileobj, *_args, **_kwargs):
            def next_chunk():
                fileobj.write(b"synthetic export")
                return None, True
            return SimpleNamespace(next_chunk=next_chunk)

        with tempfile.TemporaryDirectory() as td:
            item = {"id": FID, "name": "Plan", "mimeType": DOC, "modifiedTime": MODIFIED}
            with (patch.object(g, "svc") as svc, patch.object(g, "resolve", return_value=("team", item)),
                  patch.object(g, "default_account", return_value="team"),
                  patch("googleapiclient.http.MediaIoBaseDownload", side_effect=downloader)):
                capture = StringIO()
                with redirect_stdout(capture):
                    g.cmd_pull(SimpleNamespace(ref=FID, account="auto", format=None, recursive=False, out=td))
                payload = json.loads(capture.getvalue())
                path = Path(payload["path"])
                self.assertEqual(path.read_bytes(), b"synthetic export")
                self.assertEqual(payload["push_args"], ["-a", "team", "push", str(path), FID,
                                                         "--expect-modified", MODIFIED])
                path.write_bytes(b"edited synthetic export")
                args = SimpleNamespace(ref=FID, account="team", path=str(path), name=None, lossy=False,
                                       expect_modified="stale")
                files = svc.return_value.files.return_value
                with self.assertRaisesRegex(g.Fail, "changed on Drive"):
                    g.cmd_push(args)
                files.update.assert_not_called()
                args.expect_modified = MODIFIED
                files.update.return_value.execute.return_value = item
                with redirect_stdout(StringIO()):
                    g.cmd_push(args)
                kwargs = files.update.call_args.kwargs
                self.assertEqual(kwargs["fileId"], FID)
                self.assertTrue(kwargs["media_body"].stream().closed)
                path.unlink()

    def test_recursive_download_separates_names_that_sanitize_to_same_path(self):
        def downloader(fileobj, *_args, **_kw):
            def next_chunk():
                fileobj.write(b"synthetic export")
                return None, True
            return SimpleNamespace(next_chunk=next_chunk)

        folder = {"id": FOLDER_ID, "name": "Exports", "mimeType": g.FOLDER}
        children = [
            {"id": FID, "name": "Draft / Rev", "mimeType": DOC},
            {"id": "syntheticPeerID", "name": "draft _ rev.DOCX", "mimeType": "application/octet-stream"},
            {"id": "syntheticShortcut", "name": "Alias", "mimeType": g.SHORTCUT},
        ]
        with (tempfile.TemporaryDirectory() as td, patch.object(g, "svc"),
              patch.object(g, "resolve", return_value=("team", folder)),
              patch.object(g, "list_children", return_value=children),
              patch("googleapiclient.http.MediaIoBaseDownload", side_effect=downloader)):
            args = SimpleNamespace(ref=FOLDER_ID, account="auto", format=None, recursive=True, out=td)
            output = StringIO()
            with redirect_stdout(output):
                g.cmd_pull(args)
            result = json.loads(output.getvalue())
            names = [Path(item["path"]).name.casefold() for item in result["files"]]
            self.assertEqual(len(names), 2)
            self.assertEqual(len(set(names)), 2)
            self.assertEqual(result["skipped"][0]["id"], "syntheticShortcut")
            with self.assertRaisesRegex(g.Fail, "directory already exists"):
                g.cmd_pull(args)

    def test_shortcut_mutation_does_not_follow_target(self):
        resolve = MagicMock(return_value=("team", {"id": FID, "name": "Shortcut", "parents": [FOLDER_ID]}))
        args = SimpleNamespace(ref=FID, account="auto", permanent=False, yes=False)
        with (patch.object(g, "resolve", resolve), patch.object(g, "default_account", return_value="team"),
              patch.object(g, "svc"), redirect_stdout(StringIO())):
            g.cmd_rm(args)
        resolve.assert_called_once_with(FID, "team", follow=False)

    def test_public_sharing_does_not_enable_discovery_or_notifications(self):
        args = SimpleNamespace(ref=FID, account="auto", list=False, anyone=True, domain=None,
                               email=None, notify=False, yes=True, role="reader")
        item = {"id": FID, "name": "Plan"}
        with (patch.object(g, "resolve", return_value=("team", item)),
              patch.object(g, "default_account", return_value="team"), patch.object(g, "svc") as service,
              redirect_stdout(StringIO())):
            permissions = service.return_value.permissions.return_value
            permissions.create.return_value.execute.return_value = {"type": "anyone", "role": "reader"}
            g.cmd_share(args)
            kwargs = permissions.create.call_args.kwargs
            self.assertFalse(kwargs["body"]["allowFileDiscovery"])
            self.assertNotIn("sendNotificationEmail", kwargs)

    def test_block_irreversible_operations_without_confirmation(self):
        with patch.object(g, "resolve") as resolve:
            with self.assertRaisesRegex(g.Fail, "requires --yes"):
                g.cmd_rm(SimpleNamespace(permanent=True, yes=False))
            with self.assertRaisesRegex(g.Fail, "--anyone --yes"):
                g.cmd_share(SimpleNamespace(anyone=True, yes=False, role="reader"))
        resolve.assert_not_called()


if __name__ == "__main__":
    main()
