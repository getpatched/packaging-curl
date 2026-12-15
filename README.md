# GetPatched curl packaging

This recipe builds curl `8.14.1-2+deb13u7+getpatched1` for Debian Trixie amd64 from source `8.14.1-2+deb13u7`. It backports upstream commit `7a6bd027d0de2b6857472d35da090ef60cc29f19` for CVE-2026-94266.

[Package CI](.github/workflows/package-ci.yml) builds the recipe pinned at each push to `main` or `getpatched/debian-trixie`. Keep Trixie recipe updates on the maintained `getpatched/debian-trixie` branch as well so Platform can select an exact source commit from it. Package CI uses a temporary signed APT repository. The recipe is outside Platform release policy.

GitHub Actions builds the patched Debian packages, verifies a signed APT install, runs the installed curl CLI and libcurl SDK checks, and compares advisory scans of the pinned baseline and candidate.

- [Source pin](baseline/source-pin.json)
- [Trixie packaging target](targets/debian/trixie-amd64.json)
- [Test-only timing patch](patches/test1510-distinct-idle-times.patch) separates loopback requests by 5 ms so curl can distinguish their idle ages. Both native builds retain test 1510. The supplemental suite also requires separate OpenSSL and GnuTLS passes for 1510 and eight file-transfer cases.
- [Backport](patches/CVE-2026-94266-debian.patch)

Package CI tests the target distribution and architecture in Linux containers. The containers share the runner kernel. This recipe has no kernel-specific test matrix. [GetPatched support scope](https://github.com/getpatched/platform/blob/main/docs/project-policies.md#support-scope)

[Package manifest](package-manifest.json) · [Patch metadata](patches/metadata.json)

### What Package CI proves for CVE-2026-94266

Package CI fails if either advisory check is missing or does not pass:

- [upstream.sh](ci/debian-trixie-amd64/upstream.sh) runs upstream test 1876 on the OpenSSL and GnuTLS builds. The case is the upstream regression from commit `7a6bd027d0de2b6857472d35da090ef60cc29f19`, copied from [tests/fixtures/test1876](tests/fixtures/test1876) into this subset only. That file remains under the curl license in [LICENSES/debian-copyright](LICENSES/debian-copyright). It is not part of the pinned 1,850-case inventory.
- After the built packages are installed, [smoke.sh](ci/debian-trixie-amd64/smoke.sh) runs [netrc-effective-url.py](ci/debian-trixie-amd64/netrc-effective-url.py). The check uses synthetic `.netrc` credentials and one loopback HTTP relative redirect, and requires `%{url_effective}` to be the credential-free redirect target.

Platform verifies the installed baseline and the installed candidate separately. A green Package CI run does not close that gate.

### Paired source tests on Debian Trixie amd64

The [test profiles](ci/debian-trixie-amd64/test-matrix.json) add OpenSSL and GnuTLS builds with HTTP/3
and a debug HTTP/3 build with memory tracking and a synchronous resolver. A separate direct IPv4 build
exercises tests that require proxy support, IPv6 or IDN to be absent. Each uses the
[pinned 1,850-case inventory](ci/debian-trixie-amd64/coverage.sh) before and after the recipe changes.
Inspect each source-coverage artifact for missing IDs, lost passes and feature restrictions.
For the exact pinned versions the [shared Actions policy](https://github.com/getpatched/actions/blob/aa8b09d75f7f3fe58a7ee41d4ddda20fca8c29e4/scripts/curl-trixie.json) requires a complete list of test IDs and
reasons per profile. Every applicable test must pass in both phases. Missing IDs, truncated lists,
changed exclusions, server failures and regressions block CI. The reports distinguish excluded
cases from passes. This recipe targets Linux only.

The distribution builds and installed checks remain mandatory. The weekly default-branch schedule
rechecks the pinned package alongside signed-index drift. Neither path publishes a release.

### Test-only server compatibility

The [offline preparation hook](ci/debian-trixie-amd64/prepare-tests.sh) builds
SRP-enabled gnutls-serv and HTTP/3-enabled nghttpx from [pinned Debian sources](ci/debian-trixie-amd64/test-assets.json).
The servers run only in the isolated build container. Curl uses its normal distribution
libraries. The [test harness patch](tests/test-harness.patch) selects those helpers,
declares the proxy required by test 445 and records all skipped IDs and individual
successes. It applies after native source packaging. Test 445 still runs on proxy builds.
Both supplemental phases use the same test 1510 timing and harness, while only the
patched phase receives the security change.

The Debian GnuTLS client exports an SRP symbol even when the implementation is disabled.
[Check the runtime result](tests/gnutls-srp.c) before deciding applicability. Only
`GNUTLS_E_UNIMPLEMENTED_FEATURE` identifies that limitation. Other errors block the build.
Tests 320, 321, 322 and 324 must pass with OpenSSL. This test-only correction does not change
the feature string reported by curl built against the Debian GnuTLS library. This recipe
selects the OpenSSL package and development library for installation.
