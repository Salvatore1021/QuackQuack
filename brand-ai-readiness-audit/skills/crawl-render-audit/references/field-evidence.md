# Field evidence — crawl-render-audit

Moved out of SKILL.md to keep it lean, per the progressive-disclosure
guidance in the brief. Every claim here is reproducible from the CSVs in
`research/`; the full synthesis is `research/findings.md`.

---

## Field evidence

The thresholds above are not guesses extended from SEO advice. They are backed
by two field studies in `research/`, both run against live assistants and live
sites. Every number here is reproducible from the CSVs.

### Ranking is not citation (`research/tier_a_log.csv`, n=30)

Ten commercial queries (ecommerce, appliances, SaaS) were put to ChatGPT
Search, Perplexity, Claude, Gemini and Copilot, and every cited URL was
recorded against that query's Google top 10.

| | ranked URLs | also cited | overlap |
|---|---|---|---|
| ecommerce | 156 | 7 | **4.5%** |
| appliances | 90 | 8 | **8.9%** |
| SaaS | 90 | 12 | **13.3%** |
| **all** | **336** | **27** | **8.0%** |

92% of the pages Google ranks for these queries were cited by no assistant at
all. This is the single most important justification for the whole skill:
**a site can rank and still be invisible to assistants**, so the reach and
read failures this skill detects are not a restatement of search ranking.

Two paired cases isolate the page from the brand, which rules out "that brand
is simply obscure" as the explanation:

- **forestessentialsindia.com** — `/about-us`, a prose page describing the
  company, was cited by ChatGPT Search. `/facial-care.html`, the storefront
  template, ranked 7th in Google and was cited by nobody.
- **greensoul.online** — two `/blogs/blog/...` buying guides were cited by
  ChatGPT Search *and* Perplexity. The storefront root ranked 2nd in Google
  and was cited by nobody.

Across unique URLs, storefront/collection pages are 12.6% of the ignored set
but only 5.3% of the cited set. Within the ecommerce queries specifically,
ranked editorial pages were cited 25% of the time (3/12) against 11% for
ranked storefront and brand-root pages (3/27). Small n, so this is recorded as
directional rather than as a tuned constant — but the direction is consistent
across all four ecommerce queries and it is why `research/measurements.csv` now
labels every captured page `cited` or `ignored` (see `research/capture_research_corpus.py`).

### What the cited/ignored corpus does and does not show (`research/measurements.csv`)

`research/capture_research_corpus.py` was rebuilt around the finding above: it now
captures 11 pages an assistant verifiably cited and 11 pages that ranked in
Google's top 10 for the same queries and were cited by nobody, plus 7 retained
mechanism fixtures. Two negative results matter more than any positive one, and
both are recorded here rather than quietly dropped:

**1. The render-gap thresholds do not fire on healthy popular sites.** 10 of 11
cited pages and 11 of 11 ignored pages score `healthy` under the dual-signal
rule. That is the intended behaviour — it confirms the `word_count` guard is
doing its job and that Shopify/Next.js/Angular sites are not being flagged for
shipping framework JS.

**2. Therefore render-gap does not explain why the ignored pages are ignored.**
Those pages are not broken. They carry 2,500-7,500 words of server-rendered
text and valid JSON-LD. Whatever keeps them out of assistant answers, this
check does not measure it, and no finding in this skill should be read as
predicting citation.

What *does* separate the two classes is document density, not content volume.
Median values, cited vs ignored:

| | cited | ignored | |
|---|---|---|---|
| word_count | 2,997 | 2,682 | **1.1x — no difference** |
| text_to_code_ratio | 0.0613 | 0.0146 | 4.2x |
| inline_script_chars | 82,404 | 403,999 | 4.9x |
| script_count | 23 | 100 | 4.3x |
| image_count | 17 | 71 | 4.2x |
| raw_bytes | 306,880 | 827,947 | 2.7x |

The cited pages say the same amount and deliver it in a quarter of the
document. The `greensoul.online` paired control rules out platform as the
explanation: the cited buying guide scores ratio 0.0333/2,946 words, the
ignored storefront root on the same brand and same Shopify stack scores
0.0075/732 words — a 4.4x ratio gap that matches the cross-class gap almost
exactly.

