# CRM backend

## GPS visit check-in

Apply Alembic revision `bd8c219374ef` before starting the updated API, even with
GPS off. Deploy the updated frontend once. After that, restart the API with
the desired flags and reload the CRM. Signed-in clients fetch
`GET /api/v1/system/features` on startup.

| ENABLE_GPS_CHECKIN | GPS_CHECKIN_REQUIRED_FOR_VISIT | Visit policy |
| --- | --- | --- |
| false | either | Hide capture and ignore incoming GPS |
| true | false | Allow visits with or without a location |
| true | true | Require coordinates for new visits and conversions to Visit |

Use HTTPS or localhost. Capture is user-initiated. In voice entry, save the
review first and capture before approval. AI chat cannot capture a device
location. Use the interaction form when a visit requires GPS.
Turning capture off retains historical locations. Editing an older visit's
notes does not require a new capture. Changing a visit to another type clears
the location.

The audit flag `gps_verified` means both coordinates were supplied at creation.
Browser readings can be inaccurate or spoofed. There is no proximity check
against a clinic address. Opening the location link shares coordinates with
Google Maps. Interaction read permissions also apply to location fields.

## Setup

Use Python 3.13, PostgreSQL 17 and the dependencies in `requirements.txt`.
Copy `.env.example` to `.env` and set database credentials, two independent JWT secrets, the app environment and the API URL. Set `API_BASE_URL` to the backend origin as reachable by the AI tools. Production requires HTTPS.

From the backend directory, `docker compose --profile app up --build -d` starts PostgreSQL, runs Alembic migrations and starts the API. The host database port is bound to localhost. Supply `CRM_CONTAINER_DATABASE_URL` with an encoded password if the database credentials contain URL delimiters. Run `docker compose exec api python -m app.scripts.create_admin` with the bootstrap credentials configured to create the first admin. Production registration defaults to closed. Use `/ready` to verify the migration revision and read the connected PostgreSQL name from `database_name`. Route `/ready` to internal health probes in production. Use `/health` for liveness.

For existing installations, set `INITIAL_ADMIN_EMAIL` to the original active
administrator before applying migration `2cb62f91a7d4`. The migration protects
that specific account and rejects changes to its role, active status and
deletion. The bootstrap script marks the initial administrator on new databases.
Normal administrators can delete active or inactive accounts after confirmation,
provided those accounts have no linked CRM records.

The migration to `c9a61f4c0712` ends existing sessions once. Schedule the change, back up the database and stop old API workers before upgrading. Check for email collisions with `SELECT lower(email), count(*) FROM users GROUP BY lower(email) HAVING count(*) > 1`. Resolve account ownership before applying the unique index. Account history is never merged automatically.

Supply a stable `Idempotency-Key` header when retrying a chat turn that logs an interaction, or schedules a follow-up, or when directly creating either resource. Use one key per intended creation. A different payload with an existing key returns 409. The interaction edit tool uses PATCH with the last observed update timestamp. Chat clients can pass a UUID in `conversation_id` to resume their own conversation.

The audit feed is available to admins only at `GET /api/v1/audit`. Use the last event ID as the next page's `before` parameter. A representative can read interactions they authored after their HCP is reassigned. The current assignee controls HCP access. New audit events include the actor, source and field changes. Notes show a change marker. Earlier events retain their original detail.

Recovery emails and follow-up reminders use the Brevo HTTPS API. Set `BREVO_API_KEY`, `MAIL_FROM` (a verified Brevo sender), and `PASSWORD_RESET_URL` (the public HTTPS frontend reset URL) on the API service and mail worker. Keep the key in backend secrets. The reset page receives the token in the URL fragment and submits it to `POST /api/v1/auth/reset-password`.

