"""Step 1 acceptance check for brand-ai-readiness-audit.

Scratch verification against BUILD_ORDER.md's Step 1 done-criteria. Promote to
tests/test_schema_contract.py in Step 7.
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # <marketplace root>
sys.path.insert(0, str(ROOT))

import jsonschema  # dev-only

from common.schema import (
    SEVERITIES, PRIORITIES, SEVERITY_TO_PRIORITY,
    Coverage, Finding, Recommendation, Report, SchemaError, SuggestedAction,
)

SCHEMA = json.loads(
    (ROOT / "skills/audit-orchestrator/references/report-schema.json").read_text()
)

passed, failed = [], []


def check(name, fn):
    try:
        fn()
        passed.append(name)
    except Exception as exc:  # noqa: BLE001
        failed.append((name, f"{type(exc).__name__}: {exc}"))


def sample_report():
    return Report(
        site="example.com",
        audited_at="2026-09-20T14:32:00Z",
        findings=[
            Finding(
                id="F-002",
                title="Product pages carry no JSON-LD structured data",
                severity="high",
                evidence="Crawled 12 product pages; 0/12 contain a schema.org JSON-LD block.",
                suggested_action=SuggestedAction(
                    summary="Add Product/Offer JSON-LD to every product page.",
                    priority="high",
                    details="Emit name, sku, offers.price and offers.availability server-side.",
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
                affected_urls=("https://example.com/p/velocity-x9", "https://example.com/p/atlas-2"),
            ),
            Finding(
                id="F-001",
                title="Site-wide crawl block in robots.txt",
                severity="critical",
                evidence="robots.txt line 3 reads 'Disallow: /' for User-agent: *.",
                suggested_action=SuggestedAction(
                    summary="Remove the site-wide Disallow rule.", priority="critical"
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
            ),
            Finding(
                id="F-003",
                title="No site search on a large catalogue",
                severity="medium",
                evidence="Sampled 20 pages across 3 templates; no search input present in any header or footer.",
                suggested_action=SuggestedAction(
                    summary="Add a persistent site search field to the global header.",
                    priority="medium",
                ),
                category="engagement",
                source_skill="engagement-audit",
            ),
        ],
        proactive_recommendations=[
            Recommendation(
                id="R-001",
                title="Publish a machine-readable pricing page",
                rationale=(
                    "Structured data is valid where present, so nothing is broken; a single "
                    "canonical pricing page gives assistants one unambiguous source to quote "
                    "instead of reconciling per-product offers."
                ),
                suggested_action=SuggestedAction(
                    summary="Add a /pricing page with Offer JSON-LD covering the full range.",
                    priority="medium",
                ),
                category="discoverability",
                source_skill="audit-orchestrator",
            ),
        ],
        coverage=Coverage(
            checks_run=["crawlability", "structured_data", "render_gap", "orientation"],
            pages_fetched=20,
            robots_disallowed_paths=1,
            elapsed_seconds=42.318,
        ),
    )


# 1 - imports resolve
check("import common.schema", lambda: Report and Finding and Recommendation)


# 2 - a report with one defect and one proactive item validates
def t_validate():
    sample_report().validate()


check("sample report validates", t_validate)


# 3 - counts reconcile with the arrays
def t_counts():
    d = sample_report().to_dict()
    s = d["summary"]
    assert s["total_findings"] == 3, s
    assert s["critical"] == 1 and s["high"] == 1 and s["medium"] == 1, s
    assert s["low"] == 0 and s["info"] == 0, s
    assert sum(s[k] for k in SEVERITIES) == s["total_findings"], s
    assert s["total_recommendations"] == 1, s


check("summary counts reconcile", t_counts)


# 4 - validates against the authoritative JSON Schema
def t_jsonschema():
    jsonschema.validate(instance=sample_report().to_dict(), schema=SCHEMA)


check("validates against report-schema.json", t_jsonschema)


# 5 - the JSON Schema document is itself well-formed
def t_metaschema():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


check("report-schema.json is a valid Draft 2020-12 schema", t_metaschema)


# 6 - deterministic output regardless of the order findings were appended
def t_determinism():
    canonical = sample_report().to_json()
    for seed in range(5):
        r = sample_report()
        random.Random(seed).shuffle(r.findings)
        random.Random(seed).shuffle(r.proactive_recommendations)
        assert r.to_json() == canonical, f"output differs after shuffle (seed {seed})"
    # severity order is actually applied
    order = [f["severity"] for f in json.loads(canonical)["findings"]]
    assert order == ["critical", "high", "medium"], order


check("output is deterministic and severity-ordered", t_determinism)


# 7 - full round-trip through JSON
def t_roundtrip():
    original = sample_report().to_json()
    assert Report.from_json(original).to_json() == original


check("JSON round-trip is lossless", t_roundtrip)


# 8 - a mis-stated summary in an incoming document is rejected, not corrected
def t_bad_summary():
    d = sample_report().to_dict()
    d["summary"]["total_findings"] = 99
    try:
        Report.from_dict(d)
    except SchemaError:
        return
    raise AssertionError("mismatched summary was accepted")


check("mismatched incoming summary is rejected", t_bad_summary)


# 9 - negative cases
def t_negatives():
    base = sample_report()

    # unknown severity
    try:
        Finding(
            id="F-004", title="x", severity="catastrophic", evidence="y",
            suggested_action=SuggestedAction("do x", "high"),
            category="discoverability", source_skill="crawl-render-audit",
        ).validate()
        raise AssertionError("unknown severity accepted")
    except SchemaError:
        pass

    # duplicate finding id
    dup = sample_report()
    dup.findings.append(dup.findings[0])
    try:
        dup.validate()
        raise AssertionError("duplicate finding id accepted")
    except SchemaError:
        pass

    # malformed id
    try:
        Finding(
            id="1", title="x", severity="low", evidence="y",
            suggested_action=SuggestedAction("do x", "low"),
            category="engagement", source_skill="engagement-audit",
        ).validate()
        raise AssertionError("malformed id accepted")
    except SchemaError:
        pass

    # empty evidence
    try:
        Finding(
            id="F-009", title="x", severity="low", evidence="   ",
            suggested_action=SuggestedAction("do x", "low"),
            category="engagement", source_skill="engagement-audit",
        ).validate()
        raise AssertionError("blank evidence accepted")
    except SchemaError:
        pass

    # impossible timestamp
    bad = sample_report()
    bad.audited_at = "2026-13-45T99:99:99Z"
    try:
        bad.validate()
        raise AssertionError("impossible timestamp accepted")
    except SchemaError:
        pass

    # 'info' is not a valid action priority
    try:
        SuggestedAction("do x", "info").validate()
        raise AssertionError("info priority accepted")
    except SchemaError:
        pass

    assert base.validate() is base


check("negative cases rejected with SchemaError", t_negatives)


# 10 - a Recommendation structurally cannot carry a severity
def t_no_severity_on_recs():
    assert "severity" not in Recommendation.__dataclass_fields__
    d = sample_report().to_dict()
    assert "severity" not in d["proactive_recommendations"][0]
    assert d["summary"]["total_findings"] == len(d["findings"])


check("recommendations cannot carry a severity", t_no_severity_on_recs)


# 11 - coverage records skipped checks with reasons
def t_coverage():
    r = sample_report()
    r.coverage.skip("corroboration", "no web search tool available to this agent")
    d = r.to_dict()
    jsonschema.validate(instance=d, schema=SCHEMA)
    assert d["coverage"]["checks_skipped"][0]["reason"].startswith("no web search")
    assert d["coverage"]["elapsed_seconds"] == 42.32


check("coverage records skips and validates", t_coverage)


# 12 - severity -> priority map is total and lands in the priority enum
def t_rubric_map():
    assert set(SEVERITY_TO_PRIORITY) == set(SEVERITIES)
    assert set(SEVERITY_TO_PRIORITY.values()) <= set(PRIORITIES)
    assert SEVERITY_TO_PRIORITY["info"] == "low"


check("severity->priority mapping is total", t_rubric_map)


# 13 - marketplace.json: exactly one entrypoint, unique ids, paths resolve
def t_manifest():
    m = json.loads((ROOT / "marketplace.json").read_text())
    skills = m["skills"]
    entry = [s for s in skills if s.get("entrypoint") is True]
    assert len(entry) == 1, f"expected exactly one entrypoint, got {len(entry)}"
    assert entry[0]["id"] == "audit-orchestrator", entry[0]
    ids = [s["id"] for s in skills]
    assert len(ids) == len(set(ids)), ids
    for s in skills:
        assert (ROOT / s["path"]).is_dir(), f"missing path {s['path']}"


check("marketplace.json well-formed", t_manifest)


# 14 - no vendored copies leaked into the source tree
def t_no_vendored():
    leaked = list(ROOT.glob("skills/*/scripts/common"))
    assert not leaked, f"vendored common/ found in source tree: {leaked}"


check("no vendored common/ in source tree", t_no_vendored)


print(f"\n{'=' * 62}")
for name in passed:
    print(f"  PASS  {name}")
for name, err in failed:
    print(f"  FAIL  {name}\n        {err}")
print(f"{'=' * 62}")
print(f"{len(passed)} passed, {len(failed)} failed\n")

if not failed:
    print("Sample report:\n")
    print(sample_report().to_json())

sys.exit(1 if failed else 0)
