# Confidence notes: proactive recommendations

Applies the four-tier confidence framework from `severity-rubric.md`
("Confidence in the underlying mechanism") to the five proactive
recommendations `scripts/recommendations.py` can emit. These claims did not
previously live in any `SKILL.md` or `references/` file — they exist only as
`rationale` strings inside the generator itself — so this file is their
first documented home. Order matches the numbered comments in
`recommendations.py`.

Recommendations carry a `rationale`, not `evidence`, and no `severity` (see
`severity-rubric.md`'s "Defect or proactive recommendation?" section) — by
construction, nothing here is a defect. The confidence label still matters
because `proactive_recommendations[]` is sorted by `suggested_action.priority`
in the report, and a reader triaging a long list benefits from knowing which
of these rest on a documented mechanism versus which are popular,
unconfirmed advice extended to AI assistants by analogy.

---

## 1. `AggregateRating` on `Product` JSON-LD

**weak/contested evidence.** Star-rating rich results in Google Search are
well documented. Whether AI assistants specifically use `AggregateRating` as
a "structured hook" to cite social proof — the rationale's own framing — is
not confirmed by any assistant vendor. Popular SEO advice extended to
assistants by analogy, not a demonstrated mechanism.

## 2. `ContactPoint` on `Organization` JSON-LD

**weak/contested evidence.** Same shape of claim as #1: plausible, widely
recommended, unconfirmed for AI-assistant retrieval specifically. No vendor
publishes whether `ContactPoint` markup changes what a "how do I contact X"
query surfaces from an assistant versus plain visible contact-page text.

## 3. `FAQPage` JSON-LD

**weak/contested evidence** — currently the least evidenced of the five.
Google narrowed `FAQPage` rich-result eligibility in search significantly a
few years ago (worth confirming the exact current policy before citing it as
supporting rationale — see `/audit-plan/needs-verification.md`), which
already undercuts the search-engine-analogy case this kind of recommendation
usually leans on. Whether AI assistants weight `FAQPage` markup specifically
for question-shaped queries, as the rationale claims, is unconfirmed by any
vendor.

## 4. `/llms.txt`

**weak/contested evidence.** This is the canonical example cited in
`severity-rubric.md`'s confidence framework and was the example named when
this labeling task was requested. `llms.txt` (llmstxt.org) is a community-
proposed convention with no publicly confirmed adoption or consumption by
any major AI-assistant vendor (OpenAI, Anthropic, Google, Perplexity) as of
this writing. Popular recommendation, no confirmed causal effect.

## 5. `hreflang` alternates

**UNVERIFIED — needs field check**, with an important split. `hreflang` is
extremely well documented for Google Search specifically — a long-standing,
explicitly documented Google Search Central feature for regional/language
URL targeting; on that narrower claim alone this would be **moderate
evidence**. But the recommendation's own rationale justifies it through a
different, AI-assistant-specific mechanism: that an assistant "weighted by
the user's inferred geography" might cite a regional store's page over the
brand's own without `hreflang` to disambiguate. That specific claim about
assistant-side geographic weighting is not documented by any assistant
vendor and is not the same claim as Google Search's well-documented regional
targeting. Because the recommendation's stated rationale rests on the
unconfirmed half rather than the well-documented half, the recommendation as
written is marked `UNVERIFIED` rather than `moderate` — check with a live
assistant before trusting the rationale text as given.
