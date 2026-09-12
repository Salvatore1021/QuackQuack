# Adobe University Hackathon 2026 — Round 3

This repository contains one deliverable: the
**[`brand-ai-readiness-audit/`](brand-ai-readiness-audit/)** Agent Skill
Marketplace. That directory is the submission — zip it and submit it.

**Start here: [`brand-ai-readiness-audit/README.md`](brand-ai-readiness-audit/README.md)**

## Quick start

```bash
cd brand-ai-readiness-audit
pip install -r requirements.txt
python skills/audit-orchestrator/scripts/run.py hellobonsai.com
```

## What is where

| path | contents |
|---|---|
| [`brand-ai-readiness-audit/`](brand-ai-readiness-audit/) | the marketplace — 4 skills, 21 checks, one entrypoint |
| [`brand-ai-readiness-audit/README.md`](brand-ai-readiness-audit/README.md) | full documentation: skills, composition, report schema, research methodology, guardrails |
| [`brand-ai-readiness-audit/research/findings.md`](brand-ai-readiness-audit/research/findings.md) | the 12 field-research findings, including the refuted hypotheses |
| [`brand-ai-readiness-audit/research/`](brand-ai-readiness-audit/research/) | raw data: 4 assistant-query logs, the calibration corpus, the 266-domain access screen |
| [`brand-ai-readiness-audit/tests/`](brand-ai-readiness-audit/tests/) | 70 unit tests + a 49-check verification suite |

## Verifying it works

```bash
cd brand-ai-readiness-audit
pip install -r requirements-dev.txt
python -m pytest tests/ -q                 # 70 tests
python tests/verification/run_checks.py    # 49 checks, no external network
```

Nothing outside `brand-ai-readiness-audit/` is part of the submission.
