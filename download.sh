#!/usr/bin/env bash
../cirosantilli.github.io/bin/wayback-machine-download \
  --download-external-assets ../cia-2010-websites-dump-external \
  --config config.json \
  --add-domain globalemergenceadvisors.com \
  --add-domain geo-strat.com \
  --tor 100 \
  ../media/cia-2010-covert-communication-websites/hits.json \
  "$@" \
;
