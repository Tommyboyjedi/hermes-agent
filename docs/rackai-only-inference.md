# RackAI-only Hermes inference

## Objective

Route all Hermes inference, including primary orchestration, through the existing RackAI Shared Bridge integration. Preserve automatic selection of the physical model by RackAI. No automatic hosted-provider fallback is permitted. Preserve the existing hosted configuration as a manual rollback option outside version control.

## Implementation scope

- Use the existing custom OpenAI-compatible Shared Bridge route and `rackai-service` logical model alias. Reuse the already-qualified local-only auxiliary routing in `agent/rackai_auxiliary.py` and its existing regression coverage. Verify the actual installed configuration and repository ownership before selecting the minimal implementation; prefer configuration over source changes.
- Prepare a version-controlled, sanitized configuration change or reproducible configuration migration and a deployment/rollback procedure. Do not commit credentials, private live configuration, logs, or operational state.
- Verify all primary, child/delegation, auxiliary, background, recovery, continuation and fallback inference paths resolve only to Shared Bridge in the local-only deployment. Preserve existing orchestration policies, tool calls, review, approval, context handling, accounting and local retries. If the bridge is unavailable, fail closed or wait through the existing local retry mechanism; never fall back to hosted inference.
- Ensure the parent does not block its child by retaining an exclusive inference reservation while waiting for delegated work; use existing reservation lifecycle and routing. Do not introduce a new scheduler, change GPU/model assignments, or modify RackAI, Shared Bridge, Headroom or HappieChappie.
- If configuration alone is insufficient, document the precise blocker and smallest necessary source change for operator approval before implementing it.

## Acceptance and delivery

- Test configuration resolution and full mocked orchestration/delegation paths, including tool calls, review, compression and accounting. Confirm zero hosted requests across normal execution and injected 409, 429, 503 and connection failures, including provider recovery paths. Verify reservation handoff/cleanup or clearly identify any remaining live-only qualification.
- Run relevant existing regression tests locally; use deterministic fixtures, no hosted inference or production changes. Live qualification is a separate approved deployment step. Do not start or resume workloads, bring up the bridge, or restart services during implementation.
- Provide the exact deployment and rollback steps, including backing up private live configuration, safely applying the change, handling existing sessions/provider overrides, checking service readiness, validating delegation/resource contention, and confirming zero OpenRouter activity before resuming workloads.
- Commit and push implementation and evidence to this PR branch, mark ready for independent review. Do not merge or deploy. Report remaining limitations and any blocker honestly.
