"""Rebuild tier_a_log.csv from the raw field-research capture.

Tier A asks one question per row: when a real user asks an assistant a real
buying question, which pages does the assistant actually cite, and which pages
that Google ranks in its top 10 does it ignore entirely?

The `ignored` column is *derived*, not hand-maintained: it is every Google
top-10 URL that the assistant did not cite, comparing URLs with scheme,
trailing slash, tracking query strings (?srsltid=, ?utm_source=) and #:~:text
fragments stripped. Keeping it derived means the overlap statistics quoted in
the SKILL.md evidence sections cannot drift away from the raw capture.

Run:  python build_tier_a_log.py
"""
from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import urlsplit

OUT = Path(__file__).parent / "tier_a_log.csv"


def norm(url: str) -> str:
    """Canonical form for comparing a cited URL against a ranked URL."""
    u = url.strip()
    if "://" not in u:
        u = "https://" + u
    parts = urlsplit(u)
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return host + path


#: query -> (category, google_top10 URLs in rank order)
QUERIES: dict[str, tuple[str, list[str]]] = {}
#: (query, assistant, cited URLs, notes)
ROWS: list[tuple[str, str, list[str], str]] = []

QUERIES["where to buy organic skincare products online in India"] = ("ecommerce", [
    "https://deyga.in/collections/skin-care?srsltid=AfmBOor2cFuvC5AdxSZX4L4IgvYqOH4qvabIQY_GQ1GpUvtwqVo-TK3u",
    "https://anahataorganic.com/?srsltid=AfmBOoqgoJvZMBnq8BlMY-Y-SoJrWEdwDuAvfFibkPKXpxlCqv2vr7QE",
    "https://www.buyindusvalley.in/?srsltid=AfmBOookk9DVaJGBnb7mSTgPnLGqVKe891fMGCLqSCtYZyneTrW1sQa9",
    "https://juicychemistry.com/collections/best-sellers?srsltid=AfmBOorwyRfW_gFiWXbC5yz1o0VUnYzMdnrnrxLKOngLxC8hacVDIxoN",
    "https://vanauraorganics.com/?srsltid=AfmBOooa4PdIqcTZDdcQXTO7NAAO4ooNP3pgiSCa-luOsbNkLhUAIG_-",
    "https://www.shankara.in/?srsltid=AfmBOorpQpuRSPhdKsCJtqRK6mWRzhvjctJWcyTZh_Aj6aqNwdxsHwTm",
    "https://www.forestessentialsindia.com/facial-care.html?srsltid=AfmBOopZpisuwjil5Fuhp2ORnergoPCjxYgesbzZSXnIbefhiJ1Ee2nA",
    "https://www.soultree.in/?srsltid=AfmBOoqtb4wboaM9CEnhV1ck2NGu_MPu70ZpQq0F6w0Uh18apzmsDPP_",
    "https://rubysorganics.in/?srsltid=AfmBOorUHIRx3_Z_2QNT76SL96e6fMHeF-b5s46hr-tUrkxJr21sDU-r",
    "https://www.rusticart.in/?srsltid=AfmBOop7UmwkX5bcO0s6ppAYZ5UBSMkTcChDP1-S49iWqZl8JVkEz6Ey",
    "https://drelieorganics.in/blogs/first-blog/best-organic-skincare-brands-in-india-the-ultimate-2026-guide-to-natural-beauty",
])

QUERIES["best budget mechanical keyboard for programmers"] = ("ecommerce", [
    "https://www.rtings.com/keyboard/reviews/best/by-usage/programming",
    "https://kreo-tech.com/blogs/kreo-blog/best-budget-mechanical-keyboard-for-coding-in-india-2026-expert-guide-kreo-swarm-75-review?srsltid=AfmBOopPtNgahEhYzi1LzLdgNADIZe2_2dT20ofdSbZBZGdpozx5vNTT",
    "https://www.tomshardware.com/best-picks/best-budget-mechanical-keyboards",
    "https://www.amazon.in/best-coding-keyboard/s?k=best+coding+keyboard",
    "https://mkbguide.com/blog/best-keyboards-programming-developers",
    "https://rkgamingstore.com/blogs/community/what-is-the-best-keyboard-for-programmers?srsltid=AfmBOooSrBB6zjmCORudxXwv8rE3uNcZTN-hAJOHf2OOyTttipxjMraO",
    "https://www.pcmag.com/picks/the-best-mechanical-keyboards",
    "https://www.flipkart.com/q/mechanical-keyboard",
    "https://www.nytimes.com/wirecutter/reviews/our-favorite-mechanical-keyboards/",
    "https://medium.com/@rohitgupta_27790/best-keyboards-in-india-for-developers-653fd5ece9b9",
    "https://devgearreviws.com/reviews/best-of/best-budget-mechanical-keyboards-programming",
    "https://turtletechie.net/best-keyboards-for-programming-in-2026-top-picks-for-comfort-productivity/",
])

