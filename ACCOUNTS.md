# Accounts and operations

These steps describe local development. For a private team, use the [HTTPS production profile](PRODUCTION.md) with offline account creation and PDK management. Open [Studio](http://127.0.0.1:3000), choose **Create account**, and enter a username and password. Usernames are case-insensitive, start with a letter or digit, and accept 3–32 ASCII letters, digits, hyphens and underscores. Passwords must contain 12–256 characters. The first account has the same privileges as every other member.

An empty account opens with a saved Counter project. It uses one project slot. Choose the username in the toolbar to inspect resource usage, delete a finished run or the current project, or sign out. Deletion is permanent. Deleting the last project opens another starter project. A running job and its input layout cannot be deleted. Removing a referenced layout later prevents retries of dependent gate tests.

## Existing installations

Older stores have no ownership records. Registration cannot claim those designs. **Stop the API and back up the entire store before migration**, including the hidden `.studio` directory after upgrading. Use the same `STORE` environment variable for the API and all management commands. The default is the repository's `projects/` directory.

1. Create the intended owner in the UI, then stop the API. Alternatively run `.venv/bin/python accounts.py create alice` with the API stopped. The command prompts for a password.
2. List the unassigned projects with `find "${STORE:-projects}" -mindepth 2 -maxdepth 2 -name project.json`. Check the name and contents locally to confirm the owner.
3. Run `.venv/bin/python accounts.py adopt alice PROJECT_ID`, replacing `PROJECT_ID` with one 32-character directory name. Repeat for each verified assignment. This moves the original project and all its runs. An already assigned project cannot be claimed again.
4. Restart the API and sign in as that owner. Imported data counts toward usage. If it exceeds a limit, free space or raise the limit before adding data.

For a closed installation, set `STUDIO_SIGNUP=0` on the API and create accounts with the offline command. Only an operator with access to the store can promote a member with `.venv/bin/python accounts.py admin alice`. Promotion revokes that user's sessions. Administrators can install, enable and disable shared PDKs. They have no API access to other users' projects. Members can validate kits.

## Limits

Set positive integers in the environment of the API process and restart it to apply changes.

| Variable | Default | Scope |
| --- | ---: | --- |
| `STUDIO_MAX_USERS` | 32 | Accounts in the store |
| `STUDIO_MAX_PROJECTS` | 25 | Projects per user |
| `STUDIO_MAX_STORAGE_MB` | 1024 | MiB per user for projects and saved runs |
| `STUDIO_MAX_JOBS` | 2 | Running plus queued jobs per user, capped at 4 |
| `STUDIO_JOBS_PER_HOUR` | 60 | Accepted submissions per user over the last hour |

Two workers share a queue with four total slots including running jobs. Only one job per user runs at a time. A second user can use the other worker even when the first user has work queued. Each accepted submission, including a retry, counts against the rolling hourly limit. Deleting results and restarting the server do not reset that count.

Pending runs count the saved inputs plus 16 KiB reserved for status and logs. Before publishing a result the server checks its actual size. If the output would exceed the quota it discards the output, keeps a small failure log and allows a retry. Leave additional disk space for the database, temporary worker files, the operating system and shared kits. The quotas measure retained file bytes and job counts. Production also caps CPU, memory and tasks across each worker process tree. Budget temporary storage separately.

## Restart and recovery

Use **one API process per store** on a local Linux filesystem. An exclusive store lock prevents competing workers and offline maintenance during service. Stop it gracefully when possible. The server waits for executing jobs and leaves pending jobs on disk. On startup it reloads queued work in submission order. If a previous process died during a job, it attempts to stop matching Docker containers and marks that run **Interrupted**. Refresh the browser and reopen the project to reconnect to run history.

Choose **Retry** on an interrupted or failed run to submit its saved input snapshot as a new job. Current edits are preserved. The installed tools, PDKs and any referenced physical layout must still be available. An interrupted job starts over from its inputs.

## Session and API boundaries

Studio uses Argon2id password hashes, random session cookies and a SQLite registry with hashed session identifiers. Sessions expire after 12 hours, with up to eight per account. Sign out before handing over a shared browser. Use separate browser profiles for simultaneous accounts. Failed sign-in and registration attempts are throttled over five minutes per username and across the service.

Development requests must satisfy the loopback Host and Origin policy. Production clients must use the configured HTTPS origin and provide its Origin header on every mutation. Use JSON for `POST /api/auth/register` or `POST /api/auth/login` with `username` and `password`. Retain the HttpOnly, SameSite Strict cookie and send the returned `csrf` value as `X-Studio-CSRF` on authenticated mutations, including `POST /api/auth/logout`. A signed-in client can get the token from `GET /api/auth/session`, usage from `GET /api/account/quota` and the API schema from `GET /api/openapi.json`. The API accepts up to 4 KiB for authentication bodies and 2 MiB for other JSON submissions. Project validation also limits HDL size.

Keep development services on loopback. Any local process with access to the store, Docker daemon or service user's files is privileged. Use a private store outside public directories and system tool paths. Treat backups as sensitive. The development server uses plain HTTP and experimental HDL isolation. Do not expose the service to the internet or run untrusted designs.
