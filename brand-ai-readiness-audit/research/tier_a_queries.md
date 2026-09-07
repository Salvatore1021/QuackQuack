# Tier A discovery queries — Method 1, family A

Run each through ChatGPT Search, Perplexity, and Gemini (browsing on), then the
same string through Google. Log results in the table at the bottom of each
section. A row is "done" once you've recorded cited URLs, Google's top 10, and
which ranked-but-uncited sites became your "ignored" pair.

Once a query surfaces a specific brand, branch into family B (narrow factual
question about that brand) and family C (name-collision probe) — see
`tier_b_c_queries.md`.

---

## E-commerce (15)

1. best noise cancelling headphones under 3000 rupees
2. where to buy organic skincare products online in India
3. best budget mechanical keyboard for programmers
4. top rated ergonomic office chairs online India
5. best backpacks for daily commute under 2000 rupees
6. where can I buy sustainable bamboo toothbrushes online
7. best budget smartwatches under 5000 rupees
8. top rated air fryers under 4000 rupees
9. best cotton bedsheets online India
10. where to buy authentic ayurvedic supplements online
11. best kids school bags online India
12. top rated yoga mats for beginners
13. best budget gaming mouse under 1500 rupees
14. where can I buy handmade jewelry online in India
15. best pet food brands for large dogs online

## SaaS (15)

1. best CRM for a small real estate agency
2. cheapest email marketing tool for a solo founder
3. best invoicing software for freelancers
4. top applicant tracking system for startups under 20 employees
5. best scheduling tool for a small salon business
6. cheapest accounting software for a small ecommerce store
7. best customer support helpdesk tool for a two person team
8. top no-code website builder for small businesses
9. best e-signature tool with a free tier
10. cheapest video conferencing tool for remote teams under 10 people
11. best analytics dashboard tool for indie hackers
12. top HR and payroll software for a 15 person startup
13. best note taking app for research teams
14. cheapest inventory management software for a small warehouse
15. best chatbot builder for customer support on a budget

## Local business (15)

1. best dentist for root canal in Bangalore
2. which gyms in Pune have personal training included
3. best salon for bridal makeup in Mumbai
4. top rated plumber for emergency repairs in Hyderabad
5. best yoga studio for beginners in Bangalore
6. which photographers in Delhi specialize in candid wedding shoots
7. best pet grooming service in Chennai
8. top rated math tutor for class 10 in Kolkata
9. best car detailing service in Pune
10. which physiotherapy clinics in Mumbai accept walk-ins
11. best furniture repair and restoration service in Bangalore
12. top rated interior designer for small apartments in Hyderabad
13. best coworking space with meeting rooms in Delhi
14. which driving schools in Chennai offer weekend classes
15. best appliance repair service for washing machines in Bangalore

## Content / blog (15)

1. how to negotiate a salary increase without another job offer
2. best budgeting apps for tracking irregular freelance income
3. how to fix a slow draining bathroom sink
4. what is the best way to learn Python for data analysis
5. how to choose a mattress for back pain
6. what are the tax benefits of investing in ELSS mutual funds in India
7. how to meal prep for a week on a tight budget
8. best beginner strength training routine for someone with no gym experience
9. how to reduce electricity bill in a work from home setup
10. what questions to ask before signing an apartment rental lease
11. how to start freelance graphic design with no portfolio
12. best practices for organizing a small kitchen pantry
13. how to choose between a term insurance and whole life policy
14. what to look for when buying a used car privately
15. how to train a puppy not to bite

---

## The formula, for generating more past 60

```
[qualifier] + [category noun] + [modifier] + [geography if local]
```

- **qualifier**: best / cheapest / top-rated / which / where can I buy
- **category noun**: a product type, a service type, or a software category —
  pick anything not already on this list
- **modifier**: a price cap, an audience size, a feature, or a use case (these
  are what force retrieval instead of a memorized answer — "best CRM" alone
  gets answered from training data; "best CRM for a 5-person real estate
  agency under $30/month" forces the assistant to go look something up)
- **geography**: only for local business — swap the city each time so you're
  not re-testing the same regional index

Swap one slot at a time to generate a new query without repeating a topic:
same category, new modifier; same modifier, new category; same everything,
new city.

## Log table (copy per query)

Don't fill this table in inline in this file — it's the template. Actual
filled rows go in `research/tier_a_log.csv` (one row per query per assistant,
same six columns, `;`-joined URL lists). Keeping the log as a CSV rather than
a growing markdown table is what makes it possible to later query it (e.g.
"which domains get ignored most often") the same way `measurements.csv` and
`triage_results.csv` already do.

| query | assistant | cited URLs | google top-10 | ignored (ranked, not cited) | notes |
|---|---|---|---|---|---|
