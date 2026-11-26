# CRM backend

Use Python 3.13, PostgreSQL 17 and the dependencies in `requirements.txt`.
Copy `.env.example` to `.env` and set database credentials, two independent JWT secrets, the app environment and the API URL. Set `API_BASE_URL` to the backend origin as reachable by the AI tools. Production requires HTTPS.

From the backend directory, `docker compose --profile app up --build -d` starts PostgreSQL, runs Alembic migrations and starts the API. The host database port is bound to localhost. Supply `CRM_CONTAINER_DATABASE_URL` with an encoded password if the database credentials contain URL delimiters. Run `docker compose exec api python -m app.scripts.create_admin` with the bootstrap credentials configured to create the first admin. Production registration defaults to closed. Use `/ready` to verify the migration revision and read the connected PostgreSQL name from `database_name`. Route `/ready` to internal health probes in production. Use `/health` for liveness.

The migration to `c9a61f4c0712` ends existing sessions once. Schedule the change, back up the database and stop old API workers before upgrading. Check for email collisions with `SELECT lower(email), count(*) FROM users GROUP BY lower(email) HAVING count(*) > 1`. Resolve account ownership before applying the unique index. Account history is never merged automatically.

Supply a stable `Idempotency-Key` header when retrying a chat turn that logs an interaction, or schedules a follow-up, or when directly creating either resource. Use one key per intended creation. A different payload with an existing key returns 409. The interaction edit tool uses PATCH with the last observed update timestamp. Chat clients can pass a UUID in `conversation_id` to resume their own conversation.

The audit feed is available to admins only at `GET /api/v1/audit`. Use the last event ID as the next page's `before` parameter. A representative can read interactions they authored after their HCP is reassigned. The current assignee controls HCP access. New audit events include the actor, source and field changes. Notes show a change marker. Earlier events retain their original detail.

For recovery email and follow-up reminders, configure authenticated SMTP over TLS and the HTTPS frontend reset URL. The reset page receives its token in the URL fragment and submits it to `POST /api/v1/auth/reset-password`. Password reset requests enter a PostgreSQL queue. Start the mail worker with both Compose profiles enabled (`--profile app --profile mail`). Email delivery is at least once; a worker interruption after SMTP accepts mail can cause a duplicate reminder.

Upload WAV or Ogg recordings of up to 5 MiB with `PUT /api/v1/interactions/{id}/audio` as multipart field `file`. The API limits the full request body to 6 MiB, including multipart overhead. PostgreSQL stores the recording. An explicit `POST /api/v1/interactions/{id}/transcription` sends it to Groq. Configure `GROQ_API_KEY` for transcription and chat.

To generate meeting summaries automatically, enable the app and summaries Compose profiles and configure Groq. New or edited meetings with notes are queued. The worker sends the subject and notes to Groq. Authorized interaction responses include `meeting_summary` after processing. Enabling the worker processes queued meetings.

Run `python -m pytest` for unit tests. With Docker and PowerShell 7 available, run `pwsh -File tests/verify_postgres.ps1` in a configured backend environment to additionally verify migration, PostgreSQL concurrency, API behavior and backup/restore using disposable databases.
