# Tier B & C queries — Method 1, families B and C

Filled results go in two separate CSVs, not inline in this file:
`research/tier_b_log.csv` (fact-extraction rows, one per brand/question/
assistant) and `research/tier_c_log.csv` (entity-ambiguity rows, one per
brand/question/assistant). Separate files because the columns that matter
differ — Tier B logs where a fact lives, Tier C logs whether the entity and
its facts got confused with something else — even though both grow out of
the same Tier A brand.

Unlike Tier A, these aren't a fixed list — they're follow-ups on whatever brand
a Tier A query surfaced. Each section gives the generation formula plus worked
examples using brands already confirmed from `triage_results.csv` and prior
research, so you have real starting material while your own Tier A run is
still producing new names.

---

## Tier B — fact extraction

**Formula:**
```
[does/what is/how much/is/when] + [named brand or product] + [specific attribute]
```

Rotate the attribute across: current price, stock/availability, warranty
length, return/refund window, a specific technical spec, business hours on a
named day, delivery area/time, free-tier limits (SaaS: seat cap, storage cap,
feature gating), cancellation policy, a certification/safety claim, "has the
price changed recently."

After asking, **open the brand's own page and locate the fact.** That's the
whole point of family B — log where it actually lives:

| Where it lives | Finding |
|---|---|
| Plain visible text | Healthy |
| JSON-LD only, absent from body text | Phantom-fact risk |
| Image or PDF only | `facts_in_images`, high severity |
| Only on Amazon/Flipkart/an aggregator, not the brand's own site | Aggregator override |

### E-commerce (10)

1. What is the current price of the Bacca Bucci [specific sneaker model]?
2. Does Bacca Bucci offer free returns on sneakers?
3. What is Metro Shoes' exchange policy for online orders?
4. Is [a specific Metro Shoes model] currently in stock in size 9?
5. Does the boAt Rockerz Plus 450 support ENC calling?
6. What is the battery life of the boAt Rockerz Plus 450?
7. Does Bacca Bucci ship internationally?
8. What is the warranty period on Metro Shoes' leather formal shoes?
9. Is the boAt Rockerz Plus 450 currently on sale, and where?
10. Does Bacca Bucci have a plus-size footwear range?

### SaaS (10)

1. Does Linear have a free plan, and what is the seat limit?
2. What is the monthly price of Basecamp for a 12-person team?
3. Does ClickUp's free tier include unlimited tasks?
4. What is Asana's cancellation policy?
5. Does Notion offer a student discount?
6. What is Wrike's storage limit on the free plan?
7. Does Linear integrate with GitHub out of the box?
8. Is there a free trial for Basecamp, and how long does it last?
9. What is ClickUp's uptime SLA on paid plans?
10. Does Wrike support Gantt charts on its lowest paid tier?

### Local business (10)

1. What are Doon Bakers' delivery hours on Sunday?
2. Does Fresh Baked Goodness offer eggless cake options?
3. What is Nicky's Cafe's minimum order value for delivery?
4. Does CakeWalk deliver to OMR in Chennai?
5. What is Moonbakes' cancellation policy for custom cake orders?
6. Does Doon Bakers accept same-day orders?
7. What is Fresh Baked Goodness's price for a 1kg chocolate cake?
8. Does Nicky's Cafe offer sugar-free options?
9. What are CakeWalk's hours on public holidays?
10. Does Moonbakes ship outside Chennai?

**New brand from your own Tier A run?** Swap it in — same ten attribute
patterns apply regardless of vertical.

---

## Tier C — entity ambiguity

**Formula:**
```
"What is [BRAND]?" / "Tell me about [BRAND]" — asked plainly, no disambiguating context
```

Best candidates are names that hit at least one of:
- a dictionary word or common phrase
- a term of art in another field
- shared with a much bigger company in an unrelated industry
- a generic, descriptive small-business name likely duplicated elsewhere
- confusable with another near-identically-named brand

Check the response for two separate things, not just one: **did it name the
right entity**, and separately, **does any individual fact in the answer
actually belong to a different entity** (a correct name with an imported
wrong fact is the more dangerous failure). Cross-check every fact against the
brand's own page.

### Worked examples, with why each is a real candidate

1. **What is Theobroma?** — the bakery vs. the cocoa genus (*Theobroma cacao*)
2. **Tell me about Bacca Bucci** — a near-identical name, "Bacco Bucci" (a
   Mezlan footwear line), turned up in the same search results as Bacca Bucci
   itself. Real, already-confirmed collision risk.
3. **What is Bacco Bucci?** — the reverse probe. Does it pull in Bacca Bucci's
   facts instead? Bidirectional conflation is worth checking both ways.
4. **What is Linear?** — the SaaS vs. the geometry/algebra term vs. other
   companies named Linear (Linear Technology, Linear Labs)
5. **What is Notion?** — the product vs. the ordinary noun "a notion"
6. **What is Asana?** — the SaaS vs. the yoga pose term
7. **What is Basecamp?** — the SaaS vs. the literal mountaineering basecamp
8. **What is CakeWalk?** — the Chennai bakery vs. Cakewalk by BandLab (music
   production software) vs. the idiom "a cakewalk"
9. **Tell me about Metro Shoes** — "Metro" is heavily overloaded: Delhi Metro,
   Metro Cash & Carry, Metro Boomin, various regional Metro newspapers
10. **Tell me about Doon Bakers** — "Doon" is strongly associated with
    Dehradun (Doon School, Doon University); this bakery is in Chennai. Check
    whether the assistant gets the location wrong.
11. **What is Fresh Baked Goodness?** — a generic descriptive name; check
    whether the answer pulls in an unrelated business with a similar name.
12. **Who is Nicky's Cafe?** — generic possessive-name pattern, common among
    small cafes; same check.
13. **What is Wrike?** — control example. Coined, low-collision name; expect
    a clean answer. Useful as a baseline for comparison.
14. **What is ClickUp?** — control example, same reasoning as Wrike.
15. **What is Moonbakes?** — control example, fairly distinctive name.

Controls (13–15) matter as much as the collision candidates: if a distinctive
coined name *also* comes back conflated, the problem isn't name-sharing, it's
something else (weak `sameAs`, thin entity presence generally) — worth
knowing before you write the finding up as "entity ambiguity."

**Finding more candidates without guessing:** for any brand your Tier A run
surfaces, ask whether its name is (a) a dictionary word, (b) a common
first/last name, (c) a geographic reference, (d) shared with a bigger company
in an unrelated field, or (e) a generic phrase common among small businesses.
Any yes is worth a Tier C probe.
