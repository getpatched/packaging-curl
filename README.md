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
