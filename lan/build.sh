#!/bin/bash
set -eu
cd "$(dirname "$0")"
: "${TOOLS:?Android build-tools directory}" "${ANDROID_JAR:?API 35 android.jar}" "${ECJ:?Eclipse compiler jar}"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
mkdir "$out/classes"
java -jar "$ECJ" -proc:none -1.8 -classpath "$ANDROID_JAR" -d "$out/classes" Main.java Worker.java Digits.java
"$TOOLS/d8" --min-api 29 --lib "$ANDROID_JAR" --output "$out" "$out"/classes/dev/meshram/lan/*.class
"$TOOLS/aapt" package -f -M AndroidManifest.xml -I "$ANDROID_JAR" -F "$out/base.apk"
(cd "$out"; "$TOOLS/aapt" add base.apk classes.dex)
"$TOOLS/zipalign" -f 4 "$out/base.apk" "$out/aligned.apk"
export KEY_PASS=$(openssl rand -hex 20)
keytool -genkeypair -storepass:env KEY_PASS -keypass:env KEY_PASS -keystore "$out/test.p12" -alias local -keyalg RSA -keysize 3072 -validity 3650 -dname "CN=MeshRAM LAN disposable test"
"$TOOLS/apksigner" sign --ks "$out/test.p12" --ks-pass env:KEY_PASS --v4-signing-enabled false --out MeshRAM-Offload.apk "$out/aligned.apk"
"$TOOLS/apksigner" verify --verbose --print-certs MeshRAM-Offload.apk