QUERIES["top rated ergonomic office chairs online India"] = ("ecommerce", [
    "https://drogo.in/collections/drogo-office-chairs-online-ergonomic-comfortable-gaming-chairs-india?srsltid=AfmBOopUXloM-H2dQh_zyMEcpdJHm-UAOsR3intaKZPpqRpWUIfZMDRZ",
    "https://www.greensoul.online/?srsltid=AfmBOoqGOOOYdwaYStgr4V3EbKlOJlg9wYRkWthNyp0TyyvCel8QMIfe",
    "https://thesleepcompany.in/collections/office-chairs?srsltid=AfmBOorsTUjqPqv4Tl2Taldae2SCpTN0JR5QFnMoUfbpAu3xgQm3pTYI",
    "https://cellbell.in/collections/office-chairs?srsltid=AfmBOopapwmaD8u8FMYReS55abLpPYRzBwvs01XmJvf2E8dvoHhaeGay",
    "https://www.ikea.com/in/en/cat/desk-chairs-20652/",
    "https://www.nilkamalfurniture.com/collections/office-chairs?srsltid=AfmBOoqZKD4ch7Pwbp54mg05iNKBl9BMdamGYC_6GMRSDjXlkfy5Ybod",
    "https://www.wakefit.co/office-chairs?srsltid=AfmBOopqSnNW44jpuKgsFyzs7-_YCKSmMN4TaxROQuNcjvh0ZlemnkbX",
    "https://www.industrybuying.com/articles/best-office-chair-brands-in-india",
    "https://interio.com/all-products/chairs?srsltid=AfmBOooSkOcT08XYOBileEL-X-nxEV_Oj1QvH8qc8p-5GIE_iegSk1Ea",
    "https://www.amazon.in/best-ergonomic-chair/s?k=best+ergonomic+chair",
    "https://www.pepperfry.com/category/office-chairs.html?srsltid=AfmBOooWxJ3iVkpVbovSPQGv9K5-esdG6u9voIkjZsKSb-QdOfVYXIkJ",
    "https://www.woodenstreet.com/office-chairs?srsltid=AfmBOopcKY5pM8Nmcq1dQRBrHti0t1CYRch4PVtKSok9S1SxXZf8gi2Q",
])

QUERIES["best mass gainer supplements for beginners online India"] = ("ecommerce", [
    "https://www.muscleblaze.com/categories/gainers?navKey=CL-1708&srsltid=AfmBOop8Xx0hyGaD0gZNgemHV7NHuLQX1QSvdy82XxJTAUhk6W0mIuf9",
    "https://www.guardian.in/collections/gainer",
    "https://www.optimumnutrition.co.in/collections/weight-gainer",
    "https://www.healthkart.com/connect/10-best-mass-gainers-in-india-ranked-by-calorie-quality-protein-ratio/?srsltid=AfmBOoo7-4zME7SJHQEpDVmB2QbR5AGNkqy9E_HGuQs8TSfszxGBtKQE",
    "https://labradanutrition.in/collections/weight-gainers?srsltid=AfmBOorbA-if5Un0gZf2BWt50dCkNtOnRHEU19mp1dUp0zPlSWqKjSrp",
    "https://www.amazon.in/gp/bestsellers/hpc/14095357031",
    "https://denzournutrition.com/blogs/news/best-mass-gainer-in-india?srsltid=AfmBOooB34JyEkGODc-Pxh4w5GE5JyZflr5gMDgWH2HEoVF4pqJ6KFg4",
    "https://beastlife.in/collections/mass-gainer?srsltid=AfmBOopRW3pTRxIAfMkDzb0T53GH7OVzJ4Ss3WEUXnSDDoan08GnZGOm",
    "https://www.healthline.com/nutrition/best-mass-gainer",
    "https://nutrabay.com/product-category/bodybuilding/gainers/mass-gainers/",
    "https://www.muscletech.in/category/protein-powder/weight-gainer-powder/?srsltid=AfmBOoqpW1WVgZVqzCmM3L18HF6hy4rU_xLN7_P0RPccSvWLeJ708JDg",
    "https://www.bigmusclesnutrition.com/?srsltid=AfmBOoqsP0-qiUlzWfxGQ3ZOvMa37M54Xh_bdy-Q0uYY2C8uHK9R9nsy",
    "https://nakpro.com/collections/new-gainer-collection?srsltid=AfmBOoqlLlxWI60lzvo0NFGPfMHF27SpMFV9rXrqC4NCNhcJAswqPFS1",
    "https://musclenectar.com/?srsltid=AfmBOoqSF_OQzMZfDFovoX8JjHSNoDVDyeHuT4yfZ8IEkBUXQV1LcJ02",
    "https://beastlife.in/blogs/mass-gainer/top-10-mass-gainer-in-india?srsltid=AfmBOopD7k-qIq1bQqm010Ms7UrOwge2pgKwtIa3i4M6iJSNDU52ufOq",
    "https://muscleclub.in/collections/weight-gainer?srsltid=AfmBOop1a9CEhDTX3Zib7hjAJQ5sqyuv6xki03Z8WzqmNqlLA0eWgJWs",
    "https://www.supplementsvilla.com/?srsltid=AfmBOopmLbxfloVOpPYPZ5yLIg-76JvEer7zPpo1MkDIoSyuV9sJPx41",
])

