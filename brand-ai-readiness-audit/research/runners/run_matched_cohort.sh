#!/usr/bin/env bash
# Matched-cohort run: Indian D2C skincare/wellness brand storefronts, all from
# the SAME Tier A query ("where to buy organic skincare products online in
# India"), split by whether an assistant actually cited them.
#
# This is the balanced version of the first validation sweep, which compared 5
# small ignored sites against 2 enterprise cited sites and could not separate
# "cited" from "well-resourced". Here both arms are the same kind of company in
# the same market answering the same query, so company size is held constant.
#
# Arms are unambiguous: every IGNORED domain was cited by NO assistant, and
# every CITED domain appears in no assistant's ignored list. buyindusvalley.in
# and vanauraorganics.com are deliberately excluded - Claude cited them while
# ChatGPT and Perplexity did not, so they belong to neither arm.
#
# Known asymmetry, stated rather than hidden: the ignored arm is drawn from
# Google's top 10 for the query and the cited arm largely is not. That is not a
# flaw in the sampling, it IS the phenomenon (findings.md, Finding 1) - but it
# means this compares "brands assistants surface" against "brands Google
# surfaces", not two random samples of the same population.
#
# Run from the marketplace root:  bash run_matched_cohort.sh
set -u
OUT=out/cohort
mkdir -p "$OUT"

run () {
  local arm="$1" name="$2" url="$3"
  printf '>>> [%s] %-20s %s\n' "$arm" "$name" "$url"
  python skills/audit-orchestrator/scripts/run.py "$url" \
      --max-pages 15 --total-seconds 150 --out "$OUT/${arm}__${name}.json" \
    || printf '    (exit %s)\n' "$?"
}

# -- CITED arm: brand storefronts an assistant actually cited ---------------
run cited justherbs         https://www.justherbs.in
run cited organicharvest    https://www.organicharvest.in
run cited bellavitaorganic  https://bellavitaorganic.com
run cited vilvahstore       https://www.vilvahstore.com
run cited wildorganic       https://wildorganic.in
run cited kuvabotanicals    https://www.kuvabotanicals.com
run cited theorganicworld   https://theorganicworld.com

# -- IGNORED arm: brand storefronts Google ranked and no assistant cited ----
run ignored deyga           https://deyga.in
run ignored anahataorganic  https://anahataorganic.com
run ignored juicychemistry  https://juicychemistry.com
run ignored shankara        https://www.shankara.in
run ignored rusticart       https://www.rusticart.in
run ignored soultree        https://www.soultree.in
run ignored rubysorganics   https://rubysorganics.in

echo
echo "Done. Reports in $OUT/"
