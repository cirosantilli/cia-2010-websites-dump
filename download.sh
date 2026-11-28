#!/usr/bin/env bash
../cirosantilli.github.io/bin/wayback-machine-download \
  --config config.json \
  --add-domain globalemergenceadvisors.com \
  --add-domain geo-strat.com \
  --add-domain newel-adserver.com \
  --add-domain neweladserver1.com \
  --http-cooldown-seconds 15 \
  ../media/cia-2010-covert-communication-websites/hits.json \
  "$@" \
;
