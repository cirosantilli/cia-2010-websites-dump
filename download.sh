#!/usr/bin/env bash
../cirosantilli.github.io/bin/wayback-machine-download \
  --download-external-assets ../cia-2010-websites-dump-external \
  --from 2003 \
  --skip-file skip.json \
  --to 2013 \
  --tor 100 \
  ../media/cia-2010-covert-communication-websites/hits.json \
  "$@" \
;