Password reset requests enter a PostgreSQL queue. With Brevo configured, the API starts a mail worker by default and polls the queue every 15 seconds when idle. This worker only runs while the API process is up. For a dedicated, always-on worker, set `MAIL_WORKER_IN_API=false` on the API service and run `python -m app.workers.tasks` against the same PostgreSQL database. With Compose, set that flag and enable both profiles (`--profile app --profile mail`). Keep the same JWT signing secret across API and workers. Stop old workers before applying migration 86b409ae5c37. Temporary failures retry after 1, 2, 4 and 8 minutes, subject to expiry. A retry reuses the original link. If the worker stops after Brevo accepts a message, retrying can send a duplicate.

Set a random backend-only BREVO_WEBHOOK_SECRET and configure a Brevo transactional webhook to POST individual events to https://YOUR-API/api/v1/mail/brevo with Authorization header Bearer <secret>. Subscribe to delivered, hard bounce, soft bounce, invalid, blocked and deferred. Check mail_delivery for provider receipts and outcomes. Monitor GET /health/mail for HTTP 503 (heartbeat older than two minutes, overdue work or terminal failures within the past hour). Configure your uptime monitor to alert on failures. Inspect reset_mail_jobs.failed_at and followups.reminder_failed_at before retrying. A fresh recovery request or rescheduling a reminder clears its failure state.

## Voice-to-CRM workflow

Set `GROQ_API_KEY` and `GROQ_MODEL` on the backend. Voice transcription uses the existing `whisper-large-v3` integration. The review extraction uses the configured chat model. `GROQ_TIMEOUT_SECONDS` and `GROQ_MAX_RETRIES` use the same defaults as chat. A processing request has an overall 95-second deadline and can be attempted up to three times with the same audio. In production it is limited to six requests per minute per authenticated operator.

From `backend`, run `python -m alembic upgrade head` against the configured PostgreSQL and start the API with `python -m uvicorn app.main:app --reload` for local development. For the container-based local stack, use the Compose app profile described above. From `frontend`, run `npm ci` and `npm run dev`. The dev proxy sends `/api/v1/` to port 8000. Production must route that prefix to the API and serve the UI over HTTPS for microphone access.

Open **Interactions → New interaction**, select an HCP and confirm the consent attestation before recording or uploading. For an existing record use **Interactions → Voice log**. Upload PCM WAV or single-stream Ogg Opus/Vorbis files up to 5 MiB and 150 seconds. Review transcript evidence, confirm the meeting date and time, select changed fields and decide which follow-ups to create or update. New follow-ups need a confirmed assignee and due date. Select **Save review**, then **Approve and apply**. Exact matches against active, accessible follow-ups are blocked during approval. Possible matches are shown for review.

The following routes use the base path `/api/v1/interactions/voice-drafts` and an authenticated account.

| Method and suffix | Purpose |
| --- | --- |
| `POST` base path | Record consent and open a draft. Provide `hcp_id`, optional `interaction_id`, unique UUID `request_id` and `consent_confirmed: true`. Retry with the same UUID. |
| `GET` base path with `?hcp_id=…` | List up to 20 draft receipts. Pass `interaction_id` for existing-record drafts and the final ID as `before` to page backward. |
| `POST /{id}/process` | Upload one multipart field named `file` and process it. If a request is interrupted, check the draft before retrying the same file. An unfinished lease can be retried after two minutes. |
| `GET /{id}` | Read the current status, private transcript, evidence, baseline and saved review. |
| `PATCH /{id}` | Save a review with `revision`, selected `interaction` fields and selected `followups`. |
| `POST /{id}/approve` | Apply the saved review for the supplied `revision` in one transaction. Repeating the approved revision returns the same receipt. |
| `POST /{id}/reject` | Reject and clear draft contents. |
| `DELETE /{id}/consent` | Withdraw consent. The recording owner or an administrator can use this route. |

Use the voice draft routes above for recording and transcription. The legacy audio table is retained for historical recordings. The new workflow consumes the uploaded bytes for processing and does not retain an audio archive. Unapproved transcripts and review data expire after 24 hours, with expired contents purged by the API's retention task. Approval, rejection and withdrawal clear private draft contents immediately. Approved CRM fields and non-content audit metadata follow the regular CRM retention policy. Withdrawal blocks further processing and approval but cannot recall data already sent to Groq or automatically undo previously approved CRM changes. PostgreSQL backups and [Groq Data Controls](https://console.groq.com/docs/your-data) have separate retention settings. Production operators should verify both before accepting real HCP audio.

