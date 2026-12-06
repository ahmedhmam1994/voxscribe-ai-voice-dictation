#!/bin/sh
# Rebuilds src/main/jniLibs/*/libvoxmem.so from voxmem.c with the NDK's clang.
# Prebuilt and checked in because ndk-build cannot cope with the spaces in this
# project's path. Run from this folder after changing voxmem.c.
set -e
NDK="${ANDROID_NDK:-$LOCALAPPDATA/Android/Sdk/ndk/28.2.13676358}"
BIN="$NDK/toolchains/llvm/prebuilt/windows-x86_64/bin"
for pair in "arm64-v8a aarch64-linux-android26" "x86_64 x86_64-linux-android26"; do
  set -- $pair
  mkdir -p "../jniLibs/$1"
  "$BIN/clang" --target="$2" -shared -fPIC -O2 -Wl,-z,max-page-size=16384 -s \
    -o "../jniLibs/$1/libvoxmem.so" voxmem.c
done
