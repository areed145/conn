#!/bin/sh
# What Conn's Cloudflare Tunnel may reach: Conn's port on the network they share, name lookups and the internet. Never the
# other pieces on this host, the house network or Tailscale (but for name lookups, on port 53), whatever a route in Cloudflare says. The tunnel runs in this
# container's network without the right to change it (docker-compose.lake.yml).
set -eu
iptables -P OUTPUT DROP    # first, so nothing gets out while the rest is set
iptables -F OUTPUT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A OUTPUT -p udp --dport 53 -j ACCEPT
iptables -A OUTPUT -p tcp --dport 53 -j ACCEPT
for net in $(ip -4 -o route show scope link | cut -d' ' -f1); do
  iptables -A OUTPUT -d "$net" -p tcp --dport "${CONN_PORT:-8110}" -j ACCEPT
done
for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16; do
  iptables -A OUTPUT -d "$net" -j REJECT
done
iptables -A OUTPUT -j ACCEPT
touch /tmp/up
exec sleep infinity