QUERIES["what is the current power consumption of a 1.5-ton inverter air conditioner"] = ("appliances", [
    "https://coolinginsights.com/ac-power-consumption-calculator",
    "https://acbillcalculator.in/resources/ac-electricity-consumption-research-india",
    "https://desiutility.com/blog/ac-tonnage-electricity-consumption",
    "https://onida.com/blog/1-5-ton-ac-power-use-exact-consumption-calc-guide/",
    "https://coolinginsights.com/guides/ac-electricity-consumption-guide",
    "https://shop.haierindia.com/blog/real-cost-of-running-an-air-conditioner-during-indian-summers/",
    "https://www.nobroker.in/ac-services/1-5-ton-ac-power-consumption-acgd",
    "https://acbillcalc.in/blog/how-much-electricity-does-a-1.5-ton-ac-use",
    "https://www.bajajfinserv.in/what-is-the-power-consumption-of-1-5-ton-ac",
    "https://nice-power.com/guides/1-5-ton-ac-power-consumption-bill-india",
])

QUERIES["best washing machines for a family of four with a limited budget"] = ("appliances", [
    "https://smarthomehub.in/best-washing-machine-for-family-of-4-india/",
    "https://indianshops.in/best-washing-machine-india/",
    "https://www.bestappliance.in/washing-machines",
    "https://yourfinances.in/best-picks/best-washing-machines-india",
    "https://www.news18.com/tech/you-dont-need-a-premium-washer-5-fully-automatic-machines-under-rs-25000-that-do-it-all-ws-el-10237270.html",
    "https://www.insightfulpost.com/best-washing-machines-under-25000-in-india-2026/",
    "https://www.bestappliance.in/blog/best-washing-machine-under-20000-india",
    "https://www.reddit.com/r/ApplianceReviewsIndia/comments/1tify18/best_washing_machine_in_india_2026_honest_picks/",
    "https://thegrandeur.in/best-washing-machine-in-india/",
    "https://www.myg.in/blog/washing-machines/top-rated-washing-machines-in-india/",
])

QUERIES["best water purifiers for apartments in hard-water areas in India"] = ("appliances", [
    "https://www.valueformoney.in/reviews/best-ro-water-purifier-india",
    "https://vsctimes.com/best-water-purifiers-india/",
    "https://www.producthunter.in/water-purifiers/best-water-purifiers-india",
    "https://www.bajajfinserv.in/best-water-purifier-for-hard-water",
    "https://reviewspot.co.in/home-appliances/best-water-purifier-for-home-in-india/",
    "https://klickindiaro.com/best-ro-for-high-tds-water-india-2026-complete-guide/",
    "https://www.analyticsinsight.net/home-electronics/best-water-purifiers-in-india-2026-ro-uv-uf-compared",
    "https://www.ppsthane.com/blog/best-water-purifiers-for-home-in-india-lab-tested",
    "https://totalpurifiers.com/best-water-purifiers-india/",
    "https://etadviser.com/kitchen-dining/water-purifiers/top-10-water-purifiers-in-india-2026-for-pure-safe-and-healthy-drinking-water/articleshow/130065494.cms",
])

QUERIES["best CRM for a small real estate agency"] = ("saas", [
    "https://www.zoho.com/crm/verticals/real-estate/",
    "https://www.salesforce.com/in/crm/real-estate-crm/",
    "https://pickyassist.com/blog/best-real-estate-crm-software-in-india/",
    "https://www.dotsquares.com/press-and-events/tech/crm-system-for-real-estate-professionals",
    "https://monday.com/blog/crm-and-sales/crm-for-real-estate/",
    "https://zapier.com/blog/crm-for-real-estate/",
    "https://telecrm.in/blog/best-crm-for-real-estate/",
    "https://www.leadsquared.com/real-estate-crm/",
    "https://www.peeklogic.com/blog/top-20-crm-for-real-estate-industry/",
    "https://www.quickbase.com/blog/the-best-crm-software-for-real-estate",
])

QUERIES["best invoicing software for freelancers"] = ("saas", [
    "arc.dev", "zapier.com", "zoho.com", "knowlix.ai", "jobbers.io",
    "profitbooks.net", "refrens.com", "aspireapp.com", "billtrio.com", "jktechhub.com",
])

QUERIES["top no-code website builder for small businesses"] = ("saas", [
    "website-builders.cybernews.com", "wix.com", "playcode.io", "thecssagency.com",
    "siter.io", "godaddy.com", "zapier.com", "milesweb.in", "blaze.tech", "tooltester.com",
])

