#!/usr/bin/env bash
# Hide the public addresses of a terraform output (MAIR-708): the logs, comments and summaries of
# this repository are public. Private, documentation and loopback ranges stay, and so do ports,
# prefixes and versions of the provider (four numbers never appear there).
#   terraform plan 2>&1 | scripts/mask-addresses.sh
set -euo pipefail
exec sed -u -E \
  -e 's/(^|[^0-9.])(10|127|0)\.([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3})/\1\2\x01\3/g' \
  -e 's/(^|[^0-9.])(192)\.(168\.[0-9]{1,3}\.[0-9]{1,3})/\1\2\x01\3/g' \
  -e 's/(^|[^0-9.])(172)\.((1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3})/\1\2\x01\3/g' \
  -e 's/(^|[^0-9.])[0-9]{1,3}(\.[0-9]{1,3}){3}($|[^0-9.])/\1<public address>\3/g' \
  -e 's/(^|[^0-9.])[0-9]{1,3}(\.[0-9]{1,3}){3}($|[^0-9.])/\1<public address>\3/g' \
  -e 's/(^|[^0-9a-fA-F:])[23][0-9a-fA-F]{3}:[0-9a-fA-F:]*:[0-9a-fA-F:]*/\1<public address>/g' \
  -e 's/([0-9])\x01([0-9])/\1.\2/g'
