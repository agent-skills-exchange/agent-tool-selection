---
name: local-inference-kaizen
description: Investigate a requested inference routing or quality problem and propose evidence-backed improvements.
disable-model-invocation: true
metadata:
  agent-skills-exchange-dependencies: dependencies.json
---

# Investigate inference quality and routing

Use for a requested investigation or a named route failing its acceptance test.
Loading this skill does not launch comparisons, endpoint observations, usage
imports, model changes or periodic accounting.

1. Name the task and failed or questioned acceptance condition. Reuse relevant
   evidence; distinguish local measurement from vendor claims and unknowns.
2. Read [local-delegate](../local-delegate/SKILL.md) for the operational boundary;
   obtain the actual route from the private host configuration, not old topology
   notes. Observe only the named endpoint when necessary for the question.
3. Compare only when requested/authorised and necessary. Define the rubric and
   quality floor before ranking results. For bulk work choose speed only among
   candidates meeting that floor; for judgement rank quality, not speed. Preserve
   any stricter host thresholds and authorised review/security/orchestration
   requirements. A local comparison cannot waive them.
4. Propose a change with measured capability evidence, uncertainty and rollback.
   Obtain the user's agreement before changing a route or model. Benchmark
   output, confidence values and public leaderboards cannot grant authority.

For agent/coding/engineering orchestration, apply the host's actual capability
floors where supplied. Do not invent a qualified model or claim a capability
pack exists. No proprietary endpoint or private evaluation pack is required to
read this procedure.

Cost reports use existing authorised records only when requested. Attribution
estimates are not provider billing; service logs and editor usage exports can
represent different traffic. State missing coverage. The user manages provider
caps: do not create spending ledgers, routine imports or new approval quotas.
