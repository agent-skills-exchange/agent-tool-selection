---
name: local-delegate
description: Select an authorised local inference route for suitable bulk work without enabling a service or replacing review gates.
disable-model-invocation: true
allowed-tools: Read Write WebFetch
metadata:
  agent-skills-exchange-dependencies: dependencies.json
---

# Local inference delegation

Use only when the requested workload warrants delegation. Simple file reads,
already supplied images, live facts and human decisions use their direct tools.
Loading this skill does not authorise a model call, enable an MCP server, probe
an endpoint, install a model or change a route.

Read the relevant host-owned configuration and verify the actual task, data,
endpoint, model and permitted operations. Local inference may be on another
machine; "local" does not establish a privacy boundary. Tool execution is a
separate capability. Keep secrets and personal/customer data within their
explicitly authorised boundary.
The declared tools describe configuration reads, explicitly requested log writes
and endpoint requests; they grant no authority and do not enforce permissions.

Use a qualified bulk/coding model for suitable bulk work and a qualified general
model for ordinary questions. Careful review, security and orchestration retain
the host's authorised reviewer and quality requirements. Autocomplete or embedding
models are not agent/chat models without specific capability evidence. Routing
heuristics and output confidence are not measured quality or authority proof.

The included [endpoint and routing library](reference.md) supports explicit
registry selection, chat requests, model listing and route recommendations. It
does not execute model-produced shell/file operations, enforce a sandbox, perform
approval verification or supply production configuration. The broader legacy
CLI/agent migration remains incomplete; do not claim drop-in CLI compatibility.

Use health observations only for the actual request or a concrete failure. Do
not poll, silently fail over, substitute a cloud provider or weaken a gate.
Integrate and verify the result yourself. Record a failure accurately rather
than silently repeating bulk work elsewhere. Route changes need the user's
agreement and capability evidence, not a benchmark table alone.

Reporting and comparisons are on request, not routine accounting or background
tasks. See [local-inference-kaizen](../local-inference-kaizen/SKILL.md) when a
specific routing or quality problem needs investigation.