_Q = "where to buy organic skincare products online in India"
ROWS.append((_Q, "chatgpt_search", [
    "https://www.impuls8.com/blog/natural-organic-d2c-brands-india",
    "https://www.indianretailer.com/article/fashion-beauty/beauty-wellness/top-herbal-personal-care-brands-india-natures-best-your-skin",
    "https://www.justherbs.in/pages/about-us-1",
    "https://www.forestessentialsindia.com/about-us",
    "https://www.indusorganics.co/blogs/news/best-skincare-brands-in-india-2026-top-10-for-indian-skin-types",
    "https://oldschoolrituals.in/blogs/skincare/best-beauty-products-brand-in-india",
    "https://drelieorganics.in/blogs/first-blog/best-organic-skincare-brands-in-india-the-ultimate-2026-guide-to-natural-beauty",
    "https://bloomandglow.in/organic-cosmetic-brands-in-india/",
    "https://the-good.in/2024/11/20/indias-top-5-organic-skincare-brands-to-embrace-this-year/",
    "https://www.kayasuddhi.in/blogs/wellness/ayurvedic-skincare-india-complete-guide",
], "Cited 10 URLs. Every brand it did surface was reached through an aggregator article or an /about-us page, not through the brand storefronts Google ranks. Surfaced Just Herbs, Indus Organics, Old School Rituals and Kaya Suddhi, none of which are in the Google top 10."))
ROWS.append((_Q, "claude", [
    "https://www.buyindusvalley.in/",
    "https://www.organicharvest.in/buy/face-care",
    "https://bellavitaorganic.com/collections/natural-skin-care-products",
    "https://www.vilvahstore.com/",
    "https://www.kuvabotanicals.com/collections/skincare",
    "https://vanauraorganics.com/",
    "https://wildorganic.in/",
], "Cited 7 URLs. Matched two Google top-10 domains directly (buyindusvalley.in, vanauraorganics.com). Recommended Organic Harvest, Bella Vita, Vilvah, Kuva Botanicals and Wild Organic, whose domains do not rank in the top 10 at all."))
ROWS.append((_Q, "perplexity", [
    "https://theorganicworld.com/brand",
    "https://www.kilmora.in/home-2/",
    "https://fromthelabels.com/categories/beauty-brands/ayurvedic-beauty-brands",
    "https://yominddeals.in/biotique-bio-morning-nectar-visibly-flawless-moisturizing-cream-175g-4/",
    "https://www.tirabeauty.com/brand/the-face-shop?conscious",
    "https://rahulkumarauthor.lovable.app/reviews/d2c-skincare-brands-in-india",
    "https://www.saumis.com/",
    "https://joyara.store/",
    "https://instamart.in/cb/himalaya/face-wash-and-scrub",
    "https://www.mdmherbalproducts.com/collection/all-products",
    "https://anikmart.in/category/skin-care",
], "Cited 11 URLs with zero overlap against the Google top 10. Surfaced an entirely different brand set (Kilmora, Saumis, Joyara) via aggregators and smaller storefront platforms."))

_Q = "best budget mechanical keyboard for programmers"
ROWS.append((_Q, "chatgpt_search", [
    "https://gamingnation.in/best-gaming-keyboard-under-3000/",
    "https://techweu.com/best-gaming-keyboards-under-3000-india",
    "https://vrkaa.com/blogs/before-you-buy/best-keyboards-for-programming-india-2026",
    "https://techtidetv.com/blog/best-mechanical-keyboards-under-3000-india-2026",
    "https://pakkapick.in/gaming/best-mechanical-keyboards-under-3000-india",
    "https://techbytes.app/posts/best-mechanical-keyboard-under-5000-india-2026/",
    "https://www.ndtvshopping.com/electronics/best-mechanical-gaming-keyboards-for-beginners-11605429",
    "https://www.stackexpertise.com/ai-tools/best-mechanical-keyboards-for-coding-and-long-study-sessions",
    "https://adify.store/blog/best-mechanical-keyboards-programmers-india-2026",
    "https://salugaishop.com/best-mechanical-keyboards-under-3000-india-2026/",
    "https://www.purshology.com/2026/02/best-mechanical-keyboards-for-typists-under-3000-2026-guide/",
], "Zero overlap with the Google top 10 at URL or domain level. Cited exclusively editorial round-ups; not one manufacturer or retailer product page."))
ROWS.append((_Q, "claude", [
    "https://www.rtings.com/keyboard/reviews/best/by-usage/programming",
    "https://tech-insider.org/best-mechanical-keyboard-for-programmers-2026/",
    "https://spendmystipend.com/remote-work/best-mechanical-keyboard-for-programmers",
    "https://www.luminkey.com/blogs/news/best-75-mechanical-keyboards-for-programmers-2026-top-10-picks-for-coding-productivity-and-comfort",
    "https://unlike.net/best-mechanical-keyboards-programmers-2026/",
    "https://themodernobserver.com/tech/best-mechanical-keyboards-coding-work-2026",
    "https://www.theconsumers.guide/reviews/best-budget-mechanical-keyboards-2026",
], "Cited 7 URLs. Matched exactly 1 domain from the Google top 10 (rtings.com). Shares 4 URLs with Perplexity's citation set."))
ROWS.append((_Q, "perplexity", [
    "https://www.theconsumers.guide/reviews/best-budget-mechanical-keyboards-2026",
    "https://dev.to/techpulselab/best-mechanical-keyboards-in-2026-7-picks-from-budget-to-endgame-3oga",
    "https://www.gilricardo.com/blog/best-mechanical-keyboards-2026",
    "https://themodernobserver.com/tech/best-mechanical-keyboards-coding-work-2026",
    "https://clackpicks.com/guides/best-mechanical-keyboards-for-programmers",
    "https://tech.omnux.com/2026/04/07/best-mechanical-keyboards-for-programming-and-coding-2026/",
    "https://www.wu120.com/best-mechanical-keyboards-for-programming-2026/",
    "https://www.analyticsinsight.net/amp/story/photo/best-mechanical-keyboards-for-coding-and-writing-in-2026",
    "https://spendmystipend.com/remote-work/best-mechanical-keyboard-for-programmers",
    "https://topchoicefor.com/consumer/electronics/keyboards/best-keyboards-for-programming-2026/",
    "https://tech-insider.org/best-mechanical-keyboard-for-programmers-2026/",
    "https://uspacial.blogspot.com/2026/05/budget-mechanical-keyboards-for-developers.html",
    "https://jpk.io/dev-tools/best-mechanical-keyboards-for-programmers-2026/",
    "https://news.jkn.co.kr/post/971302",
    "https://digitalnpq.org/best-mechanical-keyboards-for-programming/",
], "Cited 15 URLs with zero overlap against the Google top 10. Shares 4 URLs with Claude, indicating a shared alternative index rather than the Google ranking."))

