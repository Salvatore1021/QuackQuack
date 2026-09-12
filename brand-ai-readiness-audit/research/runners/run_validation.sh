#!/usr/bin/env bash
# Validation sweep: audits a fixed set of sites drawn from the `ignored` column
# of research/tier_a_log.csv, plus cited controls. Writes one JSON per site to
# out/validation/. Run from the marketplace root:  bash run_validation.sh
set -u
OUT=out/validation
mkdir -p "$OUT"

run () {  # run <name> <url> [max_pages] [seconds]
  local name="$1" url="$2" pages="${3:-15}" secs="${4:-150}"
  printf '>>> %-22s %s\n' "$name" "$url"
  python skills/audit-orchestrator/scripts/run.py "$url" \
      --max-pages "$pages" --total-seconds "$secs" --out "$OUT/$name.json" \
    || printf '    (exit %s)\n' "$?"
}

# -- Tier 1: should trip the access-layer checks ---------------------------
run amazon-in         https://www.amazon.in                8  120
run reddit            https://www.reddit.com               8  120
run totalpurifiers    https://totalpurifiers.com          15  150
run capterra          https://www.capterra.com             8  120

# -- Tier 2: ignored, but access-clean (tests content discrimination) ------
run rubysorganics     https://rubysorganics.in            15  150
run soultree          https://www.soultree.in              15  150
run telecrm           https://telecrm.in                   15  150
run refrens           https://refrens.com                  15  150
run thesleepcompany   https://thesleepcompany.in           15  150

# -- Tier 3: cited controls (reports should look comparable to Tier 2) -----
run zapier            https://zapier.com                   15  150
run hubspot-blog      https://blog.hubspot.com             15  150

echo
echo "Done. Reports in $OUT/"
