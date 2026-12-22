"""Team peers of a hub's wg0.conf (MAIR-1408)."""

import re


def wireguard_team_peers(conf):
    """[{name, public_key, wg_ip}] of the `# team:` peers written by templates/wg0.conf.j2.

    Refused when a team block cannot be read: dropping it would silently cut that person off.
    """
    peers = []
    for block in re.split(r"(?m)^# team: ", conf)[1:]:
        name = block.split("\n", 1)[0].strip()
        key = re.search(r"(?m)^PublicKey = (\S+)$", block)
        address = re.search(r"(?m)^AllowedIPs = (\S+)/32$", block)
        if not (name and key and address):
            raise ValueError(f"cannot read the team peer {name!r} of wg0.conf")
        peers.append({"name": name, "public_key": key[1], "wg_ip": address[1]})
    return peers


class FilterModule:
    def filters(self):
        return {"wireguard_team_peers": wireguard_team_peers}