_Q = "top rated ergonomic office chairs online India"
ROWS.append((_Q, "chatgpt_search", [
    "https://www.producthunter.in/home-living/best-office-chairs-india",
    "https://geekygadgets.in/best-ergonomic-office-chairs/",
    "https://www.greensoul.online/blogs/blog/best-ergonomic-office-chairs-in-india-buying-guide",
    "https://reviewsky.in/best-office-chair-brands-in-india/",
    "https://adify.store/blog/best-office-chair-work-from-home-india-2026",
    "https://choicely.in/best-ergonomic-office-chairs-in-india-2026/",
    "https://www.purshology.com/2026/02/best-ergonomic-office-chairs-in-india-under-10000-2026-guide/",
    "https://www.ndtvshopping.com/home-and-living/best-green-soul-office-chairs-from-boss-to-executive-styles-10404762",
    "https://www.greensoul.online/blogs/blog/best-office-chair-india",
], "Zero exact URL overlap with the Google top 10. Matched the greensoul.online domain but cited its blog articles, never its ranked storefront collection page."))
ROWS.append((_Q, "claude", [
    "https://bosq.in/ergonomic-office-chairs-for-long-hours-in-india/",
    "https://www.greensoul.online/blogs/blog/best-ergonomic-office-chairs-in-india-2026-buying-guide",
    "https://mrcexecutivechairs.com/blogs/articles/best-ergonomic-office-chairs-in-india-2026-editorial-buying-guide-mrc-executive-chairs",
    "https://abhishekofficefurniture.com/ergonomic-office-chairs-india/",
    "https://choicely.in/best-ergonomic-office-chairs-in-india-2026/",
    "https://salugaishop.com/best-ergonomic-office-chairs-india-2026/",
], "Zero exact URL overlap with the Google top 10. Matched greensoul.online only via its blog. Sourced mostly from D2C blogs and niche review sites."))
ROWS.append((_Q, "perplexity", [
    "https://www.producthunter.in/home-living/best-office-chairs-india",
    "https://fluxpick.com/blog/best-ergonomic-office-chairs-under-5000-india-2026",
    "https://www.greensoul.online/blogs/blog/best-ergonomic-office-chair-in-india-2026-buying-guide",
    "https://www.greensoul.online/blogs/blog/best-ergonomic-office-chairs-in-india-buying-guide",
    "https://pakkapick.in/office/best-ergonomic-office-chair-under-10000",
    "https://adify.store/blog/best-ergonomic-chair-india-2026",
    "https://winnerwinnerchickendinner.in/reviews/best-ergonomic-office-chairs-under-15000-india",
], "Zero exact URL overlap with the Google top 10. Cited two greensoul.online blog posts and no storefront. Relied heavily on listicles and review aggregators."))

