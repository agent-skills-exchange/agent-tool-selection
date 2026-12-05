# Agent tool selection

The optional preferred-tools skill supplies a lookup method, not a universal tool
catalogue or access broker. Private catalogues and credential routes remain at
the host. A synthetic example shows the interface without real accounts or paths.

Load skills/preferred-tools/SKILL.md when selecting a tool for an actual task.
No service, network or credentials are required to read it. GPL-3.0-only.
Run packaging tests with Python 3.11+:
`python3 -I -m unittest discover -s tests -v`.
Source availability is not proof of installation or runtime adoption.
The optional local-delegate package adds an explicitly configured endpoint and
routing library; local-inference-kaizen covers requested quality investigations.
No live registry, credentials, background service or model is bundled. Python
3.11+ is required for executable helpers. The public explicit-config CLI,
comparison/reporting helpers and injectable agent loop are documented in
skills/local-delegate/runtime.md; the private host adapter boundary is explicit
in that skill's migration-boundary.md. No installed caller switch is implied.
Assisted-by: Briar.