Migration `f8613eab740a` enables row-level security on `voice_drafts` without public policies. The FastAPI database connection requires a trusted role with the required table access. With Supabase, keep database credentials server-side and do not add an anonymous or browser policy for voice drafts.

To generate meeting summaries automatically for the manual workflow, enable the app and summaries Compose profiles and configure Groq. Ordinary meeting edits and creates with notes are queued. The worker sends the subject and notes to Groq. The voice approval transaction preserves the reviewed `meeting_summary` and bypasses the summary queue.

Run `python -m pytest` for unit tests. With Docker and PowerShell 7 available, run `pwsh -File tests/verify_postgres.ps1` in a configured backend environment to additionally verify migration, PostgreSQL concurrency, API behavior and backup/restore using disposable databases.


[![Architecture diagram of krishnarastogi2007/ai-first-crm](https://gitdiagram.com/krishnarastogi2007/ai-first-crm/diagram.png)](https://gitdiagram.com/krishnarastogi2007/ai-first-crm?utm_source=readme&utm_medium=picture)

## HCP phone numbers and WhatsApp access

Set `HCP_DEFAULT_COUNTRY_CODE` for local HCP numbers in each deployment. The
default is `+91`. Store international numbers with their full country code.
Admins and sales managers can start chats with any HCP. Field representatives
can start chats with their assigned HCPs. Admins manage WhatsApp templates.

## WhatsApp AI drafts for a client deployment

Set a server-side `GROQ_API_KEY` and `GROQ_MODEL` for the client environment. Apply
`python -m alembic upgrade head` before setting `WHATSAPP_AI_ENABLED=true`. Route
`/api/v2/whatsapp` to the API. Set `WHATSAPP_AI_MODEL` and `WHATSAPP_AI_LANGUAGE`
if the client needs a different model or draft-body language. The template flow
is available with AI drafting disabled.

The endpoint sends fixed follow-up topic labels and currently approved product
names from the latest accessible interaction to Groq, plus the selected brochure
product if present. The backend derives topics locally from the summary, notes
and outcomes. An HCP without accessible interaction history can receive a general
introduction draft. Raw text, transcripts, recipient and
sender contact information are excluded from the draft request. For unrecognized
topics, a general follow-up is generated. Keep personal or confidential data out
of product names. The operator reviews the draft before requesting a link.
Operators may explicitly opt into detailed AI context from the WhatsApp panel
when authorized to share these data with the AI provider. This mode adds the
HCP name, original saved summary (up to 6,000 characters), outcomes and notes
(up to 3,000 characters each), and an eligible voice transcript (up to 8,000
characters). The optional voice follow-up consent at recording registration
permits use of that recording's approved transcript by its owner until the
original 24-hour expiry or consent withdrawal. Approved recordings with the
standard consent scope purge their transcripts as before. Expired or withdrawn
transcripts cannot be used for WhatsApp drafting.
Template management is admin-only. Supported dynamic fields are returned from
the WhatsApp options endpoint. Preview and open re-render using accessible CRM
records, the selected approved brochure and pending follow-up dates in UTC.
Templates that require missing data return a validation error. A brochure URL
inserted via its placeholder is not automatically appended a second time.
Deleted templates are archived with their original IDs and excluded from future
selection. Existing communication activity records keep their template references.
Detailed AI drafting allows selecting a recent accessible interaction explicitly
and uses a dedicated prompt focused on recorded facts and follow-up actions.
The draft response identifies the source interaction and which context fields
were supplied. Apply the template archive migration before deploying this version.
Activity logging retains metadata and a fingerprint without draft text.

Draft caps apply across replicas sharing PostgreSQL. Start with one summary worker
and use `SUMMARY_WORKER_MIN_INTERVAL_SECONDS` to pace background calls. Draft calls
have a configurable deadline and no automatic provider retries.