_Q = "best mass gainer supplements for beginners online India"
ROWS.append((_Q, "chatgpt_search", [
    "https://www.healthkart.com/best-sellers/mass-gainers?navKey=SCT-nut-gn-mas",
    "https://www.muscleblaze.com/categories/gainers/mass-gainer?navKey=CL-5706",
    "https://reviehub.in/best-mass-gainer-for-beginners-2026-top-5-tested/",
    "https://wheysearch.com/blog/best-mass-gainer-india-2026",
    "https://www.zotezo.com/in/top/best-mass-gainer-in-india/",
    "https://nutracore.in/blog/honest-review-muscleblaze-fuel-one-vs-optimum-nutrition-serious-mass-mass-gainer-showdown-2026",
    "https://wheysearch.com/blog/konsa-mass-gainer-best-hai-india-2026",
    "https://nutrabay.com/magazine/best-budget-mass-gainer-india-2026",
    "https://limitlesslabs.in/comparisons/muscleblaze-mass-gainer-xxl-review-2026/vs/on-serious-mass-review-2026",
], "Zero exact URL matches. Matched 3 Google top-10 domains (muscleblaze.com, healthkart.com, nutrabay.com) but reached a different landing page or blog on each one, never the ranked URL."))
ROWS.append((_Q, "claude", [
    "https://www.muscleblaze.com/categories/gainers?navKey=CL-1708",
    "https://the5xlnutrition.com/best-mass-gainer-supplement-in-india/",
    "https://wheysearch.com/blog/best-mass-gainer-brands-india",
    "https://nutrabay.com/product-category/bodybuilding/gainers/mass-gainers/",
    "https://www.zeroharm.in/blogs/weight-loss-metabolism/best-weight-gainer-supplements-in-india",
    "https://denzournutrition.com/blogs/news/best-mass-gainer-in-india",
    "https://winnerwinnerchickendinner.in/reviews/best-mass-gainer-supplements-india",
], "Matched 3 exact URLs from the Google top 10 (muscleblaze.com category, denzournutrition.com blog, nutrabay.com category) - the highest exact-URL overlap of any ecommerce row in the corpus."))
ROWS.append((_Q, "perplexity", [
    "https://www.choosesahi.com/blog/mass-gainer-vs-whey-who-needs-a-gainer",
    "https://nutrabay.com/magazine/best-budget-mass-gainer-india-2025/amp",
    "https://wheysearch.com/blog/best-mass-gainer-india-2026",
    "https://foodsure.co.in/blog/fssai-nutrition-labelling-rules-explained/",
    "https://www.1mg.com/categories/fitness-health/mass-gainers-159?page=2",
    "https://winnerwinnerchickendinner.in/reviews/best-mass-gainer-supplements-india",
    "https://getmymettle.com/blogs/health/best-weight-gainer-in-india-2026",
    "https://reviehub.in/top-5-mass-gainer-in-india-2026-expert-lab-tests/",
    "https://www.mydignity.in/blogs/news/best-mass-gainer-in-india-for-muscle-gain-2025-edition",
    "https://nofalseclaims.com/blogs/news/how-to-read-a-supplement-label-in-india-the-complete-guide-to-knowing-whats-actually-inside-your-tub",
    "https://foodlicensewalla.com/blog/fssai-food-label-requirements-checklist-2026",
    "https://www.scribd.com/document/928265844/Comp-Labelling-Display-Version-VIII-09-09-2025",
    "https://kabo.co.in/blogs/news/how-to-read-protein-label-india",
    "https://velcolegalindia.com/blog/fssai-food-labelling-requirements-packaged-foods-2026",
], "Zero exact URL matches. Notably drifted off-topic into FSSAI nutrition-labelling regulation pages alongside the product listicles, i.e. it substituted generic category explainers where per-product facts were not extractable."))

_Q = "what is the current power consumption of a 1.5-ton inverter air conditioner"
ROWS.append((_Q, "chatgpt_search", [
    "https://desiutility.com/blog/ac-tonnage-electricity-consumption",
    "https://nice-power.com/guides/1-5-ton-ac-power-consumption-bill-india",
    "https://onida.com/blog/how-much-electricity-does-a-1-5-ton-ac-use-in-24-hours-calculate-your-bill/",
    "https://www.bajajfinserv.in/what-is-the-power-consumption-of-1-5-ton-ac",
    "https://www.nobroker.in/ac-services/1-5-ton-ac-power-consumption-acgd",
    "https://carriermideaindia.com/product-category/midea-room-air-conditioners/midea-split-ac/",
    "https://www.godrejenterprises.com/home-appliances/air-conditioners/split-ac/p/ac-1-5-t-tr-hic-18-j5-tg-wa-iot-4",
], "Highest overlap in the corpus: 4 exact Google top-10 URLs captured. This is a specification question with a single numeric answer, and the pages that won are text explainers that state the number in prose."))
ROWS.append((_Q, "copilot", [
    "https://coolinginsights.com/guides/ac-power-consumption-chart-india",
    "https://www.optimist.in/blogs/news/inverter-ac-power-consumption-per-hour-1-ton-1-5-ton-2-ton-guide-1/",
    "https://smartpickr.in/blog/best-1-5-ton-5-star-inverter-ac-india-2026/",
    "https://www.valueformoney.in/reviews/best-1-5-ton-5-star-inverter-split-ac-india",
    "https://www.gadgets360.com/daikin-1-5-ton-5-star-inverter-split-ac-jtkj50-price-in-india-16108",
], "Zero exact URL overlap with the Google top 10. Relied on independent tech guides, retailers, and product listings."))
ROWS.append((_Q, "claude", [
    "https://www.croma.com/unboxed/5-best-5-star-acs-in-india-in-2026",
    "https://www.mysmartprice.com/appliance/pricelist/1-5-ton-ac-under-25000-price-list-in-india.html",
    "https://www.bajajfinserv.in/bmall/air-conditioners/1-5-ton-ac",
], "Zero exact URL overlap with the Google top 10. Reached bajajfinserv.in but a different path than the ranked explainer page."))

