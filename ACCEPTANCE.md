# Release acceptance

- A fresh checkout on a supported Mac can install from the committed lock, generate the default fixture, run tests and execute an offline demo after dependency installation. Document exact commands, Python/macOS versions and CPU architecture actually tested.
- Provide setup, test, reproduce and demo targets (Makefile or documented CLI equivalents). No secrets, GPU, containers, hosted models or paid APIs are required. Use project-local configurable paths and ports.
- Record input provenance/license or synthetic generation assumptions, seed, schema, time boundaries, row counts and hashes. Document leakage controls or the relevant ordering/consistency contract.
- Unit tests cover core logic and failure paths. An integration test exercises the normal entry point on a tiny fixture. Repeat the default run from clean state and verify output equality or documented numeric tolerances. Exercise the project-specific cases in SPEC.md.
- Write a machine-readable run manifest with code revision or source hash, command, configuration, dependencies, input IDs, baseline/oracle and observed results. Every reported value traces to an artifact. Report negative findings and limitations.
- README includes the problem, architecture, run commands, demo walkthrough, results with denominators and limitations. Provide an interview guide covering design choices, a failure investigation, alternatives and scaling limits. Include the question in SPEC.md.
- Provide two factual resume bullets grounded in implemented code or verified run artifacts. Quantitative claims require linked evidence and workload context. Avoid claims of deployment, business impact or employment history without direct evidence.
