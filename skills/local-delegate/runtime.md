# Explicit-config CLI and runtime

Run with Python 3.11+ from this package's scripts directory. No dependency
installation or service starts on import or `--help`. A private host hook may
invoke the script; no global installation or symlink replacement is performed.
Commands are operations, not authority grants. The host must approve the actual
data, destination, model, output path and runtime limits before executing them.

```text
python3 local_llm_cli.py --registry PRIVATE_REGISTRY ask "question" --model QUALIFIED_MODEL
python3 local_llm_cli.py --registry PRIVATE_REGISTRY files input.txt -q "question" --model QUALIFIED_MODEL
python3 local_llm_cli.py --registry PRIVATE_REGISTRY write --spec "draft specification" --model QUALIFIED_MODEL --output NEW_FILE
python3 local_llm_cli.py --registry PRIVATE_REGISTRY review --diff EXPORTED_DIFF --model QUALIFIED_MODEL
python3 local_llm_cli.py --registry PRIVATE_REGISTRY route "summarise files"
python3 local_llm_cli.py --registry PRIVATE_REGISTRY endpoints
python3 local_llm_cli.py cost --csv EXISTING_CSV --route-log EXISTING_ROUTE_LOG
python3 local_llm_cli.py --registry PRIVATE_REGISTRY compare --endpoints SELECTED_IDS --out NEW_PRIVATE_DIRECTORY
```

Registry and endpoint options precede the subcommand. Model selection is explicit
for inference commands, with no silent tier/provider replacement. The selected
endpoint's actual API compatibility, authentication and transport protection must
be qualified by the host. There is no fixed network destination or credential
requirement in the portable package: the explicit private registry determines
the destination. This is not a network allowlist or a claim that arbitrary
destinations are approved. Authentication-required routes need their approved
adapter; secrets in endpoint URLs are rejected.

`files` reads exactly the named UTF-8 files; missing/binary/over-bound input fails
before inference instead of silently omitting evidence. `--max-bytes` is optional
and counts file bytes, not tokens. The caller must enforce the actual model's
input limits; the old universal context estimate is not a portable contract.
`write` drafts to stdout unless an explicit new output file is supplied; existing
files and links are never overwritten. Model content is not executed. `review`
uses a host-exported diff rather than invoking an unapproved Git transport. It
does not replace any required independent/security review or approve a merge.

`route` has no implicit health probe or log. Request those explicitly with
`--check-health` and `--log PRIVATE_PATH` when authorised. `endpoints` also needs
`--check-health` for network observation. Ordinary inference performs its one
request without waking another host or probing fallback providers.

## Requested comparisons and reporting

`local_llm_compare.py` exposes `run_one` and `pick_winners` and the same comparison
CLI. It uses three synthetic tasks and a narrow heuristic rubric. The code-writing
scorer inspects a limited AST subset; it never compiles/executes the returned
program. Unsupported constructs score below the floor, not as proved failures
of an otherwise capable model. Bulk winners must meet the configured 1–5 floor
(legacy default4); when none qualifies, there is no winner. Judgement ranks
quality only; ties preserve input order, not fastest runtime. These are toy
heuristics, not agent/security/coding capability qualification or deployment
evidence. Host-specific real-task packs and stricter floors remain binding.

The comparison requires named endpoints, both model roles, explicit registry and
a new output directory. It validates these before requests, observes each selected
endpoint once and makes only the requested task calls. Failed endpoints/tasks are
retained as failures; there is no provider fallback. `compare.json` includes
previews and private route information: keep its directory private. Existing
output directories are never reused. No schedule, route edit or usage import is
created. An execution-success exit does not approve any proposed route change.

`local_llm_cost.py` reads only explicit existing CSV and route-log paths; it does
not search Downloads, discover accounts or query billing services. Missing,
malformed and nonfinite values are visible as incomplete data, not free usage.
Known-value totals/averages are partial when fields are missing; attribution is
withheld for incomplete inputs. Even complete inputs yield an approximate
counterfactual, not measured savings or provider billing. Different traffic
planes and unmatched time windows can invalidate the estimate. Reports are on
request only; this package creates no spending policy, ledger or recurring job.

## Injectable agent loop

`local_llm_agent.run_agent(task, model=..., tools=..., request=..., execute=...,
max_steps=...)` preserves reusable message/tool-call orchestration, not a local
executor. The host supplies both trusted callbacks:

- `request(messages=..., model=..., max_tokens=..., tools=...)` returns one
  OpenAI-style assistant message. It must enforce the approved endpoint/model,
  data boundary and request/response/resource deadline. The simple `chat` helper
  is not a tool-call transport adapter.
- `execute(name, arguments)` verifies live action-bound authority, validates
  the tool schema/resource scope, enforces isolation/deadlines and returns text.
  A callback reference or model tool name is not authority. There is no built-in
  shell, filesystem, network, Git, model-unload or credential tool.

All calls in a model response are validated against the supplied names and JSON
object arguments before any executor runs. Unknown names, duplicate call IDs,
malformed arguments and host denials stop, rather than silently granting a new
tool or reporting success. Step exhaustion returns `complete: false`. Host
resource limits remain necessary; this loop supplies no process/cgroup sandbox.
No actual host callback adapter, tool-capability floor or headless admission is
claimed implemented by the offline tests.
