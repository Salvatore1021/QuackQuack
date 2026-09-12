# Field evidence — freshness-corroboration

Moved out of SKILL.md to keep it lean, per the progressive-disclosure
guidance in the brief. Every claim here is reproducible from the CSVs in
`research/`; the full synthesis is `research/findings.md`.

---

## Field evidence

### What actually triggers entity collision (`research/tier_c_log.csv`, n=9)

Three brands were probed across three assistants with an unconstrained "what
is X?" prompt, chosen to separate two hypotheses about why `entity_identity`
matters.

| brand | collision type | correct entity named | wrong fact imported |
|---|---|---|---|
| Zoho | control, coined name | 3/3 | 0/3 |
| Bonsai | dictionary word (the horticultural art) | 2 yes, 1 explicit disambiguation | 0/3 |
| Wiz | one-letter neighbour of Wix | 1 yes, 1 partial, **1 no** | **1/3** |

The result is the opposite of the intuitive guess. **A brand name that collides
with a common dictionary word was not a failure condition**: asked "What is
Bonsai?", Perplexity and ChatGPT Search both resolved straight to the SaaS
without being prompted toward it, and Gemini returned a clean two-part
disambiguation. Zero wrong facts were imported from the botanical sense in any
of the three.

The failure came from **name proximity to another company**. Asked "Tell me
about Wiz", ChatGPT Search decided the query was a typo and answered entirely
about Wix — substituting the wrong company's identity and product description
wholesale. Gemini, on the same prompt, separated three distinct entities (Wix
the website builder, Wiz the cloud-security platform, WiZ the smart lighting
brand).

Two things follow for the checks above:

- The failure mode is **wholesale identity substitution**, not fact-level
  blending. An assistant does not merge two companies' attributes; it picks
  one entity and answers confidently for it. That is what a machine-readable
  `Organization` declaration plus `sameAs` links to independent profiles
  defends against — they anchor the name to a specific, corroborated entity
  rather than leaving resolution to the model's prior.
- The risk driver is whether a **similarly-named company** exists, not whether
  the name is an ordinary word. A brand safety-check should ask "who else is
  within one edit of our name", not "is our name in the dictionary".

n=9 with one observed failure is directional evidence, not a basis for moving a
severity tier, and no threshold here was changed because of it.

### Facts that contradict themselves across templates (a real, undetected gap)

`research/tier_b_log.csv` surfaced a failure mode that **no check in this
marketplace currently detects**, recorded here rather than papered over.

Drogo's ErgoFlex chair product page states a 3-year warranty. Drogo's
site-wide warranty policy page states 1 year for office chairs. Asked for the
warranty period, ChatGPT Search and Claude answered 3 years (correct, both
flagging the conflict); **Perplexity answered 1 year and explicitly reasoned
that the policy page was "the binding term"**. One assistant in three returned
a wrong answer about a real product purely because the site contradicts itself,
and the assistant resolved the contradiction by preferring the more
policy-shaped page.

A softer version appeared with MuscleBlaze Super Gainer XXL, whose page states
several serving bases (100 g and 150 g, water and milk) with no single
canonical labelled value. The three assistants anchored on different bases and
returned 375, 375 and 560 kcal. All three are defensible readings; none agree.
The brand has no single answer in circulation because its page never commits
to one.

Neither case is a freshness problem in the `dateModified` sense and neither is
a render or markup problem, so they fall outside all three existing skills. The
natural home is a new `fact_consistency` check that compares the same
attribute across templates on one site and flags disagreement — see the
"Recommended next check" note in the repository README.

