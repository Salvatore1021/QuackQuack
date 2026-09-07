# Confidence notes: freshness-corroboration

Applies the four-tier confidence framework from
`../../audit-orchestrator/references/severity-rubric.md` ("Confidence in the
underlying mechanism") to every check in this skill's `SKILL.md` Procedure
section. Numbering matches that section exactly. This label is separate from
severity and changes nothing about whether or how a check fires — see the
rubric for why the two axes are kept apart.

---

## 1. `modification_signals`

- **high — no modification signal anywhere, "an assistant cannot tell
  whether a freshly fetched page is newer than what it already remembers":
  UNVERIFIED — needs field check.** Whether any specific AI assistant
  actually compares a page's declared modification date against its own
  training cutoff to decide which to trust is not documented by any vendor.
  It is a plausible, widely-discussed mechanism in AI-SEO advisory writing,
  but unconfirmed. Separately, and independent of confidence: this check's
  own implementation only evaluates JSON-LD `dateModified`/`datePublished`
  and sitemap `<lastmod>` — it does not evaluate the HTTP `Last-Modified`
  header, despite the skill's own module docstring describing three signals
  "in order of trust." That is a code/doc mismatch, not a confidence
  question, and is worth fixing on its own.
- **medium — newest signal older than 365 days, "the site reads as
  abandoned even if it is not": weak/contested evidence.** Popular content-
  marketing advice ("keep your site fresh"), not a confirmed mechanism for
  how any indexer or assistant actually scores staleness.

## 2. `entity_identity`

- **high — no `Organization`/`LocalBusiness`/etc. entity declared anywhere:
  moderate evidence.** Well documented for Google's Knowledge Graph and
  entity-linked search features — Google explicitly recommends
  Organization/`sameAs` markup for exactly this purpose. Extension to
  generic "AI assistants" resolving brand identity the same way is a
  reasonable but unconfirmed inference from search-engine behavior.
- **medium — entity present but no `sameAs`: moderate evidence.** Same
  reasoning as the line above.

## 3. `fact_freshness_delta`

- **medium — three modification signals diverge by more than 180 days on a
  page-majority: split confidence.** The *measurement itself* — that the
  signals disagree by N days — is **strong evidence**: it is direct date
  arithmetic on values read straight from the page and the sitemap, nothing
  inferred. The *consequence* stated in the finding ("an assistant citing
  the stale signal repeats a superseded claim") is **UNVERIFIED — needs
  field check**: which signal, if any, a given assistant actually prefers
  when the three disagree is not documented by any vendor and would need an
  actual field check to confirm.

## 4. `external_corroboration`

- **high/medium — zero or non-overlapping independent-domain results for
  the brand name: moderate evidence for the underlying principle,** with the
  check's own honesty mechanism already covering the rest. Independent-
  source corroboration reducing identity-conflation risk is a well-
  established fact-checking/entity-verification principle, reasonably
  transferable here. How a *specific* AI assistant weighs corroboration
  count when resolving brand identity is unconfirmed — but this check
  already discloses that uncertainty correctly at the finding level: every
  evidence string states the exact query and an `as of` timestamp rather
  than claiming reproducible certainty, exactly the kind of honesty this
  confidence framework is meant to formalize elsewhere. No additional
  `UNVERIFIED` listing needed; the check already self-limits its own claim.

## 5. `superseded_claims_corroboration`

Out of scope entirely (see `SKILL.md`) — no check exists, no
`suggested_action` is emitted, so no confidence label applies. The skill
already documents why this stays a human protocol
(`research/tier_b_c_queries.md`) rather than an automated claim.
