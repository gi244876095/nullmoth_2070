# NullMoth NVIDIA Driver — RTX 2070 (TU106) / 256 MiB BAR1 fork

> 中文简介：这是基于 upstream `nullmoth/nvidia-macos-driver` `v3.4.1` 的个人 fork，记录并验证针对
> **RTX 2070 (TU106, 8 GB, 256 MiB BAR1)** + macOS 26 的 3C/3D 与安全 surface lease 优化。
> 当前 `main` 为已在 RTX 2070 / 256 MiB BAR1 实机验证的 p4c lease-default 日常基准（仍属个人实验性 fork，非官方发布）；编译默认 `surface_lease=1` / `auto_release=1`，仍受默认 75/60 压力水位门控（仅高压力时回收），其余实验开关默认关闭；安装前请保留可回滚的旧驱动包。
> 原创 fork 文档/说明部分附加 MITNC-1.0（`LicenseRef-MITNC-1.0`）；upstream 代码与第三方组件保留原许可证，详见 [Licensing and credits](#licensing-and-credits)。

This is a personal, experimental fork of
[nullmoth/nvidia-macos-driver](https://github.com/nullmoth/nvidia-macos-driver) based on **v3.4.1**.
It records and validates the 256 MiB BAR1 work done on an **RTX 2070 (TU106, 8 GB, 256 MiB BAR1)**
system running **macOS 26.7.3**: MacPro7,1, i5-13600K, single 1920×1080@60 display.
The upstream project remains the reference for installation, OpenCore/1401 setup, supported cards and
licensing: [upstream README](https://github.com/nullmoth/nvidia-macos-driver/blob/main/README.md).

## Why this fork exists

On a 256 MiB BAR1 card, long-running desktop use accumulated many WindowServer/surface VRAM mappings.
The original 4K scanout reserve left a 218,169,344 B surface budget (`display 33,488,896 B`); after
hours of use, IINA 16 MiB surface requests failed with `mapMemory(KERNEL) failed` / `BAR1 full` /
`FRAGMENTED`, and video playback could corrupt. The work below reduces the BAR1 footprint, decouples
VRAM objects from kernel BAR1 mappings, and adds a pressure-gated lifecycle for idle surface VRAM imports (lease and auto-release compiled on by default; watermarks 75/60).

## Branches

| Branch | Contents |
|---|---|
| `main` | **Validated p4c lease-default baseline** (formerly `dev/bar1-v341-lease-default`; code commit `07a73e7` + README update; source of installed `lease-default` package): v3.4.1-based 3C/3D + P4 surface lease, compiled defaults `surface_lease=1` / `auto_release=1`, pressure-gated by default watermarks `high=75` / `low=60`; hardware validated 2026-12-25. Earlier default-off `p4c` line remains at tag `p4c-2026-12-25` (`90ae8d8`) |
| `dev/bar1-v341-lease-default` | Merged into `main` (`07a73e7`); former default-on lease candidate branch, kept as archive |
| `dev/bar1-v341-lease-safe` | Installed/validated safe lease branch: v3.4.1-based 3C/3D work + safe surface-VRAM lease + `IOAccelVidMemoryList` lifetime fix (code commits through `0bc7b1c`) |
| `dev/bar1-v341` | Earlier 3C/3D and NVRM diagnostic history (reverted early lease + memdiag diagnostics; not the safe lease tip) |
| `dev/bar1-v341-ws-plugin` | P1 WindowServer plugin candidates: PR #795 deferred imported-page uploads (`NVMTL_WS_DEFER`) and PR #796 read-only private images (`NVMTL_WS_PRIVATE_NEW`, use `read`); default off, short hardware validation passed |
| `dev/bar1-v341-surface-guard` | P2 #815 Safari readback guard (`mach_vm_region_recurse` range checks before host import/CPU copy); always-on in package, short hardware validation passed |
| `dev/bar1-v341-metal-perf` | P3 Metal/WindowServer performance batch (`560a483`/`87f5cd9`/`d78d09d`): AIR hash reuse, WindowServer image pool, nvconv diagnostic skip; default off, single-variable validated (no regression; AIR/DIAG_SKIP no measured gain) |
| `dev/bar1-v341-metal-metadata` | P5 Metal metadata/binding cache port on the P3 base (`NVMTL_META_CACHE=1`, default off): hardware A/B median +0.84% (within noise), no clear gain or regression; not merged, kept for reference |
| `fork/upstream-main` | Archive of previous `main` (upstream `main`/`9b26f25` + fork README/docs, `70ff214`); upstream sync reference, not the installed driver line |

Tags: `p4c-2026-12-25` (annotated, at `90ae8d8`), `archive/main-70ff214` (previous `main`). P1/P2/P3/P5 remain standalone candidates and are not merged with each other or with `main`.

## Implemented changes (v3.4.1-based branch)

- **Phase 1/2 — display budget and console park**
  - Small single-head BAR1 scanout reserve follows the actual mode instead of the 4K floor:
    `display_bytes 33,488,896 → 8,585,216 B`, surface budget `218,169,344 → 243,073,024 B`.
  - Console-only parked BAR1 blocks are retired after modeset (`parked_bytes → 0`).
- **3D-lite — lazy BAR1 map/unmap**
  - Surface grants keep their RM handle/cookie/VRAM object while the kernel BAR1 mapping is removed
    for idle surfaces and restored on demand (`nvUnmapVram` / `nvMapVram`, ABI v3).
  - Manual idle reclaim and pressure reclaim validated with exact mapped/unmapped accounting; this
    alone did not remove 16 MiB BAR1 fragmentation.
- **3C — explicit sysmem fallback (opt-in only)**
  - ABI v4 separates request/response flags and adds explicit `ALLOW_SYSMEM` fallback for non-scanout
    surfaces. Forced sysmem initially corrupted shared surfaces; the fix refuses `surfvram` sharing of
    sysmem grants so the plugin uses a private image + copies. `sysmem_fallback` remains **0 by default**;
    modes `1`/`2` are test modes and must not be left enabled for daily use.
- **3C4-vblank — Turing RM vblank fallback (upstream PR #804)**
  - Ported `620-rm-vblank-fallback.patch` (`6549f01`): Turing `nvEvoC5` has no RG-semaphore vblank HAL,
    so NVKMS registers an RM-level vblank callback. On the RTX 2070 this changed the fallback from a
    software timer to the real panel vblank and improved IINA/window frame pacing.
- **3C5/3C6 — pending-gate reclaim**
  - Removed the `nvSVPend` eligibility gate for lazy BAR1 reclaim while preserving idle/scanout/pinned/
    type/surface-id guards; manual reclaim released 36 grants/96,468,992 B and pressure reclaim released
    11 grants/90,177,536 B in short validation.
- **3C7/3C8/3C9/3C10 — capacity, initial-unmapped grants and CE zeroing**
  - 16384-slot allocation and NVVidMemory registry tables with hash lookup, occupancy/peak/highwater
    counters and insert/drop diagnostics.
  - `NVRM_VRAM_REQ_DEFER_MAP` returns initially-unmapped VIDMEM grants (`mapped_bytes = 0`), removing
    the BAR1 budget/refusal problem at the source; CPU/display paths remap on demand.
  - Copy-engine zeroing (`debug.nvrmfb_vram_ce_zero`) zeros deferred grants without a temporary kernel
    BAR1 mapping; default off, validated with a CE probe and short test.
- **3C11/3C12 safe — idle backing release, CE page-in and plugin surface-VRAM lease**
  - NVAccel can release an idle surface backing after checking RM `DupCount == 1` / `RefCount == 1`,
    non-scanout/type/idle/pending/GPU-map guards, and restore it on next import by copying the
    authoritative IOSurface pages into new VRAM through the copy engine (`nvaccel_vm_released`,
    `released_bytes`, `pagein`, `pagein_bytes`, `pagein_fail`).
  - Plugin-side lease (`debug.nvaccel_vm_surface_lease`, compiled default `1` on `main`; pressure-gated; `0` on tag `p4c-2026-12-25`): idle surface-VRAM wrappers drop
    their family-VRAM import and switch to a private image; the placed alias and imported buffer are
    retired together through one deferred grace node under a single horizon (image destroyed before
    buffer), bindless descriptors are rewritten before retirement, and image attributes/refs/views are
    preserved. Eligibility excludes views, swizzles, MSAA, depth-like/unsupported types, sysmem,
    private images, scanout and busy/pending surfaces.
  - **`IOAccelVidMemoryList` lifetime fix (`0bc7b1c`)**: idle reclaim releases the backing while Apple's
    `IOAccelVidMemory` is still wired/listed. The page-in path must not call `IOAccelVidMemory::wire`
    again (it would call `vidmem_wired` → `IOAccelVidMemoryList::addMemory` on an already-linked node
    and leave a dangling entry, crashing `unwireAllVidMemory` at shutdown). `NVVidMemory` now tracks
    `fBackingReleasedWired` and restores such a VM through `allocPhysical()` directly; only a
    family-unwired/parked VM goes through `wire()`.
- **P4 (on `main`; validated on hardware; compiled defaults `surface_lease=1` and `auto_release=1` since `07a73e7`, gated by default high 75 / low 60 pressure watermarks; tag `p4c-2026-12-25` keeps the earlier default-off opt-in line)**
  - **Lease statistics/type audit**: process-local atomic counters for `attempt/ok/skip/fail`,
    `pageoff/pageoff_fail`, `relbytes`, `retire_leak`, attempt/import texture types and skip/fail
    reasons; lease=1 logs two `syslog(LOG_NOTICE)` lines (`surfvram lease stats` / `surfvram lease audit`)
    at startup, every 60 ticks and on lease transitions; lease=0 stays quiet and no pointers are logged.
  - **Batch/idle/poll controls**: idle candidates are sorted oldest-first and capped per tick
    (`NVMTL_SURF_VRAM_BATCH`, default 4, clamped 1..64); `NVMTL_SURF_VRAM_IDLE_MS` is validated and
    clamped 100..3600000 ms (default 4000); skipped/failed candidates wait another idle interval so an
    ineligible old wrapper cannot starve the batch; polling is 1 s while lease=1 and 5 s while lease=0.
  - **NVRMFB read-only pressure watermarks**: `debug.nvrmfb_vram_pressure` (0..100, max of live VIDMEM
    grant bytes / total VRAM and BAR1 budget occupancy), `debug.nvrmfb_vram_live_bytes`,
    `debug.nvrmfb_vram_total_bytes`, plus root-only writable high/low percentage watermarks
    (`debug.nvrmfb_vram_pressure_high_pct` default 75, `..._low_pct` default 60). NVAccel also queries the
    same data through the `nvVramPressure` platform call (`NVRM_VRAM_PRESSURE_ABI_VERSION 1`).
  - **Pressure-gated lease**: the plugin only drops idle surface imports while pressure is at/above the
    high watermark, with low-watermark hysteresis; a missing pressure sysctl keeps the pre-P4 fallback.
  - **Auto idle-backing release**: `debug.nvaccel_vm_auto_release=1` by default on `main` (`0` on tag `p4c-2026-12-25`); with
    `surface_lease=1`, the periodic utilization timer (5 s throttle) applies the same pressure hysteresis
    and calls the existing guarded `nvVmReclaimIdleBackings` (RM refs, pending marks, scanout, GPU map,
    family try-lock, 5 s idle threshold); next use restores through the existing CE page-in path.
    Counters: `nvaccel_vm_auto_release_passes`, `nvaccel_vm_auto_release_state`.
  - **Format-list alias eligibility fix (`5f59bdf`)**: family-VRAM surface imports are linear buffer
    aliases with a format-view list (`_i.vfl != 0`). The `c041ec5` revocation guard rejected `_i.vfl`,
    so the first P4 short test logged every attempt as `skip=type` (`ok=0/pageoff=0`). `_i.vfl` is a
    format list, not a live view; active views remain guarded by `_nviews`, `_swzView`,
    `_sampledDepthView`, `_tbView` and `_ownView`. The guard was removed and a regression
    test/negative control added.
  - **Next-use family-VRAM re-import + `relbytes` fix (`2cf690c`)**: the earlier P4 converted idle
    wrappers to private images permanently, which left long-lived WindowServer/IINA/terminal wrappers on
    the slow copy path (stutter and display glitches). Revoked wrappers now carry `_vramRevoked`; on
    their next use (bind, render-pass attachments, view creation or CPU `replaceRegion`) they re-create
    the family-VRAM alias, swap image/buffer back, mark the surface tag current, rewrite the bindless
    slot and retire the old private image through the same grace horizon. Pending GPU writes block
    re-import; if the import is refused the private image remains as fallback. A `reimport` /
    `reimport_fail` audit counter was added, and `relbytes` now captures the buffer size before
    retirement (previously always 0).

## P4 packages (lease-default baseline; earlier p4c default-off package)

- **`lease-default` (current `main` baseline)**: `build/pkgroot-phase3c12-lease-default` (92 files verified by
  `SHA256SUMS` + `sums_complete.sh` + `check_package.sh`; codesign verified; official 3.4.1
  Info.plist/CodeResources preserved; VERSION `3.4.1`).
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d` (17,397,200 B)
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7` (1,216,808 B)
  - NVAccel macOS 15 / Extensions: `dc4ff36c2e0b1fcfe3d56decb0a3fe3627b7cb5c0e65659f941d485e319330d0` (351,232 B)
  - NVAccel macOS 26: `e948fbf094f12bb21cb8cc0e026a3b2bb740c560dff3500d7a3327ac76e6f5ed` (353,760 B)
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b` (2,458,128 B)
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-default.tar.gz`
    (189,892,828 B, SHA256 `30853631dde379a6f1413dcff82fd17b68580df24b9efbfd1990ea0740dabf21`).
  - Latest reinstall 2026-12-25 23:34:24, boot good 23:36:02, backup
    `/Library/NullMoth/backup-20261225-233424.lQHgaL` (contains the earlier P5 candidate). Rollback to
    the default-off line: reinstall `build/pkgroot-phase3c12-lease-p4c`.
- **`p4c` (previous validated package, default-off)**: `build/pkgroot-phase3c12-lease-p4c` (92 files verified by
  `SHA256SUMS` + `sums_complete.sh` + `check_package.sh`; codesign verified; official 3.4.1
  Info.plist/CodeResources preserved; VERSION `3.4.1`).
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d` (17,397,200 B; same as safe2)
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7` (1,216,808 B)
  - NVAccel macOS 15 / Extensions: `ff8ed9efd78956f4044887c86a62fda35a4210b8c5d63f4cf3e16d4462bf6005` (351,232 B)
  - NVAccel macOS 26: `c1eed9a088ff38b9cf238acf6502a6d4d08fb4719992e876a7e88325fad95844` (353,760 B)
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b` (2,458,128 B; unsigned build `ee82d852…72ba`)
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-p4c.tar.gz`
    (189,892,268 B, SHA256 `36834d327d162eeec976a059ca5fe75ad537334d42900b54da1b9f9b84614c29`, 164 entries, 2 symlinks).
  - Installed 2026-12-24 17:52:30 with backup `/Library/NullMoth/backup-20261224-175230.aN9i3K` (contains
    `p4b`); previous safe2 backup `/Library/NullMoth/backup-20261224-093312.50Czto` remains the rollback
    target for safe2.
- **History**: `p4` (`build/pkgroot-phase3c12-lease-p4`) installed baseline-verified but all lease
  attempts were `skip=type` (fixed in `5f59bdf` / `p4b`); `p4b` lease-only turned IINA/terminal wrappers
  into permanent private copies and caused stutter/glitches (fixed in `2cf690c` / `p4c`). Earlier
  packages are superseded; do not enable lease on `p4`/`p4b`.

## Validated results (RTX 2070 TU106, macOS 26.7.3)

- Host suite: `310 passed / 2 existing zstd dependency failures / 1 skip / 9 not run (322)` on the
  installed safe branch (Python 3.12). On the P4 source branch and lease-default branch with Python
  3.14.6 and the test zstd-path fix: `313 passed / 0 failed / 1 skip / 9 not run (323)`; plugin and
  NVRMFB/NVAccel (macOS 15/26) builds 0 warnings.
- **P4 hardware validation (`p4c`, plugin `d5f9357c…467b`, default-off restored and rebooted clean)**:
  - Lease-only (`high=1/low=0`, `surface_lease=1`, `auto_release=0`): WindowServer `ok=1235`,
    `reimport=1106`, `skip=0`, `fail=0`, `reimport_fail=0`, `retire_leak=0`; OpenCode `39 ok/29 reimport`;
    Terminal `41 ok/18 reimport`; IINA `10 ok/3 reimport` after an earlier active phase. No stutter or
    display glitches.
  - Auto release (`auto_release=1`): `passes=88`, `state=1`, `released=17` / `207,159,296 B`,
    `pagein=3` / `22,487,040 B`, `release_fail=0`, `pagein_fail=0`, `pressure=4`; CE page-in restored
    surface 363 (16,588,800 B, 6311 µs) and surface 420 (2,949,120 B, 1150/1163 µs); continued auto
    releases (64 KiB, 4.5 MiB, 4 MiB) all succeeded. No stutter or display glitches.
  - Restored defaults and rebooted with 17 released + 3 page-in backings: `bootguard.log` good on
    2026-12-25 04:34:07, no new kernel panic (only pre-existing 2026-12-24-045620 and 2026-12-22-094843),
    defaults `surface_lease=0`, `auto_release=0`, `high=75`, `low=60`, `released=0`, `pagein=0`,
    `pressure=1`.
  - **`p4c` remains opt-in / default off**: normal pressure is ~1–6%, below the default 75/60
    watermarks, so nothing triggers unless explicitly enabled (and thresholds lowered to the current
    load if desired). On `main` (`lease-default`) the compiled defaults are on but pressure-gated by
    the same 75/60 watermarks.
- **Lease-default baseline validation (`main`, plugin `d5f9357c…467b`, compiled defaults on)**:
  - Installed `build/pkgroot-phase3c12-lease-default` 2026-12-25 19:46:28 and again 23:34:24 (latest
    backup `/Library/NullMoth/backup-20261225-233424.lQHgaL`); `bootguard.log` good 19:48:26 and
    23:36:02, no new kernel panic (only pre-existing 2026-12-24-045620 and 2026-12-22-094843).
  - Defaults verified: `surface_lease=1`, `auto_release=1`, `high=75`, `low=60`, `pressure=2`,
    `auto_release_passes=0`, `auto_release_state=0`, `released=0`, `pagein=0`;
    `/Library/GPUBundles/nvmtl/nvrm610.conf` original 5 lines. Because normal pressure is ~1–6%
    (below 60/75), compiled-on auto reclaim stays idle.
- **P1/P2/P3/P5 candidates (2026-12-25, standalone `dev/*` branches; not merged)**:
  - P2 `dev/bar1-v341-surface-guard` installed 07:53:28, boot good 08:10:19, plugin `6c914315…11e1`, no Safari crashes or guard hits.
  - P1 `dev/bar1-v341-ws-plugin` installed 08:24:14, boot good 08:27:02, plugin `47d275be…3d62`; `NVMTL_WS_DEFER=1` (boot 08:31:24) and `NVMTL_WS_PRIVATE_NEW=read` (boot 08:37:49) passed short tests.
  - P3 `dev/bar1-v341-metal-perf` installed 08:46:33, boot good 08:49:05, plugin `9d483acb…3ea27`; all default-off switches validated: AIR hash reuse Geekbench Metal median 22,683 vs baseline 22,814 (no gain/no regression), WindowServer image pool `ws` short desktop test OK, nvconv diagnostic skip median 22,682 on quiet runs (no regression).
  - P5 `dev/bar1-v341-metal-metadata` (on P3 base) installed 22:34:14, boot good 22:37:05, plugin `19c6bac5…fb1f0e`; Geekbench Metal default-off median 22,654 vs `NVMTL_META_CACHE=1` 22,844 (+0.84%, within noise), META+AIR 22,846, `NVMTL_ADDR_TEX_VERIFY=1` no FAILED; no clear gain/no regression, not merged, rolled back to lease-default.
  - Face Detection subtest remains 0 due to pre-existing Metal ML output vs CPU TFLite tolerance >1e-4 (not P1/P2/P3/P5); see DEBUG.md DEV-0122.
- NVAccel macOS 15/26 builds: 0 warnings / 0 link warnings (VRAM ABI v4).
- Long-term `surface_lease=1` observation (~2 h+ typical IINA/browser/window load):
  `refused_budget/rm/frag = 0`, `table_highwater = 0`, `dropped = 0`, no new kernel panic/UAF;
  `surface_gpu_timeouts` and max wait did not increase; `flip_latch_timeouts/late = 0`.
- Controlled release on the normal fixed package:
  - released **429 idle surface backings / 745,537,536 B (~711 MiB)**, `release_fail = 0`
    (`skipped_refs = 130`, `skipped_pending = 50`).
  - `live 629 → 200`, `bytes 1,121,976,320 → 376,438,784 B` — exact accounting;
    `registered 636 → 634` (released identities stay as `fNeedsPagein` until resources are freed).
  - page-in **2 / 49,152 B / fail = 0** through CE; critical `UAF-DIAG write-after-free/double-free/panic`
    query empty.
  - reboot with 429 released / 634 registered: `bootguard.log` good, no new `Kernel-*.panic`, no hang.
- Controlled release of 429 backings and the subsequent clean reboot verify the
  `IOAccelVidMemoryList` shutdown fix in practice.

## Switches and safety

Most experimental behavior is default-off. On `main` (lease-default), `debug.nvaccel_vm_surface_lease` and `debug.nvaccel_vm_auto_release` compile as `1`, while high/low pressure watermarks stay `75`/`60` so idle reclaim only starts above 75% pressure and stops at/below 60%. Runtime sysctl changes reset to the compiled defaults across reboots.

| Sysctl / mechanism | Default | Meaning |
|---|---|---|
| `debug.nvaccel_vm_surface_lease` | `1` on `main` (`0` on tag `p4c-2026-12-25`) | Idle surface-VRAM import lease; only converts while NVRMFB pressure is at/above the high watermark (low-watermark hysteresis). Only use a build from the current safe/P4 branch tip; historical 3C12 `65de8e9` before the joint grace and list fixes was unsafe. |
| `debug.nvaccel_vm_auto_release` | `1` on `main` (`0` on tag `p4c-2026-12-25`) | P4: with `surface_lease=1`, release idle surface backings when NVRMFB pressure is above the high watermark (5 s poll/throttle, hysteresis, existing guards). |
| `debug.nvrmfb_vram_pressure` | read-only | P4: 0..100 pressure = max(live VIDMEM grant bytes / total VRAM, BAR1 budget occupancy). |
| `debug.nvrmfb_vram_live_bytes` / `debug.nvrmfb_vram_total_bytes` | read-only | P4: live VIDMEM grant bytes (mapped + unmapped) and total VRAM from `VRAM,totalsize`. |
| `debug.nvrmfb_vram_pressure_high_pct` / `..._low_pct` | `75` / `60` | P4 root-only high/low pressure watermarks (percent, clamped by consumers). |
| `debug.nvaccel_vm_auto_release_passes` / `..._state` | read-only | P4 auto-release high-pressure passes and hysteresis state (0 low / 1 high). |
| `debug.nvaccel_vm_reclaim_backing` | `0` | Pressure-triggered idle backing release when a new VIDMEM grant is refused. |
| `debug.nvaccel_vm_release_idle` | root-only write | Manual one-pass idle backing release for controlled testing; read returns the last pass count. |
| `debug.nvaccel_vm_lazy_bar1` | `0` | Lazy BAR1 unmap/remap and pressure reclaim. |
| `debug.nvrmfb_vram_ce_zero` | `0` | CE zeroing for deferred (initially-unmapped) VIDMEM grants. |
| `debug.nvaccel_vm_sysmem_fallback` | `0` | Explicit sysmem fallback; `1`/`2` are testing modes, not for daily use. |
| `debug.nvrmfb_flip_latch` | `1` | Flip latch wait mode (default behavior). |
| `debug.nvrm_memdiag` | absent/`0` | Diagnostic-only builds; never leave the early `memdiag=1` diagnostic NVRM installed for daily use. |

`surface_lease=1` alone only drops the plugin's idle family-VRAM import; actual backing release needs
`debug.nvaccel_vm_reclaim_backing=1` under allocation pressure, a root manual
`debug.nvaccel_vm_release_idle=1`, or `debug.nvaccel_vm_auto_release=1` with `surface_lease=1`
(default on for `main`/lease-default, still pressure-gated at 75/60). Runtime sysctl changes do not persist across reboots. Plugin env knobs on P4 branches:
`NVMTL_SURF_VRAM_BATCH` (default 4, 1..64), `NVMTL_SURF_VRAM_IDLE_MS` (default 4000, clamped
100..3600000).

This is experimental work on one hardware configuration. Keep a known-good driver backup and a recovery
path, verify package `SHA256SUMS` before installing, and follow the upstream OpenCore/1401 guidance. Do
not modify EFI/OpenCore or reset NVRAM as part of driver testing.

## Build and tests

From the source tree:

```bash
/Users/will/.local/bin/python3.14 tools/run_all_tests.py
```

The firmware fetch test needs Python 3.14 (`compression.zstd`); the DLSS fetch fixture finds `zstd` in
`PATH`, `/opt/homebrew/bin`, `/usr/local/bin` or `$HOME/.local/bin`.

Accelerator builds must produce both macOS 15 and 26 variants whenever the VRAM ABI changes:

```bash
build/accel_build_all.sh kexts/NVRM <out>
```

`NVRM_VRAM_ABI_VERSION` is currently v4; NVRMFB and both NVAccel builds must come from the same tree.
The plugin build uses the Vulkan-Headers/plugin toolchain; custom installer packages are built outside
this repository and must pass `SHA256SUMS` verification before installation.

## Licensing and credits

This is an unofficial fork of [NullMoth Systems' driver](https://github.com/nullmoth/nvidia-macos-driver).
Upstream code and third-party components remain under their respective upstream licenses: upstream v3.4.1
files carry the PolyForm Noncommercial 1.0.0 license; newer upstream `main` is GPL-3.0-only from the
next release; translator is LGPL-3.0-or-later, NVK/Mesa changes are MIT, and other components keep their
notices. See upstream `LICENSE`, `NOTICE`, `licenses/`, `translator/`, `nvk/` and `vendor/`; nothing in
this fork relicenses upstream code.

Fork-specific original material that is not derived from upstream (for example this fork's README and
standalone documentation notes) is additionally released under **MITNC-1.0** (`LICENSE-MITNC-1.0`, SPDX
`LicenseRef-MITNC-1.0`), the MIT + NO CLAUDE License: MIT-style permissions excluding Anthropic, PBC,
its affiliates and Claude-branded systems. **MITNC-1.0 is source-available, not OSI open source.** It
does not replace or override the upstream license for files containing or derived from upstream code;
where upstream terms apply, they control. See `LICENSE-MITNC-1.0` for the full text.

The `620-rm-vblank-fallback.patch` originates from upstream PR #804 (Emilelu).
