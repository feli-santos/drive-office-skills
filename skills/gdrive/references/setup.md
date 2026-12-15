# Connect a Google account

The bundle ships **no** Google Cloud project, OAuth client or Drive accounts. The user does this once for each environment that needs Drive access. Local document skills work without Google credentials.

1. In a [Google Cloud project](https://console.cloud.google.com/), enable the [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com). For managed accounts, use the organization-approved project/client and follow its policies.
2. In [Google Auth Platform](https://console.cloud.google.com/auth/overview), configure branding and audience. For an external app in Testing, explicitly add the Google accounts that may sign in. Create a **Desktop app** OAuth client under **Clients** and download its JSON. This bundle uses Drive REST, not Google Workspace MCP.
3. Move that JSON to `~/.config/pi-gdrive/client_secret.json` outside any repository. Set the directory to mode `0700` and JSON to `0600` on POSIX (on Windows restrict access to your user). The CLI also accepts `GDRIVE_HOME` and a per-account client named `client_secret.<alias>.json`. Never upload these files or the `tokens/` directory.
4. On the computer where the agent runs, use the path of the installed script:

   ```sh
   uv run --script /path/to/gdrive/scripts/gdrive.py auth personal
   uv run --script /path/to/gdrive/scripts/gdrive.py auth team
   uv run --script /path/to/gdrive/scripts/gdrive.py accounts --set-default personal
   uv run --script /path/to/gdrive/scripts/gdrive.py -a personal ls --limit 1
   ```

   Choose the intended Google account in the browser. Optional `--email` adds a Google login hint and checks the returned account address. It expects the primary address, not an email alias. Reauthorization must match the account first saved under the alias; use a new alias for a different account. A headless environment needs a way for the user's browser to reach the CLI's loopback listener; don't expose it to the public internet. `logout <alias>` removes local credentials, not Google's grant. Revoke that in Google Account settings if needed.

The app requests the full [Drive OAuth scope](https://developers.google.com/workspace/drive/api/guides/api-specific-auth), which is restricted and enables the CLI to manage existing files the account can access. External Testing grants for this scope normally expire after seven days; reauthorize or consult [Google's verification requirements](https://support.google.com/cloud/answer/9110914) for a production deployment. An admin can block an OAuth app even when the account is a test user. Stop and request approval rather than bypassing it. If you distribute a shared OAuth **app** instead of this source, your organization is responsible for verification and policy compliance.