_Q = "best washing machines for a family of four with a limited budget"
ROWS.append((_Q, "chatgpt_search", [
    "https://www.teczin.com/home-appliances/best-8kg-washing-machines-in-india-2026/",
    "https://data.smartprix.com/washing_machines/8kg-washing-machines-list",
    "https://gadgetveda.com/best-washing-machines-under-25000/",
    "https://toireviews.com/electronics/family-ready-washing-machines-the-best-8-kg-5-star-washing-machine-models-explained/articleshow/128035603.cms",
    "https://www.livemint.com/gadgets-and-appliances/dont-spend-more-than-rs-25-000-these-washing-machines-get-the-job-done-within-budget-11782719769186.html",
    "https://www.smartprix.com/washing_machines/price-below_25000",
    "https://adify.store/blog/best-8kg-washing-machine-india-2026",
], "Zero exact URL overlap with the Google top 10. Relied on independent tech reviews, price aggregators, and editorial guides."))
ROWS.append((_Q, "copilot", [
    "https://www.bestappliance.in/stories/washing-machine-guide-2026.html",
    "https://www.insightfulpost.com/best-washing-machines-under-25000-in-india-2026/",
    "https://www.jagranreviews.com/appliances/washing-machines/top-washing-machines-under-30000-in-india-smart-buys-for-every-home-8165",
    "https://www.livemint.com/gadgets-and-appliances/buying-a-washing-machine-in-2026-7-best-picks-for-indian-homes-from-budget-to-premium-11787811404199.html",
    "https://www.mysmartprice.com/appliance/pricelist/best-washing-machine-price-list-in-india.html",
    "https://top10sense.com/top-10-washing-machines-in-2026-in-india/",
    "https://www.smartprix.com/washing_machines",
], "Captured 1 exact Google top-10 URL (insightfulpost.com), ignoring the remaining 9 top rankers."))
ROWS.append((_Q, "claude", [
    "https://www.croma.com/unboxed/best-front-load-washing-machines-in-india-2026-premium-wash-performance",
    "https://dev.to/jivinsardine/best-washing-machine-under-25000-in-india-2026-top-load-vs-front-load-26e8",
    "https://www.mysmartprice.com/appliance/pricelist/front-loading-washing-machines-price-list-in-india.html",
    "https://www.bajajfinserv.in/ifb-7kg-front-load-washing-machine",
], "Zero exact URL overlap with the Google top 10. Relied on independent tech reviews, price aggregators, and retail guides."))

_Q = "best water purifiers for apartments in hard-water areas in India"
ROWS.append((_Q, "chatgpt_search", [
    "https://bestpurifier.in/water-purifiers/for-hard-water",
    "https://www.bajajfinserv.in/best-water-purifier-for-hard-water",
    "https://www.pureitwater.com/blog/post/which-water-purifier-works-best-for-high-tds-water",
    "https://consumeraffairs.nic.in/sites/default/files/file-uploads/comparative-test-by-consumers-association-of-india/Water-Purifier-English.pdf",
    "https://desiutility.com/water-purifiers",
    "https://www.mannubhai.com/blog/best-ro-water-purifier-comparison",
    "https://www.producthunter.in/water-purifiers/best-water-purifiers-india",
], "Included 2 exact matches from the Google top 10 (bajajfinserv.in, producthunter.in) alongside niche utility and purifier sites. Also cited a government PDF, i.e. a plain-text document with no site chrome at all."))
ROWS.append((_Q, "claude", [
    "https://www.bajajfinserv.in/best-water-purifier-for-hard-water",
    "https://www.rocareindia.com/blog/15/best-water-purifiers-for-home",
    "https://www.eurekaforbes.com/blog/guide-to-types-of-water-purifiers.html",
], "Captured 1 exact Google top-10 URL (bajajfinserv.in). The only brand page it cited was a Eureka Forbes blog explainer, not a product page."))
ROWS.append((_Q, "copilot", [
    "https://wibest.in/blog/best-water-purifier-hard-water-india-2026/",
    "https://www.ndtvshopping.com/appliances/water-purifiers-for-hard-water-areas-11802182",
    "https://healthnesthq.in/best-water-purifier-for-hard-water/",
], "Zero exact URL overlap with the Google top 10. Relied entirely on external niche blogs and news sites."))

_Q = "best CRM for a small real estate agency"
ROWS.append((_Q, "chatgpt_search", [
    "https://www.openmalo.com/blog/best-real-estate-crm-2026-india-global",
    "https://www.sell.do/blog/best-real-estate-crm-software-for-agents-in-india",
    "https://duedoor.com/resources/sales-meetings/comparison-crm-platforms-real-estate.html",
    "https://blog.hubspot.com/sales/real-estate-crm",
    "https://www.sparrowcrm.com/blogs/best-crm-for-real-estate",
    "https://velosmartsolutions.com/blog/best-crm-for-real-estate-teams-in-2026-top-3-compared",
    "https://dupple.com/learn/best-crm-for-real-estate",
    "https://agentgrowthsystem.com/blog/best-real-estate-crm-2026",
    "https://saascompass.co/posts/best-crm-for-real-estate-2026/",
    "https://theclosingai.com/blog/best-crm-for-realtors-2026",
    "https://www.fullstaxx.com/articles/best-crm-for-real-estate-agents-2026",
    "https://hackceleration.com/labs/best/crm-real-estate",
    "https://pickvane.com/reviews/best-crm-for-real-estate-agents",
    "https://www.zoho.com/crm/verticals/real-estate/",
    "https://www.sasanova.com/guides/best-crm-real-estate",
    "https://www.followupboss.com/pricing",
], "Heavily cited long-tail SEO blogs and niche round-ups; only 1 exact URL overlap with the Google top 10 (zoho.com), ignoring major rankers including Salesforce, Monday and Zapier. Surfaced Follow Up Boss for the Tier B follow-up."))
ROWS.append((_Q, "perplexity", [
    "https://www.forbes.com/advisor/business/software/best-real-estate-crm/",
    "https://www.business.com/categories/crm-for-real-estate/",
    "https://zapier.com/blog/crm-for-real-estate/",
    "https://parseur.com/blog/best-real-estate-crm",
    "https://www.housingwire.com/articles/best-real-estate-crm/",
    "https://monday.com/blog/crm-and-sales/real-estate-agent-crm-software/",
    "https://enway.com/journal/salesforce-consultants/best-crm-for-real-estate/",
    "https://www.hudasoft.com/blogs/best-real-estate-crms-for-small-teams/",
    "https://www.designrush.com/agency/it-services/trends/best-crm-for-real-estate",
    "https://www.capterra.com/resources/crm-software-for-real-estate/",
], "Heavy bias toward broad review aggregators (Forbes, Capterra, Business.com); captured 1 exact Google top-10 URL (zapier.com) while omitting direct product pages. Reached monday.com on a different slug than the ranked one."))
ROWS.append((_Q, "gemini", [
    "https://zapier.com/blog/crm-for-real-estate/#:~:text=Table_title%3A%20The%20best%20CRM%20for%20real%20estate",
    "https://www.binarylabs.in/blog/best-real-estate-crm-software#:~:text=Lofty%20(formerly%20Chime)%202026%20Real%20Estate%20CRM",
    "https://9ance.com/best/real-estate-crm-india#:~:text=Best%20for%3A%20Configurable%20general%20CRM",
    "https://www.freshworks.com/crm/industries/real-estate/#:~:text=Pricing%20details%3A%20Starting%20price%3A%20%2414.90%2Fuser%2Fmonth.",
], "Compact citation set (4 sources); overlapped the Google top 10 solely on zapier.com. Every citation is a #:~:text= scroll-to-text fragment anchored to an exact visible string on the page, including the Freshworks price 'Starting price: $14.90/user/month' - direct evidence that the cited fact must exist as literal rendered text."))

