#!/usr/bin/env bash
# Behind Cloudflare, every visit reaches nginx from a Cloudflare address.
# This writes the list of Cloudflare's addresses for nginx, so nginx (and the
# portal's audit log) sees each visitor's own address instead.
#   sudo bash deploy/cloudflare-realip.sh && sudo nginx -t && sudo systemctl reload nginx
# Run it again now and then (Cloudflare's list changes rarely).
set -euo pipefail
out=/etc/nginx/conf.d/cloudflare-realip.conf
tmp=$(mktemp)
{
  echo "# Cloudflare's addresses, from https://www.cloudflare.com/ips/ — $(date -u +%F)"
  for v in 4 6; do
    curl -fsS "https://www.cloudflare.com/ips-v$v" | while read -r net; do
      [ -n "$net" ] && echo "set_real_ip_from $net;"
    done
  done
  echo "real_ip_header CF-Connecting-IP;"
} > "$tmp"
# a list that came back empty would leave nginx trusting no one: keep the old one
if [ "$(grep -c set_real_ip_from "$tmp")" -lt 10 ]; then
  echo "Could not fetch Cloudflare's addresses; nothing changed." >&2
  rm -f "$tmp"; exit 1
fi
install -m 644 "$tmp" "$out"; rm -f "$tmp"
echo "Wrote $out ($(grep -c set_real_ip_from "$out") ranges)."
