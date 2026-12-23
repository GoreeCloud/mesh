# NetBird deployment templates

NetBird is a third-party, self-hosted VPN. These templates and scripts set up a **new, empty** NetBird server behind an existing Caddy proxy, and enroll one server as a VPN peer. They do not import accounts, keys or data from an earlier installation.

This directory holds no secrets and no record of a live network. Keep addresses, device names, access rules and recovery steps in private operator notes.

## Files
- `bootstrap-fresh.py` creates new keys, a hashed owner password and empty data folders. It refuses to reuse an existing folder.
- `docker-compose.yml` runs the NetBird server and dashboard.
- `docker-compose.peer.yml` and `enroll-vps-peer.sh` enroll the first peer with a one-time setup key.
- `docker-compose.peer.enrolled.yml` runs that peer afterwards, without the setup key.
- `Caddyfile.example` and `dashboard.env.example` are examples to adapt.

Container images are pinned by digest. Check for a supported release before using them for a new installation.

## Set up a new server
Install the pinned dependency in a virtual environment, then choose a folder that does not exist yet:

```sh
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r requirements-bootstrap.txt
python3 bootstrap-fresh.py --directory "$HOME/NEW_FOLDER" \
  --owner-email 'ADMIN_EMAIL' --trusted-proxy-ip 'CADDY_CONTAINER_IP'
```

Copy `docker-compose.yml` into the new folder, check it with `docker compose config --quiet`, then start it. Read the first password in a private terminal and sign in. Then change the password, confirm the new one works, and delete the first-password file.

## Enroll a peer
Create a one-time setup key in the dashboard and run `enroll-vps-peer.sh` in a private terminal. When the peer is connected, switch to `docker-compose.peer.enrolled.yml`, delete the key file and revoke the key in the dashboard.

Allow only the access each device needs, and turn off the default rule that lets every peer reach every other peer. The Caddy address filter alone is not an access policy.

## Tests
```sh
python3 -m unittest discover -v -s deploy/netbird -p 'test_*.py'
```

The tests check the templates offline. They do not contact NetBird or start containers.
