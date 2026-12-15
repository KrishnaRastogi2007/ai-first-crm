# CRM agent tools

Seven registered tools live beside a shared HTTP transport. Registration remains in `app/agents/hcp_agent/tool_registry.py`.

- `crm_request.py`: authenticated requests, timeout, redirect policy, idempotency header and safe API errors. `tool_result` defines the model-facing success/error envelope.
- `search_hcp.py`: HCP filters and ID lookup.
- `log_interaction.py`: create an interaction, including validated structured details.
- `edit_interaction.py`: read the current version and patch explicit fields with optimistic concurrency. Sentiment edits merge into existing details in the service.
- `follow_up.py`: schedule for the authenticated user.
- `interaction_history.py` and `search_interaction.py`: paginated reads.
- `summarize_interaction.py`: supply notes and structured details to the model; this is a read tool and does not persist a generated summary.

All tools return `{"success": true, "data": ...}` or `{"success": false, "error": ...}` with an optional HTTP status. Authorization and data validation remain enforced by the API. Voice transcript storage still requires the separate approved voice workflow.

Run `tests/verify_postgres.ps1` with the project virtual environment on PATH for disposable PostgreSQL integration tests. Live model/browser testing is separate from the mocked-model graph tests.
