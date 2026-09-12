# Field evidence — engagement-audit

Moved out of SKILL.md to keep it lean, per the progressive-disclosure
guidance in the brief. Every claim here is reproducible from the CSVs in
`research/`; the full synthesis is `research/findings.md`.

---

## Field evidence

### The page an assistant deep-links to is usually an article, not a product page

`research/tier_a_log.csv` recorded every URL five assistants cited across ten
commercial queries. Of 225 unique cited URLs, **56% are editorial pages** —
buying guides, comparison round-ups, explainers — against 5% storefront or
collection pages. Among the Google-ranked URLs that no assistant cited, the
mix inverts toward storefronts (12.6%).

This is the concrete form the Round-2 "arrives mid-journey" problem takes in
practice. The visitor an assistant sends is rarely dropped onto a product
page with an obvious buy button. They are dropped onto a long article — often
one the brand itself published — and whether that article routes them onward
is the entire conversion question. That is precisely what `next_steps` (check
4) and `content_end_orphaning` (check 10) measure, and it is why check 10 is
scoped to long-form pages (`word_count >= 400`) rather than to all pages.

The `greensoul.online` case makes the point without any inference. Both
ChatGPT Search and Perplexity cited its `/blogs/blog/...` ergonomic-chair
buying guides. Neither cited its storefront, which ranked 2nd in Google for
the same query. For assistant-referred traffic, that blog post *is* the store's
front door — so a missing read-next module or a missing path from the guide to
a product is not a minor content nicety, it is the funnel.

A supporting observation from the same corpus: asked for beginner mass-gainer
recommendations, Perplexity's citation set drifted into FSSAI nutrition-
labelling regulations and "how to read a supplement label" explainers
alongside the product round-ups. Where per-product facts were not extractable,
the answer was filled with generic category content — which means arriving
visitors land on explainer pages carrying no product context at all, with
orientation and next-step affordances doing all the work.

### Audit behaviour on this corpus

Running the full orchestrator over sites from both classes (12 pages each)
produced comparable, low-severity reports on each side — hellobonsai.com
(cited) 4 findings, followupboss.com (cited) 7, deyga.in (ignored) 7,
cellbell.in (ignored) 3, with no critical findings anywhere. The engagement
checks are measuring on-site hygiene, which is distributed similarly across
both classes; they are deliberately **not** a citation predictor, and no
finding in this skill should be read as one.

