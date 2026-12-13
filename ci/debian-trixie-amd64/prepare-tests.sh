#!/usr/bin/env bash
# Runs offline as gpbuild after native source packaging. Test tools are
# private to this build, with no system install or loader path overrides.
set -euo pipefail
test "$(id -u)" -ne 0
root=/build/test-tools
mkdir "$root" /build/test-bin
case "$1" in
  native|patched) ;;
  baseline)
    # Use the same test timing in both phases. No product changes on baseline.
    patch -p1 --fuzz=0 < /recipe/patches/test1510-distinct-idle-times.patch ;;
  *) exit 2 ;;
esac
patch -p1 --fuzz=0 < /recipe/tests/test-harness.patch
cd "$root"
# Debian exports the GnuTLS SRP ABI even when compiled without SRP.
# Check the actual client capability before running either test backend.
cc -Wall -Werror /recipe/tests/gnutls-srp.c -lgnutls -o ./gnutls-srp
./gnutls-srp
cp ./gnutls-srp /build/test-bin/
tar xf /test-assets/gnutls28_3.8.9.orig.tar.xz
tar xf /test-assets/ngtcp2_1.11.0.orig.tar.xz
tar xf /test-assets/nghttp2_1.64.0.orig.tar.gz
export CFLAGS='-O0 -g0' CXXFLAGS='-O0 -g0'
cd gnutls-3.8.9
./configure --disable-dependency-tracking --prefix="$root/srp" --enable-srp-authentication \
  --disable-doc --disable-tests --disable-guile --disable-cxx --without-p11-kit \
  --without-tpm --without-tpm2 --without-idn --without-brotli --without-zstd --disable-nls --disable-shared
make -j2 -C gl
make -j2 -C src/gl
make -j2 -C lib
make -j2 -C src gnutls-serv
cp src/gnutls-serv /build/test-bin/
gnutls=$(/build/test-bin/gnutls-serv -l)
grep -F 'Key exchange: SRP' <<<"$gnutls"

cd "$root/ngtcp2-1.11.0"
./configure --disable-dependency-tracking --prefix="$root/h3" --enable-lib-only --with-wolfssl --without-openssl
make -j2 install
cd "$root/nghttp2-1.64.0"
export PKG_CONFIG_PATH="$root/h3/lib/pkgconfig"
autoreconf -fi
./configure --disable-dependency-tracking --prefix="$root/h3" --enable-app --enable-http3 \
  --with-wolfssl --without-openssl --disable-examples --disable-python-bindings \
  LDFLAGS="-Wl,-rpath,$root/h3/lib"
make -j2 -C lib
make -j2 -C third-party
make -j2 -C src nghttpx
# Keep the libtool wrapper next to its private libraries.
printf '%s\n' '#!/bin/sh' 'exec /build/test-tools/nghttp2-1.64.0/src/nghttpx "$@"' > /build/test-bin/nghttpx
chmod +x /build/test-bin/nghttpx
/build/test-bin/nghttpx -v | grep 'nghttp3/'
