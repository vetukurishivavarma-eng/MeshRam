# Private invitations

Start with [the two-laptop walkthrough](START-HERE.txt). For a Git checkout build the dashboard first with `npm --prefix web ci --ignore-scripts` then `npm --prefix web run build`. The ZIP already includes it. The existing LAN commands and manual file exchange in PRIVATE-ALPHA.md still work separately.

## No server

Leave the room origin blank on both laptops. Send the long invitation and the reply via private messaging. Invitations contain sensitive connection details and the session key. Only share them with the intended laptop owner. Verify both session IDs on an independent trusted call. Without a server, a copied invitation can be pasted again within five minutes, but it cannot recreate a closed peer's ephemeral DTLS keys. Each response binds to the original offer. Restart both launchers if interrupted.

## Optional short invites

The small FastAPI service handles encrypted signaling only. Each laptop knows the trusted origin independently. The creator supplies a private server credential. Each invitation carries a random single-use guest token and a Fernet key which stays out of the service. A guest claims the offer once and receives a one-time reply credential. The creator polls with a separate token and consumes the reply once. Both users still compare 128-bit SHA256 prefixes of the complete descriptions and verify the application fingerprints. No port on the laptops needs forwarding. WebRTC data, pairing and inference bypass the signaling service.

Run one instance and one process. Set MESH_ROOM_KEY through a secret manager to a random URL-safe value of at least 32 characters. Keep it out of source control and never give it to invitees. Install requirements.txt and run locally with:

```sh
python -m uvicorn meshram.rooms:app --host 127.0.0.1 --port 8819 --no-access-log --limit-concurrency 32
```

Only use http://127.0.0.1:8819 for local testing. For an authorized HTTPS deployment such as a Render web service use a Python 3.12 environment, build with `pip install -r requirements.txt`, configure the secret, set health path /health and run:

```sh
python -m uvicorn meshram.rooms:app --host 0.0.0.0 --port "$PORT" --no-access-log --limit-concurrency 32
```

Only expose this signaling application. Protect the endpoint with HTTPS, request size limits, network access controls and edge rate limits. Disable body and authorization logging. Operators can observe metadata, delay traffic or deny service. The process limits signaling to 12 concurrent rooms, 600 attempts per minute globally, 96,000 bytes per message and five minutes of validity. Expired entries are discarded on the next authenticated-format request. Restarts invalidate pending rooms. No always-on service is provisioned. TURN, if needed, is a separate operator-managed service.

## Limits

One guest per coordinator. CPU only by default. Worker RAM selection sets an RPC budget, not total laptop usage. Coordinator budget is 2 GiB with no local RPC shard. Both owners must trust the native runtime and each other. Use a dedicated low-privilege account. Temporary state may survive an abrupt crash. Do not use sensitive prompts. Hosting, TURN traffic and mobile data may cost money. Real mobile NAT and Windows installs still need physical testing.
