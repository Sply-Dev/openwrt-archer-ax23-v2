# AX23 v0.7 source manifest

> [!NOTE]
> Historical pre-edit source manifest from PR #4 (2026-11-29, authored by @john35413). Kept as a point-in-time record; for current build instructions and pins, see [`docs/BUILD.md`](../docs/BUILD.md).

Recorded before source edits on 2026-11-29.

| Input | Exact revision |
|---|---|
| Sply public main and v0.6-test | d9edf31c56781230c7852895f6c2a3e552e5402b |
| PR 3 merged head | 816232d98e497bf8c0dc3aefeec9ee1a8919c877 |
| PR 2 contribution head | be37ddc31faeebc43909cd84f8cb989a5bd1dcdc |
| Standalone dev (reference only) | ed48a543af56d2495575983d1f14d6606550b4c3 |
| Standalone main (reference only) | fa4783b7d8f4600e6e57a0ed471e1f54425a48c1 |
| Contribution fork main | a5d48b1cd94f0d09b73d0341c95ef76b286a9b21 |
| OpenWrt core | 98b1185d039344553aaf8270d0661cfad4f0a54d |
| Linux source | 6.18.55, SHA-256 f410638061a165c12f42ab871d2f3fcd525515359b5faeee80969cff84524df9 |
| Wireless backports | backports-7.2 regular, SHA-256 6ec76a4cb0988b5382b2fc5053610a56ada90b8ef6a5a4f2807cd433badb9454 |
| Target | qualcommax/ipq50xx, tplink_archer-ax23-v2, aarch64_cortex-a53_musl; initramfs enabled |
| Validation feed pins (standalone lock, not release provenance) | packages a16d10144dd3f854a57d9a512dfa84f990b45d65; luci 4bc2f85da82894c6a5d28ab1b610ca6e6ffc29ba; routing 4b9891b9136259f93294a424507ed24c5e8c1cbd |

GitHub API listed zero Actions artifacts and no published release newer than [v0.6-test](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/releases/tag/v0.6-test). GitHub-reported release asset SHA-256 values are e1254b3627d692529721f112777eee8ee57be38a4b8f925f55f66b71fe4ba6ef (initramfs) and 4d0555cdd30219fcb98e53001746fbc232fc002aaf4e10b3ef2193d484edb1f5 (factory UBI). The November 28 persistent-NAND test source, binary hash, expanded config and feeds manifest were unavailable publicly. The public release lacks a downloadable config or package manifest.
