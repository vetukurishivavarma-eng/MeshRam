# MeshRAM Story 0.4 · First physical test

This is a single 16-token SmolLM2-135M benchmark over private Wi-Fi. The fixed prompt is “Once upon a time,”. Each token is computed from the two model parts. Windows compares each greedy ID against the v0.3 independent reference, aborting on mismatch. It does not add Windows RAM. No Render, TURN, background service, automatic model fetch, public listener or arbitrary prompt is involved.

## Prepare

Use Android 10 or newer on a 64-bit ARM phone and Windows x64 with official 64-bit Python 3.12, pip and the py launcher. Keep v0.2 installed if desired. Use trusted private Wi-Fi, no VPN route, correct clocks, client isolation off and addresses with matching first three IPv4 numbers. Never open router ports, disable security controls or ignore security warnings.

Choose to download only the two files for each device. Allow about 600 MiB free storage per device before downloading, preferably 1 GiB. On Windows use Get-FileHash on each file to check SHA256 against the table. You can also verify phone files on a trusted computer before transferring them. Leave filenames unchanged.

| Device | Filename | Bytes | SHA256 |
| --- | --- | ---: | --- |
| Android | MeshRAM-Story.apk | 24,913 | ad33d807e8a8bbf9fcd175698af879a8cc835ee179ad3264fb48fa35227772db |
| Android | Story-Phone.bin | 141,615,364 | e460054a0cdd6993f132b1b37abf33a3ba7130c16e9547d092904a28944a699f |
| Windows | MeshRAM-Story.cmd | 23,118,464 | 63140c7201dd847755d14410a2c0d345607bdedd93bde8a62d9900ff41bf388d |
| Windows | Story-Windows.bin | 129,572,792 | 50ef91f60bc950e7ac8d7a7671f9a755dd9629a407ce76158193d1ada0a21fc4 |

## Run once

1. Install the private test APK only if permitted. Keep Play Protect active and revoke temporary install-source permission. Open MeshRAM Story, tap **Import Story-Phone.bin**, select the local phone file and wait for **Model verified**. The app makes one hash-checked private copy. No broad storage permission, ADB or debugging needed. Charge to at least 25%, start cool, and have at least 1,200 MiB available phone RAM.
2. On Windows put Story-Windows.bin in the same local folder as MeshRAM-Story.cmd. Have at least 1,100 MiB RAM available and 512 MiB free temporary storage. Run ipconfig and find the Wi-Fi adapter's IPv4 address. Open the CMD as a normal user, type SETUP, then enter the laptop IP. Five hash-checked wheels including NumPy install offline in a temporary folder. If prompted, allow only trusted private-network Python access.
3. Within 120 seconds enter the same laptop IP on the phone and tap **Connect for this task**. Compare all 16 groups of the fresh certificate fingerprint and tap **Allow once** only if identical. Check the phone address and request on the laptop. Within 40 seconds type the phone’s six digits into the laptop. Keep the app in front and the screen awake.
4. Expect 20 exchanges (5 prompt positions plus 15 more positions) and **VERIFIED 16/16 tokens**. Record the final timing and memory lines. The continuation ends after 16 tokens, even mid-sentence. No output is guaranteed across hardware. On mismatch or safety stop keep the error, without pairing codes or IPs. Relaunch the CMD for every attempt. Do not lower safety thresholds.
5. To stop, leave the phone screen, tap Stop, or press Ctrl+C in Windows. Use Delete private model copy or uninstall the app, then remove downloaded files and any unused firewall exception. Forced termination can leave temporary MeshRAM-LAN-* directories in the Windows temporary folder.

## What runs

[Hugging Face SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/blob/93efa2f097d58c2a74874c7e644dbc9b0cee75a2/README.md) is labeled Apache 2.0. Both data files carry attribution, modification notice and full license at the end. Original BF16 values are preserved. Windows holds the tied embeddings, layers 0–9, output norm and tokenizer. The phone maps 141,603,840 bytes read-only for layers 10–29. The Java worker has no native model library. File mapping does not guarantee physical residency. The 20-position worker KV array payload is 614,400 bytes. The reference is only used to check computed IDs. The printed text is decoded from the supplied tokenizer.

Pairing uses one TLS 1.3 connection to the Windows private address on TCP 48572, with a fresh manually checked certificate and one phone code. Fixed frames exchange 576 FP32 values each way, timing, Java heap and available memory. Application totals are 46,082 bytes sent by Windows and 46,568 received, excluding TLS and link overhead. The elapsed first-token time excludes shard setup. The listener accepts one connection, so an unwanted local connection can consume the attempt. Use only trusted peers and networks.

Both sides have 165-second session timers. The phone checks Wi-Fi, battery, heat and memory throughout. It requires 32 MiB Java heap headroom and native heap use at most 192 MiB. Moderate thermal pressure or low headroom at step boundaries allows up to three seconds of recovery while retaining KV state. Severe heat, Android low-memory status, or free memory below max(896 MiB, Android threshold plus 256 MiB) aborts. Windows pauses below 896 MiB free, seeks 960 MiB for recovery, and aborts below 768 MiB or above 448 MiB coordinator working set. Samples are not hard OS limits. Runtime management controls actual unmapping after exit.

## Evidence and limits

The desktop JVM and Python coordinator passed the normal and delayed paths, with exact agreement on all 16 IDs. The harness also checked simulated pressure refusal, disconnect, wrong file, wrong code and mismatched fingerprint. The separately extracted CMD payload ran its coordinator CLI on Linux with a loopback-only fixture. Windows wheels were resolved by hash in dry-run mode. The Android build-tools signature verifier confirmed APK v3 signing for API 29+. These are cloud tests. Physical Android UI, file picker, sensors, ARM performance, Windows CMD execution, firewall, numeric parity and real LAN throughput are unverified. No speedup claim.

## Reproduction for developers

From lan/ in a cloud checkout, use Python 3.12, NumPy 2.3.5 and cryptography. Use JDK 21, Eclipse ECJ 3.40.0 and Android SDK platform 35 revision 2 plus build-tools 35.0.0. Set absolute paths ECJ to the compiler jar, TOOLS to the build-tools directory and ANDROID_JAR to platform android.jar. Rebuilding signs with a new disposable key so the APK hash will differ. No signing key is in source.

```sh
python ../lab/fetch.py --download-272MB /tmp/story-source
mkdir /tmp/story-model /tmp/story-wheels
python shards.py /tmp/story-source /tmp/story-model
python -m pip download -r windows.lock --platform win_amd64 --python-version 3.12 --only-binary=:all: --require-hashes -d /tmp/story-wheels
bash build.sh
python package_cmd.py /tmp/story-wheels
OPENBLAS_NUM_THREADS=1 python smoke.py /tmp/story-model
OPENBLAS_NUM_THREADS=1 python package_smoke.py /tmp/story-model
```
