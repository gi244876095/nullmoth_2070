# HighDelay NVK performance patches — experiment branch

Branch: `exp/highdelay-nvk-perf` (based on `main` @ `beb7281`; **not merged, not installed**).

This branch evaluates the MIT-licensed Mesa/NVK performance patches from
[`HighDelay/nvidia-macos-driver-nvk`](https://github.com/HighDelay/nvidia-macos-driver-nvk)
against the existing RTX 2070 (TU106, 256 MiB BAR1) fork. Only files under `nvk/` are imported.
The repository's `LICENSE` covers its driver/plugin/kext code with PolyForm Noncommercial; its
`NOTICE` and `docs/PROVENANCE.md` describe NVK as Mesa/MIT and the patches under `nvk/` as MIT.
No plugin/kext code from that repository is copied here.

## Imported patches and source commits

All patches are under `nvk/` and are applied after `nvk/dlss/patch_dlss_cache.py`, because
`nvk-gdq-ada.patch` expects the `nvk_cmd_gdq_send_qmd()` helper and cubin-bank context produced
by that script.

| Patch | Source commit | Purpose / control |
|---|---|---|
| `nvk-bind-reuse-va.patch` | `72775b7326dd` (2026-12-07) | Reuse a memory object's VA for matching image planes; `NVK_BIND_REUSE_VA=0` disables. |
| `nvk-event-wait-gate.patch` | `72775b7326dd` (2026-12-07) | Gate completion-event waits by process (default WindowServer only) and skip the event interrupt for CE-only submissions; `NVRM_EVENT_WAIT=0/1` overrides. |
| `nvk-upstream-nak-nov2026.patch` | `ace7f5864594` (2026-12-19) | Upstream NIR/NAK/Mesa changes after 26.3.0-rc3 (named for Mesa 26.3.2; applied cleanly on `90a959eb`). |
| `nvk-nir-nak-opt.patch` | `a2d19447b2a9` (2026-12-09) | NIR algebraic/matrix optimizations and NAK scheduler/barrier/fpow changes; `NAK_NO_OPT_FPOW=1` disables the fpow lowering for A/B. |
| `nvk-vram-reclaim.patch` | `59d4b690434f` (2026-12-09) | Retry failed VRAM/map allocations after reaping/deferred drain; `NVK_VRAM_SPILL=1` additionally enables opt-in system-memory spill (off by default). |
| `nvk-zcull.patch` | `361f7dec3a8e` (2026-12-10) | Query RM ZCULL info and set `has_zcull_info`; `NVK_NVRM_ZCULL=0` or `NVRM_610_ZCULL=0` disables. |
| `nvk-transfer-queue.patch` | `538db5d75afb` (2026-12-10) | Expose a dedicated copy-engine transfer queue when an async CE is available, round-robin CE selection; `NVK_NVRM_TRANSFER_QUEUE=0` or `NVRM_610_CECHAN=0` disables. |
| `nvk-gdq-ada.patch` | `7123a1b78106` (2026-12-10; history includes `c238105985e3`) | Dependent-QMD compute chaining on Turing (QMD v2.03) and Ampere/Ada (QMD v3.00); `NVMTL_GDQ_DQ=0` disables chaining. |

Build script change: `build/build_nvk.sh` release 3.1 keeps its existing chain in `CHAIN` and
adds the eight experiment patches in `EXTRA_CHAIN`, applied after `patch_dlss_cache.py`.

## Validation on this machine (2027-01-01)

Base: Mesa `90a959ebba9dbb36f2ea5176091c15d6ebdd0af0` (26.3.0-rc3), OGKM `610.57.04`,
LLVM 22.1.8, release 3.1.

- Build: **0 warnings**; unsigned `libvulkan_nouveau.dylib` sha256
  `06b6f677da71acbdb7b45780c2fede69dccc79082e04291da844b4d219752a65` (19,987,848 B),
  LC_UUID `45CCDD35-DD45-39D5-842C-2B5CCBC9935C`; exports **2363**, byte-for-byte identical to
  the installed library `78ae2dc0…`; weak flat-namespace binds removed `2964, kept 50`, `--check`
  0 and `dyld_info -fixups` weak-import count 0; only system libraries in `otool -L`.
- Host tests: **324 passed / 0 failed / 1 skipped / 9 not run (334)** (same suite as `main`;
  `test_nvenc_parsers.py` skipped without `NVDEC_HEADERS` as usual).
- Direct Vulkan probe through the installed Khronos loader with temporary ICD manifests
  (stable vs experiment; probe source in the work record, not shipped):
  - queue families: stable has only `queue[0] count=4 flags=0xf`; experiment adds
    `queue[1] count=2 flags=0xc transfer sparse` (`dedicated_transfer=1`);
  - compute: 200 dependent ping-pong dispatches, `maxerr 0, bad 0 -> PASS`; experiment GDQ stats
    `chainable 200, chained 198` on Turing (stable `chainable 0, chained 0`);
  - shader math (`pow`/`fma`): `maxrel 3.84e-07, bad 0 -> PASS`;
  - dedicated transfer queue copy: `bad 0 -> PASS`;
  - render with depth attachment and two depth-tested draws: `center=(255,0,0,255)
    corner=(0,0,0,255) -> PASS` (exercises ZCULL info and image binding);
  - env controls: `NVK_BIND_REUSE_VA=0`, `NVK_NVRM_ZCULL=0`, `NVK_NVRM_TRANSFER_QUEUE=0`
    (removes `queue[1]`), `NAK_NO_OPT_FPOW=1`, `NVMTL_GDQ_DQ=0` all still PASS.
- Geekbench 7.1.2 CLI `--gpu Metal` A/B (same environment; experimental library loaded via
  temporary `NVMTL_ICD_LIB` + test-only lstat shim, no system files changed; installed NVK hash
  checked unchanged after every pair). Three alternating-order pairs, 2027-01-01 07:47–08:03 CST:

  | Pair | Baseline GPU Score | Experiment GPU Score | Delta |
  |---|---|---:|---:|
  | 1 (baseline first) | 56,201 (`/v7/gpu/568042`) | 57,727 (`/v7/gpu/568050`) | +1,526 (+2.71%) |
  | 2 (experiment first) | 57,435 (`/v7/gpu/568067`) | 57,692 (`/v7/gpu/568059`) | +257 (+0.45%) |
  | 3 (baseline first) | 58,409 (`/v7/gpu/568076`) | 59,411 (`/v7/gpu/568082`) | +1,002 (+1.72%) |

  Mean 57,348 → 58,277 (+1.62%); median 57,435 → 57,727 (+0.51%); all three pairs positive,
  but run-to-run drift was 3.8% (baseline) / 2.9% (experiment), so this is directional evidence,
  not a statistically strong result. The CLI reports "GPU Score" on a lower scale than the GUI
  81,800 Metal Score; only CLI-vs-CLI runs are compared. No per-subtest detail was accessible
  behind the browser's challenge page.

- Post-install GUI Geekbench 7.1.2 Metal (user run, 2027-01-01 08:36 CST): **82,590**
  vs upstream baseline 82,186 (+404, +0.49%) and hotfix1 81,800 (+790, +0.97%); user reported
  no anomaly. Sub-scores vs upstream: Background Blur 69,972 (+0.61%), Face Tracking 100,534
  (-1.54%), Super Resolution 189,327 (-5.38%), Horizon Detection 85,384 (+10.70%), Photo Filter
  110,279 (+5.39%), Video Filter 55,705 (+0.15%), RAW 91,561 (-2.12%), Feature Matching 84,299
  (-1.23%), Path Tracer 56,837 (-2.09%), Particle Physics 75,124 (+1.11%), Fluid Simulation
  52,973 (+0.70%). Report saved as `reports/geekbench-7/20270101-0836-metal-82590.txt` in the
  local work record.

## Status and limits

The experimental package was built and installed on the local RTX 2070 test system on
2027-01-01 08:18:10 CST: `build/pkgroot-highdelay-nvk-perf-20270101` (based on the hotfix1
package, only `libvulkan_nouveau.dylib` replaced; adhoc-signed sha256
`7b8e41c89470076067eebdcc2fb5148980fbcf96b221cf342858c990eb727e92`, 20,162,288 B; tar
`build/highdelay-nvk-perf-20270101/pkgroot-highdelay-nvk-perf-20270101.tar.gz` sha256
`dc628376fca68503736850f0b4bc91d9501c66f0d0d2bf148007dd50f39195a1`; package checks 92 files
SHA256SUMS / sums_complete / check_package / codesign / tar extraction all passed). Reboot at
08:26:32 CST was verified (bootguard good at 08:27:23, no Kernel panic/G13/NVMTL/NVRM errors),
and a post-reboot Vulkan probe through the installed loader/ICD passed (new transfer queue,
200-dispatch compute chain, math, transfer copy, depth/ZCULL render). The installer backup is
`/Library/NullMoth/backup-20270101-081810.tjeHCB`; rollback assets were also copied to the
1401 USB stick (`NullMothRollback/highdelay-nvk-perf-20270101/` plus the old hotfix1 tar in
`custom-builds/`). Evidence copies are under
`/Users/will/Applications/NullMoth ARM/build/out/highdelay-nvk-perf-20270101/`.

Results are small/directional: GUI +0.49% vs upstream baseline (+0.97% vs hotfix1) and CLI
three-pair mean +1.62% (median +0.51%) are within or near run-to-run noise. This is not enough
to merge into `main` or submit upstream; the branch stays an isolated experiment. Still not
verified: multi-hour/desktop/game stability beyond the short session, VRAM spill (off by
default and not OOM-tested), and full Mesa 26.3.2 (patches are applied to 26.3.0-rc3).
