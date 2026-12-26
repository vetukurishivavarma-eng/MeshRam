# MeshRAM private alpha

Use two trusted, single-user computers. Start with the CPU build and 0.5B test model. One coordinator can connect one remote worker in this version. No VPN, account, hosted signaling service or subscription is required. Both owners must be able to exchange files privately and verify each other independently.

**Trust all participants as much as someone running native code on your computer.** Use a dedicated unprivileged OS account or disposable VM without sensitive files. The upstream [llama.cpp security guidance](https://github.com/ggml-org/llama.cpp/blob/master/SECURITY.md) matters even inside an encrypted tunnel. Never forward the MeshRAM, dashboard, inference or RPC ports. Local processes can reach loopback services. Peers handle model weights and intermediate data. Use synthetic prompts only.

## Prepare each computer

Use a fresh checkout of this branch with Python 3.12 and Node 22. Run from the repository root, in a fresh virtual environment. Activate it in each terminal.

```sh
git clone --branch mesh-transport-alpha --single-branch https://github.com/vetukurishivavarma-eng/MeshRam.git
cd MeshRam
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-peer.txt
npm --prefix web ci --ignore-scripts
npm --prefix web run build
```

PowerShell activation is `.venv\Scripts\Activate.ps1`. On the coordinator run `python scripts/setup.py`. On the worker run `python scripts/setup.py --model none`. Fresh downloads check SHA256 against scripts/sha256.json before extraction or model installation. The CPU runtime is llama.cpp b12584 and the test model is Qwen/Qwen2.5-0.5B-Instruct-GGUF Q4_K_M. Existing runtime directories are trusted, so use a clean checkout. Python transitive packages are not hash locked.

## Choose a network path

On a LAN the original coordinator and worker commands still work. For WebRTC, omitting `--ice` uses host candidates only. **For different homes use a reachable STUN server and configure authenticated TURN for fallback.** If neither owner has a reachable host, an additional machine or provider may be necessary. CGNAT, restrictive firewalls, UDP filtering and mobile handoff can still prevent connections. Nothing is provisioned automatically.

For each peer create a private file outside the checkout, e.g. `../ice.json`, with only your approved endpoints. Use separate long random credentials per owner. Restrict the file to the owner (`chmod 600 ../ice.json` on POSIX, private user ACL on Windows).

```json
[
  {"urls":"stun:your-host.example:3478"},
  {"urls":"turn:your-host.example:3478?transport=udp","username":"your-user","credential":"replace-with-your-secret"}
]
```

ICE prefers higher-priority direct pairs and may select a relay. TURN can allocate resources even on a direct connection. To test a relay alone add `--relay-only` on both ends. No automatic ICE restart. Reconnect with new session files if connectivity fails.

For a self-hosted option use a maintained [coturn](https://github.com/coturn/coturn) on an existing reachable host. Example configuration fragments below require real addresses and secrets. Keep the configuration owner-readable. Restrict inbound sources to the participating public addresses where possible. Set firewall egress rules denying local, private, management, link-local and metadata destinations on both IP families. Leave loopback peers disabled. Use a dedicated host with no internal service access. Do not enable anonymous TURN. STUN binding discovers addresses without granting relay permission. Stop the service and rotate credentials after the session.

```ini
listening-ip=REPLACE_WITH_INTERFACE_IP
relay-ip=REPLACE_WITH_INTERFACE_IP
realm=your-host.example
listening-port=3478
min-port=49160
max-port=49179
lt-cred-mech
user=alice:REPLACE_WITH_RANDOM_SECRET
user=bob:REPLACE_WITH_ANOTHER_SECRET
user-quota=2
total-quota=4
max-bps=4000000
bps-capacity=8000000
no-cli
no-multicast-peers
no-tcp-relay
no-tcp
no-tls
no-dtls
```

This example uses UDP for TURN and end-to-end WebRTC DTLS between peers. The operator sees addresses, timing and volume. Permit only UDP 3478 and the specified relay range for this example. Behind a static NAT configure coturn's external IP mapping and forward those UDP ports to the relay host only. Check anonymous allocation fails and quotas hold in an isolated environment before any external use. Do not use the loopback test configuration on a reachable host.

## Start a session

1. On coordinator A run `python -m meshram coordinator --private --no-contribute --max-ram-gb 2`. Keep it running. Open http://127.0.0.1:7860. A still runs embeddings, the output head and the inference server. For a later two-shard experiment omit `--no-contribute` and choose **spread**.
2. In a second A terminal run `python -m meshram peer coordinator --ice ../ice.json --out ../offer.json --incoming ../answer.json`. Send the offer file privately to B. Read A's printed 64-character SHA256 to B over an independent authenticated channel, such as a known voice call. Each file contains ICE credentials and network addresses. Never publish it.
3. On B save the file at the indicated path and run `python -m meshram peer worker --ice ../ice.json --incoming ../offer.json --out ../answer.json`. Enter A's independently verified SHA256. Send the resulting answer file privately to A and verify B's printed SHA256 over the independent channel. A enters that value. Do not derive confirmation from the received file. Abort on any mismatch. Invitations expire in five minutes, answers bind to the exact offer and each run creates fresh DTLS keys. Keep clocks synchronized.
4. Wait for both consoles to report **Connected direct** or **Connected relay**. Remove the session files on both ends. On B in a second terminal run `python -m meshram worker --private --max-ram-gb 2`. Enter the pairing code from A and confirm A's displayed certificate fingerprint by typing it from the trusted screen. B checks the coordinator before submitting the code. A compares the pending worker fingerprint against B's screen before clicking **Approve**. Never approve a name alone. On subsequent runs the saved application credentials are reused inside a newly confirmed WebRTC session.
5. Check B's owner controls at http://127.0.0.1:7870. On A choose the 0.5B model, context 512 and the online worker. Deploy once and try two short prompts. Watch transfer counters, RTT and throughput. A failed deployment can require lower context or a smaller model. Do not increase limits beyond spare resources.
6. Undeploy before closing. Use **Remove** on A to revoke B, then Ctrl+C both peer processes and agents. Stop contributing on B releases the worker until limits are saved or it restarts. For a new session use fresh files. Private state lives under `~/.meshram/private` and includes plaintext bearer credentials, keys, logs and a model cache. Protect it with OS permissions and disk encryption. After revocation retire old state on both machines before transferring ownership. Never share the state directory.

## Bounds and evidence

- WebRTC opens only two fixed routes. B's loopback 17861 reaches A's loopback TLS node server 7861. A's loopback 50052 reaches B's authenticated TLS tunnel 50053. Raw RPC stays on a separate ephemeral loopback port. No general proxy. LAN discovery is disabled in private mode.
- Defaults are 60 minutes and 1024 MiB of combined forwarded payload per peer. Change using `--minutes` and `--limit-mib`. Reaching a limit closes the bridge. These counters exclude protocol overhead, retries and signaling. TURN carries both inbound and outbound traffic. A 250 MB upload can move about 500 MB through a relay before overhead. Mobile data and hosting may cost money. Each connection includes a 4 MiB throughput sample. Deployed shards remain resident across prompts. Reloads may transfer weights again.
- Linux RPC workers enforce address space via RLIMIT_AS, including stacks and libraries. The planner charges 192 MiB for process overhead. Windows uses Job Objects. Coordinator admission counts host buffers and any local shard, then samples RSS. This is not a hard RSS or whole-machine limit. Python, cache, other processes and GPU allocations can exceed estimates. CPU percentage sets threads. Required charging, idle or temperature sensors fail closed. Default temperature protection is best effort. Use `--max-temp 85` to require a reading.
- Test on a disposable Linux host with default ports free and coturn on PATH. Run `python -m pytest -q` after setup. To include real two-process WebRTC and local coturn plus two direct chat requests use `MESH_TEST_PEER=1 MESH_TEST_CHAT=1 python -m pytest -q -s`. Direct tests substitute loopback for interface discovery. Relay tests use a local authenticated server with loopback peers enabled exclusively for the test. No physical two-house, mobile, CGNAT, Windows or 8 GB measurements. No large-model capability claim.

## Before wider distribution

- Verify ordinary home and mobile networks, actual fallback after direct failure, relay abuse controls, bandwidth charges, interrupted loading and revocation with both owners present.
- Review native RPC isolation, process crash cleanup, persistent key storage, upstream security updates and supply-chain locking. Test both OS installers on clean machines. Add automated CI and sign packages before release.
- Choose licensing with the repository owner. Consider MIT for permissive reuse or Apache-2.0 for explicit patent terms. Review dependency and model terms separately. No license or release is added here.
