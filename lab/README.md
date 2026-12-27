# MeshRAM v0.3 · Cloud memory and responsiveness experiment

This is an offline Linux benchmark after explicit setup. There is no Android or Windows v0.3 release. The v0.2 physical test measured a separate synthetic layer. Its three observed application round trips (43.64, 41.57, 30.48 ms) include computation. The 38 ms artificial delay below is a sensitivity test, not a network calibration.

[DistAI](https://github.com/alex8819/DistAi) and [PhoneBorg](https://github.com/dzaczek/phoneborg) already describe distributed inference. Here the question is whether reducing the coordinator's memory footprint can justify slower decoding while preserving output during temporary pressure. There is no novelty or superiority claim.

## Reproduce on an isolated Linux cloud machine

Use Python 3.12 with at least 2 GiB available system memory and sufficient container headroom. Allow several GB disk for packages and independent validation. Do not use the low-memory laptop. From the repository root or the root of the lab archive, use a new virtual environment. All benchmark modes use the local verified files only. Running fetch explicitly consents to a single model download.

```sh
python -m venv .lab
. .lab/bin/activate
python -m pip install -r lab/requirements.txt
python lab/fetch.py --download-272MB /tmp/mesh-model
python lab/bench.py /tmp/mesh-model local
python lab/suite.py /tmp/mesh-model /tmp/mesh-results.json
```

Optional independent validation in a separate environment with the same NumPy version, CPU PyTorch 2.7.1+cpu, Transformers 4.52.4, huggingface-hub 0.32.4, tokenizers 0.21.4 and safetensors 0.5.3:

```sh
python -m pip install torch==2.7.1+cpu --index-url https://download.pytorch.org/whl/cpu
python -m pip install numpy==2.3.5 transformers==4.52.4 huggingface-hub==0.32.4 tokenizers==0.21.4 safetensors==0.5.3
python lab/reference.py /tmp/mesh-model
```

[SmolLM2-135M base](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/blob/93efa2f097d58c2a74874c7e644dbc9b0cee75a2/README.md) lists Apache-2.0. The checkpoint is pinned by revision and SHA256 in model.py. Weights are excluded from the archive. The initial exploratory France prompt yielded a repetitive answer, preserved in exploratory.json. After trying several short prompts we selected “Once upon a time,” for timing. This tiny sample cannot establish general quality. reference.json records an independent no-cache Transformers greedy run. The timed decoder uses fixed IDs, all 30 layers, grouped query attention, RoPE, RMSNorm, SwiGLU and tied embeddings, expanding BF16 to FP32. It loads only assigned tensors. BLAS uses one thread. No remote code is loaded.

## Protocol and safeguards

Each fresh process runs five prompt tokens and sixteen greedy outputs, requiring twenty forward steps. Local uses all layers. Split keeps embeddings, layers 0–9, final norm and tied vocabulary projection on the coordinator. A child process holds layers 10–29. Each step transmits one 576-element FP32 vector in each direction through a private inherited socket pair with ephemeral pinned TLS 1.3. No network listener, remote API, model transfer, commands or arbitrary prompts. Reported payload excludes local startup and test telemetry. TLS counts include handshake and encrypted records, excluding shutdown. No physical LAN packets were measured.

- local and split have no injected delay. delay adds 19 ms in each direction at every step. static and guard add that same delay and two synthetic 300 ms caution signals at coordinator step 6 and worker step 12. Static records simulated warnings and continues. All modes enforce real available-memory floors. The synthetic warnings are flags, not induced exhaustion or physical temperature.
- Coordinator/worker real pause thresholds are 1,280/768 MiB available. Recovery requires a 128 MiB margin for two consecutive observations at 50 ms intervals. Critical levels below 768/512 MiB stop immediately. Both processes sample the same cloud system. RSS is sampled at boundaries, not a hard cap. Device-specific limits and real phone telemetry remain future work.
- During a pause the process retains its weights and bounded 20-step KV slab (307,200 coordinator and 614,400 worker bytes), position and at most one in-flight activation per direction. Decoding waits synchronously. A persistent pause beyond two seconds aborts, as do disconnect and session deadlines. Interrupted runs return only committed token IDs marked stopped. No automatic reconnection, replay or fallback allocation. An interrupted session needs a clean restart. Active caution does not evict memory.
- Each normal mode runs three times in different orders, with independent processes. TTFT starts after load and includes prompt processing. Decode speed uses 15 subsequent intervals including pauses. Every ID must agree with the reference. A concurrent coordinator thread samples excess wait over a requested 10 ms as a scheduling proxy. That is not a Windows UI measurement. The lab has no real phone thermal sensor, battery input, foreground desktop workload or constrained-memory device.

## Observed cloud results

Medians over three fresh runs per row. RSS columns are per-process sampled peaks in MiB. Gap is the median of the maximum inter-token gap per run. See results.json for raw values.

| Mode | Coordinator | Worker | TTFT ms | Tokens/s | Gap ms | Probe p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Local | 548.99 | — | 263.87 | 16.433 | 74.36 | 0.916 |
| Split | 283.48 | 307.69 | 289.26 | 15.746 | 89.55 | 0.371 |
| Split + 38 ms | 283.49 | 307.68 | 464.61 | 9.312 | 162.35 | 0.543 |
| Static under simulated warnings | 283.39 | 307.69 | 473.78 | 10.352 | 104.75 | 0.322 |
| Guard under simulated warnings | 283.49 | 307.68 | 447.43 | 6.465 | 456.93 | 0.358 |

All 15 complete runs matched all 16 independent reference IDs. Split exchanged 92,160 application bytes (96,352–96,355 TLS bytes). Median coordinator RSS decreased by 265.50 MiB, around 48%. Adding worker memory exceeds the original single-process footprint. No extra OS RAM is created.

Each guarded run resumed twice after 352–360 ms with a single weight load per process. Static crossed 6–8 simulated caution boundaries per run across both processes. Guard crossed zero and incurred longer gaps. Disconnect stopped after five committed outputs. Persistent and critical pressure each stopped after two. All partial prefixes matched. Guarded throughput was about 38% below the static warning case. The probe does not show a clear improvement over static placement. Three short runs are insufficient for a desktop responsiveness claim.

Recommendation: keep local execution when it fits comfortably. Consider splitting for coordinator memory headroom, with a stated latency cost. Before a phone build, measure real RAM and thermal margins for a smaller quantized worker, verify equivalent output and run a controlled A/B test of a foreground task on the actual laptop. The observed 308 MiB child RSS is a Linux process measurement, not a safe Android allocation target.