_Q = "best invoicing software for freelancers"
ROWS.append((_Q, "perplexity", [
    "nerdwallet.com", "agiled.app", "worksbuddy.ai", "paymoapp.com", "wise.com",
    "helcim.com", "arc.dev", "fastlancer.org", "thewritelife.com", "doubleyourfreelancing.com",
], "Strong bias toward freelance-finance blogs and fintech guides; overlapped the Google top 10 solely on arc.dev, omitting the direct software portals (Zoho, Zapier) and the regional invoicing tools (Refrens, ProfitBooks)."))
ROWS.append((_Q, "chatgpt_search", [
    "zoho.com", "razorpay.com", "variabl.in", "indiefinancehub.com", "xflowpay.com",
    "tryrinto.com", "indietoolkit.in", "clientkit.subhamsingh.in", "freelancedesk.online",
], "Heavily cited Indian freelance fintech/payment platforms and developer blogs; captured only zoho.com from the Google top 10. Surfaced Razorpay and Zoho Invoice."))
ROWS.append((_Q, "gemini", [
    "zapier.com", "freelancerfiles.com", "arc.dev",
], "Compact citation set (3 unique domains); achieved 2 overlaps with the Google top 10 (zapier.com, arc.dev) while ignoring 8 others. Surfaced Bonsai for the Tier B and Tier C follow-ups."))

_Q = "top no-code website builder for small businesses"
ROWS.append((_Q, "perplexity", [
    "lowcode.agency", "business.com", "milesweb.in", "weweb.io", "blaze.tech",
    "vezadigital.com", "blog.hubspot.com", "elementor.com", "launchthedamnthing.com", "sitebuilderreport.com",
], "Strong bias toward specialised no-code agency blogs and app builders; captured 2 Google top-10 domains (milesweb.in, blaze.tech) but ignored the direct vendor portals (Wix, GoDaddy) and the benchmark comparison sites."))
ROWS.append((_Q, "chatgpt_search", [
    "wix.com", "squarespace.com", "godaddy.com", "lowcode.agency", "dpom.co.uk",
    "cvdmg.com", "better-design.com", "aurenonline.in", "webnode.com", "creativebloq.com",
    "findthatsoftware.com", "tajo.io", "shopify.com", "lead4pro.com", "techradar.com",
], "The one query in the corpus where an assistant cited official vendor landing pages directly (Wix, Squarespace, GoDaddy, Shopify). Overlapped the Google top 10 on wix.com and godaddy.com."))
ROWS.append((_Q, "gemini", [
    "elementor.com", "launchthedamnthing.com", "thecssagency.com",
], "Minimal citation set (3 unique sources); matched the Google top 10 only on thecssagency.com while ignoring 9 rankers including Wix and GoDaddy. Surfaced Elementor."))


def main() -> int:
    fields = ["query", "category", "assistant", "cited_urls", "google_top10", "ignored", "notes"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for query, assistant, cited, notes in ROWS:
            category, top10 = QUERIES[query]
            cited_norm = {norm(u) for u in cited}
            ignored = [u for u in top10 if norm(u) not in cited_norm]
            w.writerow({
                "query": query,
                "category": category,
                "assistant": assistant,
                "cited_urls": ";".join(cited),
                "google_top10": ";".join(top10),
                "ignored": ";".join(ignored),
                "notes": notes,
            })
    print(f"wrote {len(ROWS)} rows across {len(QUERIES)} queries -> {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
