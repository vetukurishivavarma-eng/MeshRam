"""Validation shared by the private portal and the connection-only agent."""
import re
import time

URLS = frozenset(
    template.replace("standard.", host)
    for host in ("standard.", "global.")
    for template in (
    "turns:standard.relay.metered.ca:443?transport=tcp",
    "turn:standard.relay.metered.ca:443?transport=tcp",
    "turn:standard.relay.metered.ca:443",
    "turn:standard.relay.metered.ca:443?transport=udp",
    "turn:standard.relay.metered.ca:80",
    "turn:standard.relay.metered.ca:80?transport=udp",
    )
)


def valid(data):
    return (type(data) is dict and set(data)=={"urls","username","credential","expires_at"}
            and type(data["urls"]) is str and data["urls"] in URLS
            and type(data["expires_at"]) is int and 200 <= data["expires_at"]-time.time() <= 1800
            and all(type(data[k]) is str and re.fullmatch(r"[!-~]{8,256}",data[k])
                    for k in ("username","credential")))
