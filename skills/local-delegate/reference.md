# Endpoint and routing library

Python 3.11+ standard library only. Put this skill's `scripts` directory on the
application's module search path, then import `local_llm_endpoints` and
`local_llm_route`. No import contacts a service. There is deliberately no bundled
operational `endpoints.json`: pass a private path to `load_registry`, then pass
the returned registry explicitly to endpoint/routing functions. The
[example](examples/endpoints.json) is synthetic,
not an operational endpoint or quality qualification.

Selection: explicit endpoint ID, then the supplied registry default. Unknown or
missing selections fail rather than finding another host. The public library
does not read or modify environment variables. Environment-based legacy CLI
selection/URL overrides and timeout defaults remain private adapter behaviour,
not an implicit input or a drop-in compatible API here. Pass timeouts explicitly.

`chat(endpoint, model, prompt, ...)` makes one OpenAI-compatible chat-completions
POST. `list_models` and `health_check` explicitly contact the named endpoint;
model listing returns an empty list on supported connection/JSON failures, which
does not prove an empty model inventory. Health paths are configured per endpoint.
The network client is a basic unauthenticated adapter, not a credential broker.
Use only an authorised connection protected to the host's required standard;
do not place secrets in registry URLs. Authentication-required deployments need
their approved adapter. Network controls, response containment and authority
verification remain host responsibilities, not implemented enforcement here.

`classify` recommends a route without a health probe by default. `check_health=True`
allows one bounded health observation over configured paths. An unhealthy local
route becomes `ask`; it never contacts a fallback. Model defaults map the bulk
and judgement roles. The shipped table preserves historical role heuristics;
its confidence values are not portable measured capability scores. Review,
security and orchestration recommend the host/cloud reviewer. The legacy
`force_local_review` option produces only an exploratory recommendation; it
cannot replace a required reviewer or approve a route change.

`log_decision` writes only when explicitly called; `dry_run=True` writes nothing.
The log includes a shortened brief and endpoint information. Treat it as private,
pass an approved `log_path` explicitly, and do not call it with sensitive task
content without coverage. A write without an explicit path fails; no hidden
user-home discovery or logging occurs.

The [CLI and runtime](runtime.md) build on these explicit interfaces. No CLI
installer, wake-host operation, model unloading, agent tool executor, usage
import, paid provider fallback or recurring comparison is bundled. Their host
disposition is recorded in [the migration boundary](migration-boundary.md).
Offline mock tests establish behaviour, not live server compatibility or
installed-harness adoption.