This is a correlation over n=11 vs n=11 with a known confound (the ignored set
skews toward product-grid templates), so **no threshold in this skill has been
tuned to it**. It is recorded as the strongest candidate signal for a future
`content_density` check, and as the reason `text_to_code_ratio` is still
measured and reported even though `render_gap` deliberately neutralises it with
the word-count guard.

**A critical render-gap finding is not proof of invisibility.** The one cited
page that does trip the critical rule is rtings.com's programming-keyboard
review: 307 KB of HTML whose only raw visible text is the nav menu (165 words,
ratio 0.0032), with the entire article body client-rendered. Google ranks it
first and Claude cited it. So an assistant reached and used a page this check
calls a site-wide-grade shell. Treat a critical render-gap finding as a
serious, fixable risk, not as evidence that a site cannot be cited.

### AI-crawler blocks explain cases nothing else could

The `ai_crawler_block` condition was added after a case the on-page checks could
not account for. kreo-tech.com ranks 2nd in Google for *best budget mechanical
keyboard for programmers* and was cited by none of ChatGPT Search, Claude or
Perplexity, yet its audit was clean. Comparing it against greensoul.online — a
brand-owned Shopify blog post on the same platform that **was** cited twice —
every measurable on-page signal came out a tie or slightly favoured kreo
(ratio 0.0341 vs 0.0333, JSON-LD 3 vs 3, self-mentions 26 vs 40). The
difference was not on the page.

Running the new check across the corpus found the blocks the on-page checks
were blind to:

| origin | class | AI crawlers blocked | tier |
|---|---|---|---|
| nytimes.com | ignored | **15 of 16** | critical |
| tomshardware.com | ignored | 5 of 16 | high |
| forestessentialsindia.com | cited | 8 of 16 | high |
| all 24 other origins | — | 0 | pass |

NYT Wirecutter ranked 9th for the keyboard query and was cited by no assistant;
it disallows GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot and
Google-Extended by name. That is a complete, mechanical explanation for one of
the corpus's most puzzling entries — an authoritative, text-dense, well-marked-up
page that every assistant ignored.

Two honest limits. Tom's Hardware blocks only secondary crawlers (Amazonbot,
Bytespider, meta-externalagent, cohere-ai, YouBot) and still allows all five
citation-critical ones, so the check correctly scores it `high` and it does
**not** explain why that page went uncited. And forestessentialsindia.com
blocks 8 tokens yet ChatGPT Search cited its `/about-us` anyway — so a block is
strong evidence of risk, not proof of exclusion. It did not explain kreo either:
kreo blocks nothing.

### Cited facts have to be literal rendered text (`fact_explicitness`)

Gemini's citations for *best CRM for a small real estate agency* were all
`#:~:text=` scroll-to-text fragments, each anchored to an exact visible string
— including `Starting price: $14.90/user/month` on freshworks.com. A fragment
like that can only be constructed against text present in the delivered
document. A price that lives only in `Offer.price` JSON-LD, or only inside a
pricing-table image, cannot be anchored, quoted, or verified this way. That is
the mechanism behind the "phantom facts" rule above, observed directly rather
than assumed.

### Facts assembled client-side come back partial (`render_gap`)

`research/tier_b_log.csv` asked assistants for one specific, verifiable fact per
brand. Where the fact sat in visible body copy the assistants were reliable:
Bonsai's 7-day trial and Wix's custom-domain rule were answered correctly by
3/3 assistants each, from ordinary server-rendered pricing and support pages.

Kilmora is the counter-case. Asked for the price of its apricot oil, all three
assistants could only return the range endpoints (₹220 and ₹660) and the size
list; none could state the 100 ml price, which is selected through a variant
control. Perplexity failed outright and hallucinated that Kilmora is "a
marketplace with many independent sellers." A fact that only exists after a
client-side selector runs is not extractable, which is what the dual-signal
render-gap rule and the phantom-facts rule are for.

One further failure has no check behind it yet and is recorded honestly as a
gap: Claude asserted that the Cosmic Byte Pandora TKL has per-key RGB, which it
does not. The product page states what the lighting *is* but never negates the
alternative, and the model filled the silence from its prior. Detecting
"facts a page never explicitly denies" is not something this skill attempts.

