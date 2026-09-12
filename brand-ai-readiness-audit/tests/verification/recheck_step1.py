"""Adversarial recheck of Step 1. Looks for drift between common/schema.py and
report-schema.json, and for rules documented in severity-rubric.md that nothing
actually enforces."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # <marketplace root>
sys.path.insert(0, str(ROOT))
import jsonschema
from common.schema import *
from common.schema import Coverage, Finding, Recommendation, Report, SchemaError, SuggestedAction

SCHEMA = json.loads((ROOT / "skills/audit-orchestrator/references/report-schema.json").read_text())
issues = []

def probe(name, fn):
    try:
        fn()
        print(f"  ok    {name}")
    except AssertionError as exc:
        issues.append((name, str(exc)))
        print(f"  ISSUE {name}: {exc}")
    except Exception as exc:
        issues.append((name, f"{type(exc).__name__}: {exc}"))
        print(f"  ERROR {name}: {type(exc).__name__}: {exc}")

def base():
    return Report(
        site="example.com", audited_at="2026-09-20T14:32:00Z",
        findings=[Finding(
            id="F-001", title="t", severity="high", evidence="e",
            suggested_action=SuggestedAction("do", "high"),
            category="discoverability", source_skill="crawl-render-audit")],
    )

# A. unknown keys: jsonschema says additionalProperties:false, does Python agree?
def a():
    d = base().to_dict()
    d["unexpected_field"] = 1
    rejected_by_jsonschema = False
    try:
        jsonschema.validate(d, SCHEMA)
    except jsonschema.ValidationError:
        rejected_by_jsonschema = True
    rejected_by_python = False
    try:
        Report.from_dict(d)
    except SchemaError:
        rejected_by_python = True
    assert rejected_by_jsonschema == rejected_by_python, (
        f"drift: jsonschema rejects={rejected_by_jsonschema}, python rejects={rejected_by_python}")
probe("unknown top-level key handled identically", a)

def a2():
    d = base().to_dict()
    d["findings"][0]["bogus"] = 1
    rj = False
    try: jsonschema.validate(d, SCHEMA)
    except jsonschema.ValidationError: rj = True
    rp = False
    try: Report.from_dict(d)
    except SchemaError: rp = True
    assert rj == rp, f"drift on finding: jsonschema={rj}, python={rp}"
probe("unknown key inside a finding handled identically", a2)

# B. rubric says deviating from severity->priority needs a stated reason
def b():
    f = Finding(id="F-001", title="t", severity="low", evidence="e",
                suggested_action=SuggestedAction("do", "critical"),  # deviates, no details
                category="discoverability", source_skill="crawl-render-audit")
    try:
        f.validate()
    except SchemaError:
        return
    raise AssertionError("low-severity finding with critical priority and no stated reason was accepted")
probe("undocumented severity/priority deviation rejected", b)

# C. duplicate URLs in a sample would corrupt any ratio drawn from it
def c():
    f = Finding(id="F-001", title="t", severity="low", evidence="e",
                suggested_action=SuggestedAction("do", "low"),
                category="discoverability", source_skill="crawl-render-audit",
                affected_urls=("https://a.com/x", "https://a.com/x"))
    urls = f.to_dict()["affected_urls"]
    assert len(urls) == len(set(urls)), f"duplicate URLs survive serialisation: {urls}"
probe("duplicate affected_urls collapsed", c)

def c2():
    cov = Coverage(checks_run=["crawlability", "crawlability"])
    got = cov.to_dict()["checks_run"]
    assert len(got) == len(set(got)), f"duplicate checks_run survive: {got}"
probe("duplicate checks_run collapsed", c2)

# D. an empty report is legitimate (clean site) and must validate
def d():
    r = Report(site="example.com", audited_at="2026-09-20T14:32:00Z")
    out = r.to_dict()
    jsonschema.validate(out, SCHEMA)
    assert out["summary"]["total_findings"] == 0
probe("clean-site report with zero findings validates", d)

# E. non-ASCII survives (curly quotes, dashes and currency symbols)
def e():
    r = base()
    r.findings[0] = Finding(
        id="F-001", title="Preisangabe fehlt", severity="high",
        evidence="0/8 Produktseiten nennen den Preis im Text — ₹5,499 nur als Bild.",
        suggested_action=SuggestedAction("Preis als Text ausgeben", "high"),
        category="discoverability", source_skill="crawl-render-audit")
    txt = r.to_json()
    assert "₹5,499" in txt and "Preisangabe" in txt, "non-ASCII mangled"
    assert Report.from_json(txt).to_json() == txt
probe("non-ASCII round-trips intact", e)

# F. coverage.skip() then serialise then reparse
def f():
    r = base()
    r.coverage = Coverage(checks_run=["crawlability"])
    r.coverage.skip("corroboration", "scan budget exhausted before dispatch")
    txt = r.to_json()
    jsonschema.validate(json.loads(txt), SCHEMA)
    assert Report.from_json(txt).to_json() == txt
probe("coverage with skips round-trips", f)

# G. schema $defs referenced but unused, or referenced-but-missing
def g():
    defs = set(SCHEMA["$defs"])
    text = json.dumps(SCHEMA)
    for name in defs:
        assert f'"#/$defs/{name}"' in text, f"$defs.{name} is defined but never referenced"
probe("no orphaned $defs", g)

print()
if issues:
    print(f"{len(issues)} issue(s) found:")
    for n, e in issues:
        print(f"  - {n}: {e}")
else:
    print("no issues found")
sys.exit(1 if issues else 0)
