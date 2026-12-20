<div align="center">
  <img src="assets/hero-banner.svg" alt="Claude Extraction Eval &amp; Calibration" width="100%" />
  <br/><br/>
  <p>
    <a href="https://github.com/kenseiAmit/claude-extraction-eval-observability/actions/workflows/ci.yml"><img src="https://github.com/kenseiAmit/claude-extraction-eval-observability/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/Anthropic-Claude%20Haiku%204.5-2563EB?style=flat-square" alt="Claude" />
    <img src="https://img.shields.io/badge/Pytest-114%2B%20Passed%20%280%20Mypy%2FRuff%20Errors%29-16A34A?style=flat-square&amp;logo=pytest&amp;logoColor=white" alt="Pytest" />
    <img src="https://img.shields.io/badge/Eval-Sliced%20Brier%20%2B%20Perturbation%20Testing-0D9488?style=flat-square" alt="Calibration" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="License" /></a>
  </p>
  <img src="assets/live-demo.svg" alt="Live Execution Trace" width="96%" />
</div>

---

![Claude Extraction Eval, Sliced Calibration & Harness Blueprint](docs/images/architecture_blueprint.png)

Production evaluation, confidence calibration, and observability monorepo for **Anthropic Claude** structured extraction and multi-source synthesis pipelines—verified across **`114+` `pytest` tests** and controlled fault-injection experiments.

![Brier Calibration & Perturbation Telemetry](docs/images/brier_calibration_and_perturbation.png)

---

## 1. Three-Package Architecture & Empirical Highlights

> **v1.1.0 Update:** Added **OpenTelemetry (`observability.py`)** span tracing across all three packages and an executable **`context_compactor.py`** engine in `policy-extractor`.

| Package | Tests | Reliability Pattern | Verified Perturbation / Calibration Result |
| :--- | :---: | :--- | :--- |
| **[`packages/policy-extractor`](packages/policy-extractor)** | `45 passed` | Error-classified retry (`missing_source` vs `format`), blind second-model reviewer, 3-signal HITL router, sliced Brier calibration | Unmasked `umbrella / exclusions` (`conf=0.93, acc=0.00, brier=0.865`) hidden behind `0.291` aggregate Brier; halted `missing_source` after `1` call instead of `4`. |
| **[`packages/mortgage-extractor`](packages/mortgage-extractor)** | `25 passed` | Two-pass classifier → nullable doc-type schema + Python cross-field arithmetic consistency validator | Caught `-$1,250.00` paystub earnings/YTD mismatch (`exit 1`); verified `consistent: true` (`exit 0`) on repaired fixture. |
| **[`packages/supply-chain-risk`](packages/supply-chain-risk)** | `34 passed` | `ReaderResult` timeout envelope isolation, `all-MiniLM-L6-v2` vector claim memory, date-guarded corroboration vs `ESCALATE` | `--simulate-timeout` degraded cleanly (`exit 0`) with zero partial-row vector pollution, surfacing `[single source only]` badges. |

---

## 2. Sample Policy Pipeline & Calibration Output ([`evaluation/01-policy-pipeline/pipeline-run.txt`](evaluation/01-policy-pipeline/pipeline-run.txt))

```text
2026-10-01 21:12:30,517 INFO HTTP Request: POST https://api.anthropic.com/v1/messages "HTTP/1.1 200 OK"
2026-10-01 21:12:35,734 INFO HTTP Request: POST https://api.anthropic.com/v1/messages "HTTP/1.1 200 OK"
2026-10-01 21:12:35,735 INFO review_disagreement policy_id=POL-2025-010 fields=['premium_amount']
{
  "decisions_written": 9,
  "auto_approve": 0,
  "human_review": 9,
  "spot_check": 0,
  "escalations": 1,
  "pattern_summary": {
    "endorsements_absent": {
      "count": 1,
      "policies": [
        "POL-2025-009"
      ],
      "categories": [
        "missing_source"
      ]
    },
    "premium_does_not_match_components": {
      "count": 1,
      "policies": [
        "POL-2025-010"
      ],
      "categories": [
        "consistency"
      ]
    }
  },
  "output_path": "routing_decisions.json"
}
exit code: 0
```

Companion architectural brief on `stop_reason` harness loops and `56.8%` context compression: [`docs/harness_engineering_case_study.md`](docs/harness_engineering_case_study.md).

---

## 3. Quick Start

```bash
(cd packages/policy-extractor && pytest)
(cd packages/mortgage-extractor && pytest)
(cd packages/supply-chain-risk && pytest)
python evaluation/calibration_report.py
```

## License

MIT License — see [LICENSE](LICENSE).
