#!/usr/bin/env bash
# Replication cohort #2: EDITORIAL / review sites, cited vs ignored.
#
# Tests one pre-registered hypothesis from findings.md Finding 10:
#   content_end_orphaning fires more often on ignored sites than cited ones.
#   Cohort #1 (brand storefronts): 7/7 ignored vs 2/5 cited, Fisher p = 0.046.
#
# Cohort #1 held site type constant at "brand storefront". This one holds it
# constant at "product review / buying-guide publisher" instead, so the result
# is an independent replication in a different stratum rather than more of the
# same. If the effect holds in both, it is unlikely to be a template artefact
# (blogs ship related-posts modules, storefronts do not).
#
# Every domain: unambiguous arm (cited by >=1 assistant and ignored by none, or
# ranked by Google and cited by none), access-layer clean per
# research/access_screen.csv, and not previously audited.
#
# Known imperfection, stated rather than hidden: the cited arm skews to
# keyboard/chair queries and the ignored arm to appliance queries, because that
# is how the corpus fell out. Site TYPE is matched; query CATEGORY is not.
#
# Run from the marketplace root:  bash run_cohort_editorial.sh
set -u
OUT=out/cohort2
mkdir -p "$OUT"

run () {
  local arm="$1" name="$2" url="$3"
  printf '>>> [%s] %-22s %s\n' "$arm" "$name" "$url"
  python skills/audit-orchestrator/scripts/run.py "$url" \
      --max-pages 15 --total-seconds 150 --out "$OUT/${arm}__${name}.json" \
    || printf '    (exit %s)\n' "$?"
}

# -- CITED editorial ---------------------------------------------------------
run cited clackpicks        https://clackpicks.com
run cited reviehub          https://reviehub.in
run cited pakkapick         https://pakkapick.in
run cited geekygadgets      https://geekygadgets.in
run cited gamingnation      https://gamingnation.in
run cited bosq              https://bosq.in
run cited choicely          https://choicely.in
run cited fluxpick          https://fluxpick.com
run cited mrcexecutive      https://mrcexecutivechairs.com
run cited nutracore         https://nutracore.in

# -- IGNORED editorial -------------------------------------------------------
run ignored mkbguide        https://mkbguide.com
run ignored devgearreviws   https://devgearreviws.com
run ignored turtletechie    https://turtletechie.net
run ignored thegrandeur     https://thegrandeur.in
run ignored vsctimes        https://vsctimes.com
run ignored smarthomehub    https://smarthomehub.in
run ignored reviewspot      https://reviewspot.co.in
run ignored yourfinances    https://yourfinances.in
run ignored klickindiaro    https://klickindiaro.com
run ignored indianshops     https://indianshops.in

echo
echo "Done. Reports in $OUT/"
