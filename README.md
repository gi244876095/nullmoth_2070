# NullMoth NVIDIA Driver — RTX 2070 (TU106) / 256 MiB BAR1 fork

**Repository / 仓库**: <https://github.com/gi244876095/nullmoth_2070>

**Base / 基线**: upstream [`nullmoth/nvidia-macos-driver`](https://github.com/nullmoth/nvidia-macos-driver) **v3.4.1**; merged `upstream/main` **`9b26f25`** (2027-01-01, GPL-3.0-only from the next release)

**Current `main` / 当前主线**: p4c lease-default baseline (code `07a73e7`) + opt-in `-nvrmflip256` zero-copy flip for 256 MB BAR1 (code `78ff003`, merged 2026-12-26; default remains copy path without the boot-arg) + always-on P2 `#815` surface range guard (code `fea9265`, merged 2026-12-28) + merged `upstream/main` `9b26f25` (2027-01-01, merge commit `901e881`; GPL-3.0-only and upstream AIR/NVRMFB/NVMTL/NVENC fixes; current package `build/pkgroot-upstream-9b26f25` installed 2027-01-01, reboot verified 02:33:26 CST)；**2027-01-01 07:24 更新**：已并入批次 1 hotfix（#842/#850 revert）与批次 2 配置记录，见下方更新段落

**Languages / 语言**: [中文](#zh) · [English](#en)

---

<a id="zh"></a>

## 中文

这是 [NullMoth NVIDIA 驱动](https://github.com/nullmoth/nvidia-macos-driver) `v3.4.1` 的个人实验性 fork，记录并验证针对 **RTX 2070（TU106，8 GB，256 MiB BAR1）** + **macOS 26.7.3** 的 3C/3D 显存与 BAR1 优化、安全 surface VRAM lease 和压力门控回收。

当前 `main` 是已经在 RTX 2070 / 256 MiB BAR1 实机验证的 **p4c lease-default** 日常基准，并已并入 `dev/bar1-v341-flip256` 的 opt-in `-nvrmflip256`（2026-12-26）和 P2 `#815` surface range guard（`fea9265`，2026-12-28，始终启用）；2027-01-01 又通过 merge commit **`901e881`** 合入 `upstream/main` **`9b26f25`**（GPL-3.0-only、AIR runtime 导出隔离、NVRMFB/NVMTL/NVENC 等 60 个上游提交），且保留前述 fork 行为：不传 `-nvrmflip256` 时仍保持 copy path：
- 编译默认 `surface_lease=1`、`auto_release=1`，受默认 `high=75` / `low=60` 压力水位门控（只在显存压力达到高位时开始回收，降到低位后停止）；
- 其余实验开关默认关闭；
- `-nvrmflip256` 仅作为 opt-in：在未放置的 256 MB BAR1 上允许 `NVRM auto-go` 启用既有 NVAccel zero-copy flip 路径；仅在该机上通过 ESP boot-arg 启用，移除参数即回到 copy path；
- P2 surface range guard 默认开启（always-on，无开关）：插件的 private image upload/readback 在 host-page import 或 CPU copy 前校验映射范围，不可读写时跳过并记录 `G13` 日志，避免 Safari 在 Guard 区 SIGSEGV；
- 基于 `901e881` 的新包 `build/pkgroot-upstream-9b26f25` 已于 2027-01-01 02:18:58 安装（备份 `/Library/NullMoth/backup-20270101-021816.XhYlMx`）；已于 02:32:35 重启、02:33:26 `bootguard.log` good、无新 `Kernel-*.panic`，已重启验证通过；捆绑 AIR runtime `libLLVM.dylib` 用 LLVM 21.1.8 重建并通过 `build/check_air_runtime.py`；`Library/GPUBundles/nvmtl/libvulkan_nouveau.dylib` 也已用 Mesa `90a959eb` + 3.1 补丁链重建（含 `nvk-predload-width.patch`，signed `54bc08b1…a80e1c`，20,053,040 B，0 warnings，Vulkan 冒烟测试通过：RTX 2070 NVK TU106-A），于 2027-01-01 03:43:00 更新安装（备份 `/Library/NullMoth/backup-20270101-034256.EVQdhP`）；
- 这台机器验证环境：MacPro7,1、i5-13600K、单个 1920×1080@60 显示器、macOS 26.7.3。
- **2027-01-01 07:24 更新（批次 1 hotfix + 批次 2 配置）**：批次 1 移植 NVK weak-bind 构建期清理、#739 WindowServer QoS、#848 memory index、#843 空 command buffer inline、#741 HEVC/H.264 parser 局部化、#806 H.264 own pool；其中 #842/#850 managed-buffer 全量写回导致 Geekbench 7.1.2 Metal 从 82,186 降到 26,853/18,909，已在 `fix/batch1-revert-managed-writeback`（@ `23a1690`）revert 两提交并合入 `main`。当前安装 `build/pkgroot-batch1-hotfix1-20270101`（`NVMTLDriver` `d776fb1a…0ebf2`、`libnvencvt` `7ceaa946…8d368b`、NVK `78ae2dc0…af557`；2027-01-01 06:09 重启，07:23 bootguard good），Geekbench 7.1.2 Metal 恢复 **81,800**（基线 82,186，−0.47%），无 panic/G13。批次 2 已在 `/Library/GPUBundles/nvmtl/nvrm610.conf` 用户块持久化 `NVMTL_NVENCVT=1`（Turing 仅硬件解码；IINA HEVC/VP9 无花屏卡顿）与 `NVMTL_SURF_IMPORT_CACHE=1`（桌面/日志正常）。实验分支 `exp/highdelay-nvk-perf` 从当前 `main` 创建，用于独立评估 HighDelay MIT NVK 性能补丁（zcull/gdq-ada/nir-nak-opt 等），不影响当前稳定系统。

> 这是个人实验性 fork，不是官方发布。安装前请保留可回滚的旧驱动包，并遵循上游的 OpenCore/1401 安装与恢复说明。

### 核心设计与来源说明

**初始不常驻 BAR1（deferred / initially-unmapped grant）是本 fork 自己实现并验证的方案。**

- 关键提交：
  - `34137db`（2026-12-19）：KAPI 探针确认 `allocateMemory` 与 `mapMemory/unmapMemory` 相互独立；
  - `92a22aa`（2026-12-19）：3D-lite 延迟 BAR1 映射，可解除 live grant 的 kernel BAR1 映射并保留 RM handle/cookie/VRAM 对象；
  - `d2fe742`（2026-12-21）：3C8 新增 `NVRM_VRAM_REQ_DEFER_MAP`，NVAccel surface grant 默认 initially-unmapped；
  - `d6c95c3`（2026-12-22）：3C9 增加 CE 清零路径，不再需要临时 kernel BAR1 映射。
- `NVRM_VRAM_REQ_DEFER_MAP` 在官方 `v3.4.1` 中不存在，也没有从其他 fork 或 PR 拷贝代码。
- 设计思路来自 Linux NVIDIA 开源驱动的 aperture 模型（BAR1 是按需 CPU 映射，而不是每个 surface 的常驻 kernel 映射），并通过本机 NVKMS KAPI 探针独立实现。
- 2026-12-23 的 GitHub 调研发现 `pdlayer/nvidia-macos-driver` 有一个独立的相似实现（默认 `vram_unmap_bar1=1`、另带 `gUnmapPool`、预算按整卡 VRAM 计算）。那是后来发现的同类方案，**不是本 fork 的来源**；本 fork 没有采用其 `gUnmapPool` 或整卡预算公式。
- Turing RM vblank fallback（`6549f01`）来自上游 PR #804（Emilelu），在此明确署名。

### 为什么需要这个 fork

256 MiB BAR1 的显卡在长时间桌面使用后，WindowServer 和各个应用的 surface 会在 kernel BAR1 中积累大量映射。原本按 4K 固定预留 scanout 时：
- `display_bytes = 33,488,896 B`，surface budget 只有 `218,169,344 B`；
- 数小时后 IINA 的 16 MiB surface 请求开始出现 `mapMemory(KERNEL) failed` / `BAR1 full` / `FRAGMENTED`，视频播放会花屏。

本 fork 做了三件事：
1. 修正 BAR1 预算和 scanout/console 预留；
2. 把 VRAM 对象和 kernel BAR1 映射解耦：surface grant 默认不占 BAR1；
3. 增加压力门控的 surface lease / 自动 backing 回收，并在下次使用时通过 CE page-in 恢复。

### 分支

| 分支 | 内容 |
|---|---|
| `main` | **已验证的 p4c lease-default 基准 + opt-in `-nvrmflip256` + always-on P2 surface guard + 上游 `9b26f25` 合并**（原 `dev/bar1-v341-lease-default` `07a73e7` + `dev/bar1-v341-flip256` `78ff003` + P2 `fea9265`；merge commit `901e881` = fork `b3c380c` + `upstream/main` `9b26f25`）：基于 v3.4.1 的 3C/3D + P4 surface lease，编译默认 `surface_lease=1` / `auto_release=1`，受默认 `75/60` 水位门控；在未放置的 256 MB BAR1 上，不传 `-nvrmflip256` 仍走 copy path，传入后 `NVRM auto-go` 启用 zero-copy flip；P2 `#815` surface range guard 始终启用；许可证自上游 `9b26f25` 起为 GPL-3.0-only |
| `dev/bar1-v341-lease-default` | 已并入 `main`（`07a73e7`），保留为归档 |
| `dev/bar1-v341-lease-safe` | 已装机验证的安全 lease 分支：v3.4.1 3C/3D + 安全 surface-VRAM lease + `IOAccelVidMemoryList` 生命周期修复（代码至 `0bc7b1c`） |
| `dev/bar1-v341` | 早期 3C/3D 与 NVRM 诊断历史（早期 lease 已回退；不是安全 lease tip） |
| `dev/bar1-v341-ws-plugin` | P1 WindowServer 插件候选：PR #795 延迟 imported-page upload（`NVMTL_WS_DEFER`）和 PR #796 只读 private image（`NVMTL_WS_PRIVATE_NEW`）；默认关闭，短测通过 |
| `dev/bar1-v341-surface-guard` | P2 `#815` Safari 回读范围守卫，**已并入 `main`（`fea9265`，始终启用）**，原分支 `471663f` 保留为归档：host import / CPU copy 前检查 `mach_vm_region_recurse` 映射范围 |
| `dev/bar1-v341-metal-perf` | P3 Metal/WindowServer 性能第一批（`560a483`/`87f5cd9`/`d78d09d`）：AIR 哈希复用、WindowServer image pool、卷积诊断跳过；默认关闭，单变量验证无回归、无明确收益 |
| `dev/bar1-v341-metal-metadata` | P5 Metal metadata/binding cache 移植（基于 P3，`NVMTL_META_CACHE=1`，默认 off）：实测中位 +0.84%（噪声内），无明确收益/无回归，不合并，保留参考 |
| `dev/bar1-v341-flip256` | 已并入 `main`（代码 `78ff003`，分支文档 `9a9baed`），保留为归档：主机策略测试 `nvrm_flip_policy.h` + `tools/test_flip256_optin.py`；opt-in `-nvrmflip256` boot-arg 在未放置的 256 MB BAR1 上启用 zero-copy flip（默认仍 copy path）；RTX 2070 实测 0 refused/timeout/late、撕裂消失、IINA 60 presents/s |
| `fork/upstream-main` | 旧 `main` 归档（upstream `main`/`9b26f25` + fork README，`70ff214`），仅作上游同步参考 |

标签：`p4c-2026-12-25`（annotated，指向 `90ae8d8`，旧 default-off 线）、`archive/main-70ff214`（旧 main）。P1/P3/P5 是独立候选，不互相合并，也不并入 `main`；P2 已并入 `main` 并始终启用。仓库中未发布的本地路径、`DEBUG.md`、`plan.md`、U 盘包等仅属于作者本机记录。

### 已实现改动（基于 v3.4.1）

- **Phase 1/2 — 显示预算与 console park**
  - 小 BAR1 单头按实际模式预留 scanout，而不是固定按 4K 预留：
    `display_bytes 33,488,896 → 8,585,216 B`，surface budget `218,169,344 → 243,073,024 B`。
  - console 专用的 parked BAR1 块在第一次真实 modeset 后回收（`parked_bytes → 0`）。
  - 单头 4K 时预计 `display_bytes ≈ 33,488,896 B`、`budget ≈ 218,169,344 B`；4K 60Hz 与 120Hz 的 scanout 占用相同（120Hz 需 DP 1.4 + DSC）。
- **3D-lite — lazy BAR1 map/unmap**
  - surface grant 保留 RM handle/cookie/VRAM 对象，移除空闲 surface 的 kernel BAR1 映射，按需恢复（`nvUnmapVram` / `nvMapVram`，ABI v3）。
  - 手动与压力回收均通过对账验证；仅靠这一步仍未消除 16 MiB BAR1 碎片。
- **3C — 显式 sysmem fallback（仅 opt-in）**
  - ABI v4 分离 request/response flags，并为非 scanout 增加显式 `ALLOW_SYSMEM` fallback。
  - 强制 sysmem 最初导致共享 surface 花屏；修复方案是拒绝 sysmem grant 的 `surfvram` 共享，让插件走 private image + copy。`sysmem_fallback` 默认 **0**；`1`/`2` 只是测试模式，不要日常开启。
- **3C4-vblank — Turing RM vblank fallback（上游 PR #804）**
  - 移植 `620-rm-vblank-fallback.patch`（`6549f01`）：Turing `nvEvoC5` 没有 RG-semaphore vblank HAL，NVKMS 改为注册 RM 级 vblank 回调；本机从软件 timer fallback 切换到真实面板 vblank，IINA/窗口帧节奏改善。
- **3C5/3C6 — 放宽 pending gate 回收**
  - 移除 `nvSVPend` 对 lazy BAR1 回收的资格门控，同时保留 idle/scanout/pinned/type/surface-id 守卫；短测手动回收 36 grants/96,468,992 B，压力回收 11 grants/90,177,536 B。
- **3C7/3C8/3C9/3C10 — 容量、初始不映射 grant 与 CE 清零**
  - 16384 槽位分配表与 `NVVidMemory` 注册表，哈希查找、占用/峰值/高水位计数和 insert/drop 诊断。
  - **`NVRM_VRAM_REQ_DEFER_MAP`** 返回 initially-unmapped VIDMEM grant（`mapped_bytes = 0`），从源头移除 BAR1 预算/碎片拒绝；CPU/显示路径按需 remap。
  - Copy-engine 清零（`debug.nvrmfb_vram_ce_zero`）可在没有临时 kernel BAR1 映射的情况下清零 deferred grant；默认 off，已用 CE probe 和短测验证。
- **3C11/3C12 safe — 空闲 backing 释放、CE page-in 与插件 surface-VRAM lease**
  - NVAccel 在检查 RM `DupCount == 1` / `RefCount == 1`、非 scanout、类型、空闲、pending、GPU map 等守卫后，可释放空闲 surface backing；下次 import 时通过 copy engine 把权威 IOSurface pages 复制进新 VRAM 恢复（`nvaccel_vm_released`、`released_bytes`、`pagein`、`pagein_bytes`、`pagein_fail`）。
  - 插件侧 lease（`debug.nvaccel_vm_surface_lease`，`main` 编译默认 `1`，受压力门控；tag `p4c-2026-12-25` 为 `0`）：空闲 surface-VRAM wrapper 丢弃 family-VRAM import 并切换 private image；placed alias 与 imported buffer 在同一 grace horizon 下经一个 deferred grace node 退休（先销毁 image 再销毁 buffer），退休前重写 bindless descriptors 并保留 image attributes/refs/views。views、swizzle、MSAA、depth-like/不支持类型、sysmem、private image、scanout、busy/pending surface 不参与。
  - **`IOAccelVidMemoryList` 生命周期修复（`0bc7b1c`）**：idle reclaim 释放 backing 时，Apple 的 `IOAccelVidMemory` 仍处于 wired/listed 状态。page-in 路径不能再次调用 `IOAccelVidMemory::wire`（否则会在已链接节点上调用 `vidmem_wired → IOAccelVidMemoryList::addMemory`，留下悬空节点，关机 `unwireAllVidMemory` 时崩溃）。`NVVidMemory` 现在跟踪 `fBackingReleasedWired`，对这类 VM 直接走 `allocPhysical()` 恢复；只有 family-unwired/parked VM 才走 `wire()`。
- **P4 — 压力门控 lease / 自动 idle backing 回收（`main` 自 `07a73e7` 默认开启，默认水位 75/60）**
  - **Lease 统计/类型审计**：进程内原子计数 `attempt/ok/skip/fail`、`pageoff/pageoff_fail`、`relbytes`、`retire_leak`、attempt/import texture types 及 skip/fail 原因；lease=1 时在启动、每 60 tick 和 lease 状态变化时输出两行 `syslog(LOG_NOTICE)`（`surfvram lease stats` / `surfvram lease audit`）；lease=0 保持安静且不打印指针。
  - **批量/空闲/轮询控制**：空闲候选按最旧优先排序，每 tick 受 `NVMTL_SURF_VRAM_BATCH` 限制（默认 4，钳制 1..64）；`NVMTL_SURF_VRAM_IDLE_MS` 严格校验并钳制 100..3600000 ms（默认 4000）；skip/fail 的候选再等待一个 idle 间隔，避免旧 wrapper 占满 batch；lease=1 每 1 s 轮询，lease=0 每 5 s。
  - **NVRMFB 只读压力水位**：`debug.nvrmfb_vram_pressure`（0..100，取 live VIDMEM grant bytes / total VRAM 与 BAR1 budget occupancy 的较大者）、`debug.nvrmfb_vram_live_bytes`、`debug.nvrmfb_vram_total_bytes`，以及 root-only 可写水位 `debug.nvrmfb_vram_pressure_high_pct`（默认 75）/ `..._low_pct`（默认 60）；NVAccel 也通过 `nvVramPressure` 平台调用查询（`NVRM_VRAM_PRESSURE_ABI_VERSION 1`）。
  - **压力门控 lease**：插件只在压力达到/超过高水位时丢弃空闲 surface import，并用低水位滞回；缺少压力 sysctl 时保留 pre-P4 行为。
  - **自动 idle backing 释放**：`main` 上 `debug.nvaccel_vm_auto_release=1` 默认开启（tag `p4c-2026-12-25` 为 `0`）；需与 `surface_lease=1` 同时生效，周期性 utilization timer（5 s 节流）使用同一套压力滞回调用现有带守卫的 `nvVmReclaimIdleBackings`（RM refs、pending marks、scanout、GPU map、family try-lock、5 s idle 阈值），下次使用走已有 CE page-in 路径。计数：`nvaccel_vm_auto_release_passes`、`nvaccel_vm_auto_release_state`。
  - **Format-list alias 资格修复（`5f59bdf`）**：family-VRAM surface import 是带 format-view list 的 linear buffer alias（`_i.vfl != 0`）。早期 `c041ec5` 守卫拒绝 `_i.vfl`，导致 P4 首次短测全部 `skip=type`（`ok=0/pageoff=0`）。`_i.vfl` 是 format list，不是活跃 view；活跃 views 仍由 `_nviews`、`_swzView`、`_sampledDepthView`、`_tbView`、`_ownView` 守卫。已移除该错误守卫并加入回归/负控测试。
  - **下次使用时重新 import family VRAM + `relbytes` 修复（`2cf690c`）**：早期 P4 把空闲 wrapper 永久转为 private image，使长寿命 WindowServer/IINA/Terminal wrapper 一直走慢速 copy 路径（卡顿/显示异常）。现在 revoked wrapper 带 `_vramRevoked`，下次使用时（bind、render-pass attachment、view 创建或 CPU `replaceRegion`）重新创建 family-VRAM alias、切回共享路径、标记 surface tag 为当前、重写 bindless slot，并按同一 grace horizon 退休旧 private image。pending GPU write 阻止 re-import；若 import 被拒则保留 private image。新增 `reimport` / `reimport_fail` 审计计数，`relbytes` 现在在退休前记录 buffer 大小（之前总是 0）。
- **256 MB BAR1 zero-copy flip（opt-in `-nvrmflip256`，`78ff003`，合并自 `dev/bar1-v341-flip256`）**
  - `NVRM auto-go` 对未放置且小于 512 MB 的 BAR1 仍默认保留 copy path（`BAR1 not placed and below 512 MB`）；仅当 boot-arg `-nvrmflip256` 存在时，`nvrmFlipSmallBarAllowed()` 才放行该小 BAR1 分支，随后原有流程设置 `debug.nvaccel_iop_flip=1`、开启既有 NVAccel zero-copy flip 路径并发布 `nvrm-flip="on"`。
  - 策略头 `kexts/NVRM/nvrm_flip_policy.h` 由 `tools/test_flip256_optin.py` 在主机编译验证：无 boot-arg 的 256/64 MB 未放置 BAR1 保持 copy path，带 `-nvrmflip256` 放行小 BAR1，placed BAR1 与 ≥512 MB 不经过该策略；测试同时检查 `NVRM.cpp` 的 boot-arg/默认 fallback 门控。
  - 这是显式 opt-in：不带 `-nvrmflip256` 时行为不变；runtime 修改 `debug.nvaccel_iop_flip` 不跨重启，需用 ESP/OpenCore boot-arg 持久化（或出现异常时移除该参数回 copy path）。
- **P2 — `#815` surface range guard（`fea9265`，合并自 `dev/bar1-v341-surface-guard`，默认开启 / always-on）**
  - 针对 Safari 的 `nvmtlSurfaceOutDirtied:` → `nvmtl_vk_image_read` → `_platform_memmove` SIGSEGV：private image 回读目标落在 `PROT_NONE` Guard 区（issue #815；本地 `Safari-2026-12-28-041040.ips` 复现同一栈）。
  - `plugin/NVMTLObjects.m` 新增 `nvmtl_range_access` 与 `nvmtl_iosurface_range_access`：用 `mach_vm_region_recurse` 逐段验证 `nvmtlSurfaceIn` / `nvmtlSurfaceOutDirtied:` 在 host-page import 或 CPU copy 前传入的整个 plane tail 具有所需读/写保护；校验失败时跳过本次 upload/readback 并输出节流 `G13 surface-in/out: ... not a mapped readable/writable range` 日志，不再触发 SIGSEGV。
  - 该守卫**始终启用，无开关**；`tools/test_surface_range_guard.py` 编译生产 helper 并对 mmap/PROT_NONE guard 布局与正负控断言，`tools/test_surface_publication.py` 同步更新。它是防崩溃保护（无法保证被跳过的 surface 内容正确），不修复 surface 指针落入 Guard 区的根因。

### P4 驱动包

> 以下包路径、U 盘路径和 `/Library/NullMoth/backup-*` 是作者本机环境记录；源码构建和验证步骤见下文。

- **`lease-default`（基准包，`main` 的 lease-default 部分）**：`build/pkgroot-phase3c12-lease-default`（92 个文件通过 `SHA256SUMS` + `sums_complete.sh` + `check_package.sh`；codesign 校验通过；保留官方 3.4.1 Info.plist/CodeResources；VERSION `3.4.1`）；该包构建于 `07a73e7`，不含 `78ff003` 的 `-nvrmflip256` 门控，未带 boot-arg 时行为等同于 copy path。
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d`（17,397,200 B）
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7`（1,216,808 B）
  - NVAccel macOS 15 / Extensions: `dc4ff36c2e0b1fcfe3d56decb0a3fe3627b7cb5c0e65659f941d485e319330d0`（351,232 B）
  - NVAccel macOS 26: `e948fbf094f12bb21cb8cc0e026a3b2bb740c560dff3500d7a3327ac76e6f5ed`（353,760 B）
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b`（2,458,128 B）
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-default.tar.gz`（189,892,828 B，SHA256 `30853631dde379a6f1413dcff82fd17b68580df24b9efbfd1990ea0740dabf21`）
  - 最近重装 2026-12-25 23:34:24，23:36:02 boot good；备份 `/Library/NullMoth/backup-20261225-233424.lQHgaL`（含之前 P5 候选）。回滚到 default-off 线：重装 `build/pkgroot-phase3c12-lease-p4c`。
- **`lease-default-flip256`（上一实机测试包，`main` 含 `78ff003`，P2 安装前）**：`build/pkgroot-phase3c12-lease-default-flip256`（基于 `lease-default` 包，仅替换 NVRM；其余 kext 与上列哈希相同；92 文件校验通过，codesign 校验通过；VERSION `3.4.1`）。2026-12-26 03:38:58 安装，备份 `/Library/NullMoth/backup-20261226-033858.BWW8qn`；ESP 的 `EFI/OC/config.plist` 在 boot-args 末尾追加 `-nvrmflip256`（65107 B / SHA256 `05569e4bf581e137353e89c4a58d26d62710929aa5b31a1d3e4c1aa039bdc8f0`；原 65094 B/`67d4d77b…8ffa50f` 另存备份）。
  - NVRM `1792017c6afc239cb922e082d702493502436d8188586a9cf2ae11cbfdb0ac6d`（17,397,216 B，UUID `6CB0933C-D42B-3AF8-B61E-ED7A3DA4C428`）
  - USB 测试包 tarball：`/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-default-flip256.tar.gz`（189,893,233 B，SHA256 `a412e60e0db8173ce2cb06aea603cbe8400f10c1fea6576c58124eed6956ba02`，164 entries，2 symlinks）
  - 回滚：从 ESP/OpenCore 移除 `-nvrmflip256` 后重启即回 copy path；完整恢复旧驱动用该包 `uninstall.sh /Library/NullMoth/backup-20261226-033858.BWW8qn` 或重装 `lease-default`。
- **`upstream-9b26f25`（当前安装包，`main` @ `901e881` = fork + 上游 `9b26f25`；已安装并重启验证通过）**：`build/pkgroot-upstream-9b26f25`（从 `lease-default-flip256-surface-guard` 复制后替换 NVRM/NVRMFB/NVAccel/NVRMAGDC/NVMTLDriver/libnvencvt/air-runtime `libLLVM`/nvmtl/libvulkan_nouveau，插件 bundle deep ad-hoc 重签，许可证更新为 GPL-3.0-only；92 文件 `SHA256SUMS`/`sums_complete`/`check_package`/`check_kext_libraries`/runtime preflight/codesign 全通过；官方 3.4.1 Info.plist 保留；VERSION `3.4.1`）。
  - NVRM `1792017c6afc239cb922e082d702493502436d8188586a9cf2ae11cbfdb0ac6d`（17,397,216 B，与旧包相同）；NVRMFB `301a74e09055c44e0f45d2f1ae0fb8714d2bf9d9c971aaba8d3fd2bef26a0537`（1,225,840 B，新）；NVAccel macOS 15/包根 Extensions `dc4ff36c2e0b1fcfe3d56decb0a3fe3627b7cb5c0e65659f941d485e319330d0`（351,232 B）与 macOS 26 `e948fbf094f12bb21cb8cc0e026a3b2bb740c560dff3500d7a3327ac76e6f5ed`（353,760 B）与旧包相同；NVRMAGDC `50cbf34d39d0ebbf7f297db8e08d886fda68782abf7ce898cfe62b6ac0decf3a`（55,736 B）
  - 签名 NVMTLDriver `3d87e1cdd5e8ba37afdab71083842387d2e8b735a0ecfd8d0335ee5ef3fcb3a3`（2,462,752 B；未签 `9607c06acf2c8eb4e6c69234a616fc54cb6fd573f649e3f254a0b6d846f66fc4` 2,425,504 B，minos 15.0 / sdk 26.5，release 0 warnings）
  - libnvencvt.dylib `d56bb2829525f294b348cef51e8df9c2208ee049be848e3c2ebbfaefa0253efa`（584,848 B，已签名）；air-runtime/libLLVM.dylib `c7b010378e6e4d23c928155a9f9ac937ac8668c254d05b5e2b19782935a009b0`（30,319,360 B，LLVM 21.1.8 重建，通过 `check_air_runtime.py`）；libnvmtl_translate.dylib `035b5296dd0000b2af3a020d95d4bfb952b4a2eb9ab3ba62719de47a524fd5bf`（15,615,392 B，源码未变随深签更新）
  - **2027-01-01 02:18:58 CST 首次安装**（`INSTALL_RC=0`；备份 `/Library/NullMoth/backup-20270101-021816.XhYlMx`，旧 p2 包）；**2027-01-01 03:43:00 CST NVK 重建补装**（`INSTALL_RC=0`；备份 `/Library/NullMoth/backup-20270101-034256.EVQdhP`，最新 Undo：`sudo ./uninstall.sh /Library/NullMoth/backup-20270101-034256.EVQdhP`）；安装后磁盘哈希与包一致（含 libvulkan_nouveau `54bc08b1…`），插件 deep codesign 与 NVK codesign 通过，GPL 许可证已安装；**未改 EFI/OpenCore/boot-args/NVRAM**；2027-01-01 02:32:35 重启、02:33:26 `bootguard.log` good、无新 `Kernel-*.panic`，新 NVRMFB UUID `8930DA4E…` 已加载，全部关键哈希一致；保留 lease-default 默认值、`-nvrmflip256` 与 P2 guard
  - 主机测试 **322 passed / 0 failed / 1 skipped / 9 not run (332)**；许可证测试 0 failed；U 盘 tar `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-upstream-9b26f25.tar.gz`（158,246,290 B，SHA256 `58315cd28b34867f4479d67ebcd9aa88a8f5e4951936e7a211854b96a35f54fb`，164 entries / 2 symlinks / 无 AppleDouble），kit `NullMothRollback/upstream-9b26f25/`
  - 回滚：最新补装用 `sudo ./uninstall.sh /Library/NullMoth/backup-20270101-034256.EVQdhP` 恢复上一版（旧 NVK `aea0ff95…`）；完整回滚旧 p2 包用 `uninstall.sh /Library/NullMoth/backup-20270101-021816.XhYlMx` 或重装 `lease-default-flip256-surface-guard` / U 盘旧 tar（`740e5fc4…f055`）；详见 U 盘 `upstream-9b26f25/ROLLBACK.txt`
  - `libvulkan_nouveau.dylib` 重建：`build/build_nvk.sh` release **3.1**（Mesa `90a959eb` = mesa-26.3.0-rc3，OGKM `610.57.04`，LLVM 22.1.8，SPIRV-LLVM-Translator 22.1.6，SPIRV-Tools PR #5534 本地构建，rustc 1.101.0；0 warnings；含 `nvk-predload-width.patch`）；未签 `3818a338d275c33e1c17936e4968a1e578daf97aad3e3b8f3b711f3b76debb9d`（19,879,432 B），签名后 `54bc08b1d6314282d16c5a4bbd90e4421b9d40530281a948551fa45f54a80e1c`（20,053,040 B）；依赖仅系统库（`/usr/lib/libz.1.dylib`，无 LC_RPATH）；Vulkan 冒烟测试枚举 RTX 2070 (NVK TU106-A) api 1.4.363
- **`lease-default-flip256-surface-guard`（上一安装包 / 当前回滚目标，`main` 含 `78ff003` + P2 `fea9265`）**：`build/pkgroot-phase3c12-lease-default-flip256-surface-guard`（从 `lease-default-flip256` 复制，仅替换/非 deep ad-hoc 重签 `NVMTLDriver.bundle`，NVRM/NVRMFB/NVAccel 与 `lease-default-flip256` 相同；92 文件校验通过，codesign 校验通过；VERSION `3.4.1`）。
  - 签名 NVMTLDriver `6c9143150b2b8c486dca51892146163c54bb6ad37f48f3661992fbff624411e1`（2,458,368 B；与 2026-12-25 已验证的 P2 插件二进制相同；未签 `b7e8802b9d13b033f6e6dcd80a6ee083b6a108283b9f4652ca6d87bcc107b630`，2,421,144 B，minos 15.0）
  - 官方 Info.plist `a40b634f…f300a` 与 CodeResources `616b3fc6…20b` 保持不变；`NVRM` 仍为 `1792017c…`（保留 `-nvrmflip256`）与 lease-default 默认值
  - **2026-12-28 07:20:43 安装**（备份 `/Library/NullMoth/backup-20261228-072043.YxtcJF`，Undo：`sudo ./uninstall.sh /Library/NullMoth/backup-20261228-072043.YxtcJF`）；07:22:29 重启，07:23:20 `bootguard.log` good、无新 panic；加载插件 `6c914315…`，NVRM `1792017c…`（UUID `6CB0933C…`）、NVRMFB `7dcb0bb8…`、NVAccel `e948fbf0…` 不变；`nvrm-flip="on"`、`debug.nvaccel_iop_flip=1`、`debug.nvaccel_iop_flips=4636`（07:24）、`iop_fail`/`flip_refused`/`async_refused=0`；启动后暂无 `G13 surface` 拦截日志，Safari 实际使用仍待持续观察
  - 现已安装并默认启用；回滚可重装 `lease-default-flip256`（或按 `flip256-test/ROLLBACK.txt` / `p2-surface-guard/ROLLBACK.txt` 恢复旧包）
- **`p4c`（上一个已验证包，default-off）**：`build/pkgroot-phase3c12-lease-p4c`（92 文件校验相同流程；官方 Info/CodeResources 保留；VERSION `3.4.1`）。
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d`（17,397,200 B）
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7`（1,216,808 B）
  - NVAccel macOS 15 / Extensions: `ff8ed9efd78956f4044887c86a62fda35a4210b8c5d63f4cf3e16d4462bf6005`（351,232 B）
  - NVAccel macOS 26: `c1eed9a088ff38b9cf238acf6502a6d4d08fb4719992e876a7e88325fad95844`（353,760 B）
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b`（2,458,128 B；unsigned build `ee82d852…72ba`）
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-p4c.tar.gz`（189,892,268 B，SHA256 `36834d327d162eeec976a059ca5fe75ad537334d42900b54da1b9f9b84614c29`，164 entries，2 symlinks）
  - 2026-12-24 17:52:30 安装，备份 `/Library/NullMoth/backup-20261224-175230.aN9i3K`（含 `p4b`）；safe2 备份 `/Library/NullMoth/backup-20261224-093312.50Czto` 仍为 safe2 回滚目标。
- **历史**：`p4`（`build/pkgroot-phase3c12-lease-p4`）已装并验证基线，但所有 lease 尝试 `skip=type`（已在 `5f59bdf` / `p4b` 修复）；`p4b` 仅开 lease 时把 IINA/终端 wrapper 变成永久 private copy，导致卡顿/显示异常（已在 `2cf690c` / `p4c` 修复）。旧包已废弃，不要在 `p4`/`p4b` 上启用 lease。

### 已实机验证结果（RTX 2070 TU106，macOS 26.7.3）

- 主机测试：已装安全分支 Python 3.12 为 `310 passed / 2 existing zstd dependency failures / 1 skip / 9 not run (322)`；当前 `main` @ `901e881`（lease-default + opt-in `-nvrmflip256` + always-on P2 surface guard + 上游 `9b26f25` 合并，Python 3.14.6，含 zstd path 修复）为 **`322 passed / 0 failed / 1 skip / 9 not run (332)`**；NVRM（含策略测试）、P2 guard、插件、NVRMFB、NVAccel（macOS 15/26）构建 0 warnings。
- **P4 硬件验证（p4c，插件 `d5f9357c…467b`）**
  - Lease-only（`high=1/low=0`、`surface_lease=1`、`auto_release=0`）：WindowServer `ok=1235`、`reimport=1106`、`skip=0`、`fail=0`、`reimport_fail=0`、`retire_leak=0`；OpenCode `39 ok/29 reimport`；Terminal `41 ok/18 reimport`；IINA `10 ok/3 reimport`（此前有活跃阶段）。无卡顿或显示异常。
  - Auto release（`auto_release=1`）：`passes=88`、`state=1`、`released=17` / `207,159,296 B`、`pagein=3` / `22,487,040 B`、`release_fail=0`、`pagein_fail=0`、`pressure=4`；CE page-in 恢复 surface 363（16,588,800 B，6311 µs）和 surface 420（2,949,120 B，1150/1163 µs）；后续自动释放（64 KiB、4.5 MiB、4 MiB）全部成功。无卡顿或显示异常。
  - 恢复默认并重启：17 released + 3 page-in backing 关机路径通过；`bootguard.log` 2026-12-25 04:34:07 good；无新 Kernel panic（仅旧 `2026-12-24-045620`、`2026-12-22-094843`）；默认 `surface_lease=0`、`auto_release=0`、`high=75`、`low=60`、`released=0`、`pagein=0`、`pressure=1`。
  - **p4c 保持 opt-in / 默认关闭**：正常压力约 1–6%，低于默认 75/60 水位，不主动触发；当前 `main`（lease-default 基线部分）编译默认开启但同样受 75/60 压力门控。
- **Lease-default 基准验证（`main`，插件 `d5f9357c…467b`，编译默认开启）**
  - 安装 `build/pkgroot-phase3c12-lease-default` 于 2026-12-25 19:46:28，并于 23:34:24 重装（最新备份 `/Library/NullMoth/backup-20261225-233424.lQHgaL`）；`bootguard.log` 19:48:26 与 23:36:02 good，无新 Kernel panic（仅旧 `2026-12-24-045620`、`2026-12-22-094843`）。
  - 默认值核对：`surface_lease=1`、`auto_release=1`、`high=75`、`low=60`、`pressure=2`、`auto_release_passes=0`、`auto_release_state=0`、`released=0`、`pagein=0`；`/Library/GPUBundles/nvmtl/nvrm610.conf` 保持原始 5 行。正常压力约 1–6% 低于 60/75，所以默认开启的自动回收处于待命状态；当前 `mapped=0`、`unmapped=230,686,720 B`。
- **256 MB BAR1 zero-copy flip opt-in 验证（`-nvrmflip256`，2026-12-26）**
  - **运行时探针**（原 lease-default NVRM，运行时 `debug.nvaccel_iop_flip=1`，不改驱动/EFI）：两次 20 s 分别 `iop_flips +1229` / `+1162`，`flip_refused`/`async_refused`/`flip_latch_timeouts`/`flip_latch_late`/`vram_refused_*` 全 0；内核 `present stats` 0 missed/skipped，用户确认撕裂消失。
  - **抖音 30 s A/B**（相同播放中，只切 `debug.nvaccel_iop_flip`）：copy path `59.53 presents/s`、stdev `2.92 ms`、max `48.16 ms`、>25 ms `37` 次（2.1%）；flip=1 `59.97 presents/s`、stdev `2.06 ms`、max `34.12 ms`、>25 ms `4` 次（0.23%）、>35 ms 0；两侧驱动 `present stats` 0 missed/skipped，`refused/timeout/late=0`。
  - **IINA 30 s**：copy path `59.23 presents/s`、stdev `7.55 ms`、p95 `26.76 ms`、>25 ms `17.4%`；运行时 flip=1 时为 42.2 presents/s（当时有后台/新进程活动，内核 present stats 0 missed/skipped，非驱动丢帧）；**boot-flip** 后为 `60.06 presents/s`、stdev `2.14 ms`、p95 `18.62 ms`、p99 `20.43 ms`、>25 ms `0.29%`、0 missed/skipped，用户确认撕裂消失、更流畅。
  - **Boot-flip 实机验证**：2026-12-26 03:42:43 重启（ESP boot-arg `-nvrmflip256`，已装 `lease-default-flip256` 的 NVRM）；`auto-go: -nvrmflip256 set ...`、`nvrm-flip="on"`、`debug.nvaccel_iop_flip=1`；04:08 时 `iop_flips=60350` 且持续增长，`iop_fail`/`flip_refused`/`async_refused`/`surface_gpu_timeouts`/`flip_latch_timeouts`/`flip_latch_late`/`vram_refused_*` 全 0；`bootguard.log` 03:43:37 good、无新 Kernel panic（仅旧 `2026-12-24-045620`、`2026-12-22-094843`）。
  - **抖音 boot-flip 说明**：boot-flip 采样为 `41.4 presents/s`、间隔 16/33 ms 两簇、max `63.1 ms`，但内核 0 missed/skipped、驱动 refused/timeout/fail 全 0；该段抖音进程 CPU 约 54%（copy path 约 30%）、内容/提交节奏不同，WindowServer 按内容提交 flip，不能直接与 copy path 的 59.5 presents/s 对比或据此判定变差。驱动侧零丢帧/拒绝，观感正常且撕裂消失。
  - 完整数据：`reports/iop-pacing/COMPARISON-FLIP-20261226.md`（作者本机记录；U 盘同步副本 `NullMothRollback/flip256/COMPARISON-FLIP-20261226.md`）。
- **P2 surface range guard 验证（`fea9265`，默认开启）**
  - 2026-12-28 Safari 崩溃 `Safari-2026-12-28-041040.ips`：`nvmtl.execution` 队列在 `nvmtlSurfaceOutDirtied:` → `nvmtl_vk_image_read` → `_platform_memmove` 写入 `Guard` 区（`0x3372a1000–0x337300000`，`---/---`）触发 SIGSEGV；当时加载的插件为 `d5f9357c…467b`（不含 P2）。该签名与 issue #815 一致，P2 的 `G13 surface-out` 守卫正是拦截此路径。
  - 主机：`test_surface_range_guard.py`（真实 mmap/PROT_NONE guard 模型与负控）及 `test_surface_publication.py` 通过；全量 **315 passed / 0 failed / 1 skip / 9 not run (325)**；release 插件构建 0 warnings、minos 15.0，未签 `b7e8802b…b630`、签名后 `6c914315…11e1`（与历史 P2 插件字节相同）。
  - 历史实机验证（2026-12-25，`pkgroot-phase3c12-surface-guard`，插件 `6c914315…11e1`）：07:53:28 安装、08:10:19 boot good、无新 panic；Safari 使用无崩溃、无 G13 guard 触发、用户反馈没有问题。
  - **合并包实机验证（2026-12-28）**：`lease-default-flip256-surface-guard` 于 07:20:43 安装（备份 `/Library/NullMoth/backup-20261228-072043.YxtcJF`），07:22:29 重启，07:23:20 `bootguard.log` good、无新 panic；插件 `6c914315…`（CDHash `be028843…f2e`）、NVRM `1792017c…`（UUID `6CB0933C…`）、NVRMFB `7dcb0bb8…`、NVAccel `e948fbf0…` 核对一致；`nvrm-flip="on"`、`debug.nvaccel_iop_flip=1`、`debug.nvaccel_iop_flips=4636`（07:24）、`iop_fail`/`flip_refused`/`async_refused=0`；无 `G13 surface` 拦截日志，无新 panic；Safari 实际使用继续观察。
- **上游 `9b26f25` 合并包验证（2027-01-01，已安装并重启验证通过）**：
  - `main` @ `901e881`（merge commit，父 `b3c380c` + `upstream/main` `9b26f25`；`origin/main` 仍 `b3c380c`，本地领先 61 未 push）；主机测试 **`322 passed / 0 failed / 1 skip / 9 not run (332)`**（Python 3.14.6）；许可证测试 `tools/test_package_licenses.py` 0 failed；NVRM/NVRMFB/NVAccel（macOS 15/26）/NVRMAGDC/release 插件/`libnvencvt` 构建 0 warnings。
  - 新包 `build/pkgroot-upstream-9b26f25`：92 文件校验（`SHA256SUMS`、`sums_complete`、`check_package`，AIR runtime 通过 `check_air_runtime.py`）、13 kext 依赖检查、runtime preflight 26.7.3 rc=0、插件 `codesign --verify --deep --strict` 全通过；关键哈希见上方 P4 驱动包。
  - 2027-01-01 02:18:58 CST 安装（`INSTALL_RC=0`，备份 `/Library/NullMoth/backup-20270101-021816.XhYlMx`）；磁盘哈希已核对；未改 EFI/OpenCore/boot-args/NVRAM；**2027-01-01 02:32:35 重启、02:33:26 `bootguard.log` good、无新 panic，已重启验证通过**：新 NVRMFB `8930DA4E-2D8B-3EFA-A61A-2839F604EBCF` 加载，`debug.nvrmfb_vram_pressure_high_pct/low_pct=75/60`、`surface_lease/auto_release/iop_flip=1/1/1`、`nvrm-flip="on"`、`iop_flips` 持续增长且 `flip_refused=0`、present stats 60/s 0 skipped、无 `G13 surface` guard 日志。U 盘 tar + kit 已同步（`upstream-9b26f25/`）。**NVK 重建补装（2027-01-01 03:43:00 CST，`INSTALL_RC=0`，备份 `/Library/NullMoth/backup-20270101-034256.EVQdhP`）**：`libvulkan_nouveau.dylib` 更新为 signed `54bc08b1d6314282d16c5a4bbd90e4421b9d40530281a948551fa45f54a80e1c`（20,053,040 B），安装后与包一致、codesign 通过；Vulkan 冒烟测试通过（RTX 2070 NVK TU106-A，api 1.4.363）；`nvk-predload-width.patch` 已编入。
- **P1/P3/P5 候选（2026-12-25，独立 `dev/*` 分支，不合并）**
  - P1 `dev/bar1-v341-ws-plugin`：08:24:14 安装，08:27:02 boot good，插件 `47d275be…3d62`；`NVMTL_WS_DEFER=1`（08:31:24 boot good）与 `NVMTL_WS_PRIVATE_NEW=read`（08:37:49 boot good）短测通过。
  - P3 `dev/bar1-v341-metal-perf`：08:46:33 安装，08:49:05 boot good，插件 `9d483acb…3ea27`；所有默认关闭开关验证：AIR hash reuse Geekbench Metal 中位 22,683 vs 基线 22,814（无收益/无回归），WindowServer image pool `ws` 桌面短测正常，nvconv diagnostic skip 安静时中位 22,682（无回归）。
  - P5 `dev/bar1-v341-metal-metadata`（基于 P3）：22:34:14 安装，22:37:05 boot good，插件 `19c6bac5…fb1f0e`；Geekbench Metal 默认 off 中位 22,654，`NVMTL_META_CACHE=1` 中位 22,844（+0.84%，噪声内），`META+AIR` 中位 22,846，`NVMTL_ADDR_TEX_VERIFY=1` 无 FAILED；无明确收益/无回归，不合并，已回滚到 lease-default。
  - Face Detection 子项为 0 是既有 NVMTL/NVK Metal ML 输出与 CPU TFLite 参考偏差 >1e-4，不是 P1/P2/P3/P5 引入。
- NVAccel macOS 15/26 构建 0 warnings / 0 link warnings（VRAM ABI v4）。
- 长期 `surface_lease=1` 观察（约 2 小时+ 常规 IINA/浏览器/窗口负载）：`refused_budget/rm/frag = 0`、`table_highwater = 0`、`dropped = 0`，无新 kernel panic/UAF；`surface_gpu_timeouts` 与 max wait 未增长；`flip_latch_timeouts/late = 0`。
- 正常修复包受控释放：
  - 释放 **429 个空闲 surface backing / 745,537,536 B（约 711 MiB）**，`release_fail = 0`（`skipped_refs = 130`、`skipped_pending = 50`）。
  - `live 629 → 200`，`bytes 1,121,976,320 → 376,438,784 B`（精确对账）；`registered 636 → 634`（释放后的 identity 以 `fNeedsPagein` 保留，直到资源被释放）。
  - 通过 CE page-in **2 个 / 49,152 B / fail = 0**；关键 UAF 查询 `write-after-free/double-free/panic` 为空。
  - 429 released / 634 registered 重启：`bootguard.log` good、无新 `Kernel-*.panic`、无卡死。
- 429 个 backings 的受控释放及随后干净重启，实际验证了 `IOAccelVidMemoryList` 关机修复。

### 开关与安全

大多数实验行为默认关闭。当前 `main` 的 lease-default 基线部分上 `debug.nvaccel_vm_surface_lease` 和 `debug.nvaccel_vm_auto_release` 编译为 `1`，但高低压力水位保持 `75`/`60`：只有压力达到 75% 以上才进入回收态，降到 60% 以下退出；运行期修改的 sysctl 重启后恢复编译默认值。`-nvrmflip256` 是独立的 opt-in flip 开关，不改变 lease 水位。P2 surface range guard 始终启用，没有 sysctl 或环境变量开关。

| Sysctl / 机制 | 默认值 | 含义 |
|---|---|---|
| `debug.nvaccel_vm_surface_lease` | `main` 为 `1`（tag `p4c-2026-12-25` 为 `0`） | 空闲 surface-VRAM import lease；只在 NVRMFB 压力达到/超过高水位时转换（低水位滞回）。只使用当前 safe/P4 tip 构建；历史 3C12 `65de8e9` 在联合 grace/list 修复前不安全 |
| `debug.nvaccel_vm_auto_release` | `main` 为 `1`（tag `p4c-2026-12-25` 为 `0`） | P4：配合 `surface_lease=1`，在压力高于高水位时释放空闲 surface backing（5 s 轮询/节流、滞回、既有守卫） |
| `debug.nvrmfb_vram_pressure` | 只读 | P4：0..100，取 live VIDMEM grant bytes / total VRAM 与 BAR1 budget occupancy 的较大者 |
| `debug.nvrmfb_vram_live_bytes` / `debug.nvrmfb_vram_total_bytes` | 只读 | live VIDMEM grant bytes（mapped + unmapped）与来自 `VRAM,totalsize` 的总 VRAM |
| `debug.nvrmfb_vram_pressure_high_pct` / `..._low_pct` | `75` / `60` | P4 root-only 高低压力水位百分比（使用方钳制） |
| `debug.nvaccel_vm_auto_release_passes` / `..._state` | 只读 | P4 自动释放高压 pass 计数与滞回状态（0 low / 1 high） |
| `debug.nvaccel_vm_reclaim_backing` | `0` | 新 VIDMEM grant 被拒时触发空闲 backing 释放并重试 |
| `debug.nvaccel_vm_release_idle` | root-only 写 | 手动执行一次空闲 backing 释放（受控测试）；读为上次 pass 计数 |
| `debug.nvaccel_vm_lazy_bar1` | `0` | lazy BAR1 unmap/remap 与压力回收 |
| `debug.nvrmfb_vram_ce_zero` | `0` | 对 deferred（initially-unmapped）VIDMEM grant 使用 CE 清零 |
| `debug.nvaccel_vm_sysmem_fallback` | `0` | 显式 sysmem fallback；`1`/`2` 是测试模式，不用于日常 |
| `debug.nvrmfb_flip_latch` | `1` | Flip latch 等待模式（默认行为） |
| `debug.nvaccel_iop_flip` | runtime `0`；`main` NVRM 带 `-nvrmflip256` 开机时由 `auto-go` 设为 `1` | NVAccel IOP zero-copy scan-out flip 开关；`nvrm-flip="on"` 表示 auto-go 已放行并设置成功。开机值由 boot-arg 决定，不单独跨重启保留 |
| `-nvrmflip256` (boot-arg) | 无（默认 copy path） | `main` 的 opt-in（`78ff003`）：仅对未放置且 `<512 MB` 的 BAR1 放行既有 zero-copy flip 路径；placed BAR1 或 ≥512 MB 不经过该策略。RTX 2070 256 MB 实测：运行时探针 `+1229 flips/20 s`、0 refused/timeouts、撕裂消失；boot 后 `nvrm-flip="on"`、IINA `60.06 presents/s`（stdev `2.14 ms`、0 missed/skipped）、抖音 0 missed/skipped/timeout；完整异常计数全 0。移除 boot-arg 即回 copy path |
| `debug.nvrm_memdiag` | 无/`0` | 仅诊断构建；不要把早期 `memdiag=1` 诊断 NVRM 留在日常系统 |

`surface_lease=1` 只负责丢掉插件的空闲 family-VRAM import；真正释放 backing 需要在新分配受压力拒绝时 `debug.nvaccel_vm_reclaim_backing=1`、root 手动 `debug.nvaccel_vm_release_idle=1`，或 `surface_lease=1` 配合 `debug.nvaccel_vm_auto_release=1`（`main`/lease-default 默认开启，仍受 75/60 压力门控）。运行期 sysctl 不跨重启保留。P4 分支插件环境变量：`NVMTL_SURF_VRAM_BATCH`（默认 4，1..64）、`NVMTL_SURF_VRAM_IDLE_MS`（默认 4000，钳制 100..3600000）。

这是单一硬件配置上的实验性工作。请保留已知可用驱动备份和恢复路径，安装前校验包 `SHA256SUMS`，并遵循上游 OpenCore/1401 指引；驱动测试不要修改 EFI/OpenCore 或 Reset NVRAM。

### 构建与测试

源码树中运行：

```bash
/Users/will/.local/bin/python3.14 tools/run_all_tests.py
```

firmware fetch 测试需要 Python 3.14（`compression.zstd`）；DLSS fetch fixture 会在 `PATH`、`/opt/homebrew/bin`、`/usr/local/bin` 或 `$HOME/.local/bin` 查找 `zstd`。

只要改动 VRAM ABI，Accelerator 必须同时构建 macOS 15 和 26 两个版本：

```bash
build/accel_build_all.sh kexts/NVRM <out>
```

当前 `NVRM_VRAM_ABI_VERSION` 为 v4；NVRMFB 与两个 NVAccel 必须来自同一源码树。插件构建需要 Vulkan-Headers/plugin 工具链；自定义安装包在仓库外构建，安装前必须通过 `SHA256SUMS` 校验。

### 许可证与致谢

本仓库是 [NullMoth Systems 驱动](https://github.com/nullmoth/nvidia-macos-driver) 的非官方 fork。上游代码与第三方组件保留各自上游许可证：当前 `main`（已合并 upstream `9b26f25`）及基于它构建的新包按上游提交 `9b26f25` 使用 **GPL-3.0-only**（from the next release；新包 `licenses/NullMoth-LICENSE-GPL-3.0.txt` 已随包安装并移除 PolyForm 文件）；历史 upstream v3.4.1 发布及旧 fork 包（含 p2 回滚包）仍保留其 **PolyForm Noncommercial 1.0.0** 文本；translator 为 LGPL-3.0-or-later，NVK/Mesa 改动为 MIT，其他组件保留各自 notices。详见上游 `LICENSE`、`NOTICE`、`licenses/`、`translator/`、`nvk/` 与 `vendor/`；本 fork 不会重新许可上游代码。

本 fork 独立创作、非源自上游的材料（例如本 fork README 和独立文档说明）额外以 **MITNC-1.0**（`LICENSE-MITNC-1.0`，SPDX `LicenseRef-MITNC-1.0`）发布：MIT + NO CLAUDE License，MIT 风格许可但排除 Anthropic, PBC、其关联方及 Claude 品牌系统。**MITNC-1.0 是 source-available，不是 OSI 开源许可。** 它不替代或覆盖包含/源自上游代码的文件的上游许可；冲突时以上游条款为准。完整文本见 `LICENSE-MITNC-1.0`。

`620-rm-vblank-fallback.patch` 源自上游 PR #804（Emilelu）。

---

<a id="en"></a>

## English

This is a personal, experimental fork of
[nullmoth/nvidia-macos-driver](https://github.com/nullmoth/nvidia-macos-driver) based on **v3.4.1**.
It records and validates 3C/3D VRAM/BAR1 work, safe surface-VRAM leasing and pressure-gated reclaim on
an **RTX 2070 (TU106, 8 GB, 256 MiB BAR1)** system running **macOS 26.7.3**.

The current `main` is the hardware-validated **p4c lease-default** baseline plus the opt-in
`-nvrmflip256` zero-copy flip gate merged from `dev/bar1-v341-flip256` (2026-12-26), the always-on
P2 `#815` surface range guard merged on 2026-12-28 (`fea9265`), and `upstream/main` `9b26f25` merged on
2027-01-01 by merge commit `901e881` (GPL-3.0-only license, AIR runtime export isolation, NVRMFB/NVMTL/NVENC
upstream fixes; 60 upstream commits), keeping the fork's behavior:
- compiled defaults `surface_lease=1` and `auto_release=1`, pressure-gated by default `high=75` / `low=60`
  watermarks (reclaim starts at/above the high watermark and stops at/below the low watermark);
- every other experimental switch is default-off;
- `-nvrmflip256` is explicit opt-in: on an unplaced 256 MB BAR1 it lets `NVRM auto-go` enable the existing
  NVAccel zero-copy flip path; without the boot-arg the copy path remains;
- P2 surface range guard is always-on (no switch): plugin private-image upload/readback validates its mapped
  range before host-page import or CPU copy, and skips with a throttled `G13` log instead of faulting in a
  PROT_NONE guard region;
- package `build/pkgroot-upstream-9b26f25` (from `901e881`) was installed on 2027-01-01 02:18:58 CST
  (backup `/Library/NullMoth/backup-20270101-021816.XhYlMx`) and passed reboot validation on 2027-01-01
  (boot 02:32:35, `bootguard.log` good 02:33:26, no new `Kernel-*.panic`); its bundled AIR runtime
  `libLLVM.dylib` was rebuilt with LLVM 21.1.8 and passes `build/check_air_runtime.py`;
  `Library/GPUBundles/nvmtl/libvulkan_nouveau.dylib` was also rebuilt with Mesa `90a959eb` + the 3.1 patch
  chain including `nvk-predload-width.patch` (signed `54bc08b1…a80e1c`, 20,053,040 B, 0 warnings; Vulkan
  smoke test enumerates RTX 2070 NVK TU106-A), and installed at 03:43:00 CST with backup
  `/Library/NullMoth/backup-20270101-034256.EVQdhP`;
- validation machine: MacPro7,1, i5-13600K, single 1920×1080@60 display, macOS 26.7.3.
- **Update 2027-01-01 07:24 (batch 1 hotfix + batch 2):** batch 1 ported NVK weak flat-namespace bind cleanup, #739 WindowServer QoS, #848 memory index, #843 inline empty command buffers, #741 HEVC/H.264 local parser readers, and #806 H.264 own pool. #842/#850 managed-buffer writeback dropped Geekbench 7.1.2 Metal from 82,186 to 26,853 (18,909 CLI), so both commits were reverted in `fix/batch1-revert-managed-writeback` (@ `23a1690`) and merged into `main`. The installed package is `build/pkgroot-batch1-hotfix1-20270101` (`NVMTLDriver` `d776fb1a…0ebf2`, `libnvencvt` `7ceaa946…8d368b`, NVK `78ae2dc0…af557`; boot 06:09, bootguard 07:23 good), and Geekbench 7.1.2 Metal is back to **81,800** (baseline 82,186, -0.47%) with no panic/G13. Batch 2 persists `NVMTL_NVENCVT=1` (Turing hardware decode only; IINA HEVC/VP9 played cleanly) and `NVMTL_SURF_IMPORT_CACHE=1` in the `nvrm610.conf` user block. Experimental branch `exp/highdelay-nvk-perf` is cut from current `main` for isolated HighDelay MIT NVK performance patches (zcull/gdq-ada/nir-nak-opt etc.) without touching the stable system.

> This is a personal experimental fork, not an official release. Keep a known-good driver backup, verify
> package `SHA256SUMS` before installing, and follow the upstream OpenCore/1401 guidance.

### Core design and provenance

**Initially-unmapped (deferred) surface grants are an original design implemented and validated in this fork.**

- Key commits:
  - `34137db` (2026-12-19): KAPI probe confirmed `allocateMemory` and `mapMemory/unmapMemory` are independent;
  - `92a22aa` (2026-12-19): 3D-lite lazy BAR1 mapping, which removes a live grant's kernel BAR1 mapping while
    keeping its RM handle/cookie/VRAM object;
  - `d2fe742` (2026-12-21): 3C8 adds `NVRM_VRAM_REQ_DEFER_MAP`; NVAccel surface grants are initially unmapped by default;
  - `d6c95c3` (2026-12-22): 3C9 adds the CE zeroing path so no temporary kernel BAR1 mapping is needed.
- `NVRM_VRAM_REQ_DEFER_MAP` does not exist in upstream `v3.4.1`, and no code was copied from another fork or PR.
- The design was inspired by the Linux NVIDIA open driver's aperture model (BAR1 as an on-demand CPU mapping,
  not a permanent kernel mapping per surface) and implemented independently after the local NVKMS KAPI probes.
- GitHub research on 2026-12-23 found an independent, similar approach in `pdlayer/nvidia-macos-driver`
  (`vram_unmap_bar1=1` default-on for small BAR1, `gUnmapPool`, budget based on total VRAM). That project was
  discovered later and is **not** the source of this fork; this fork does not use its `gUnmapPool` or total-VRAM budget formula.
- The Turing RM vblank fallback (`6549f01`) originates from upstream PR #804 (Emilelu) and is credited here.

### Why this fork exists

On a 256 MiB BAR1 card, long-running desktop use accumulated many WindowServer/surface kernel BAR1 mappings.
The original fixed 4K scanout reserve left:
- `display_bytes = 33,488,896 B`, with a surface budget of only `218,169,344 B`;
- after hours of use, IINA 16 MiB surface requests failed with `mapMemory(KERNEL) failed` / `BAR1 full` /
  `FRAGMENTED`, and video playback could corrupt.

This fork addresses it in three layers:
1. fix the BAR1 budget and scanout/console reserve;
2. decouple VRAM objects from kernel BAR1 mappings — surface grants do not occupy BAR1 by default;
3. add pressure-gated surface lease / automatic idle backing release, restoring on next use through CE page-in.

### Branches

| Branch | Contents |
|---|---|
| `main` | **Validated p4c lease-default baseline + opt-in `-nvrmflip256` + always-on P2 surface guard** (formerly `dev/bar1-v341-lease-default` `07a73e7` + `dev/bar1-v341-flip256` `78ff003` + P2 `fea9265`): v3.4.1-based 3C/3D + P4 surface lease, compiled defaults `surface_lease=1` / `auto_release=1`, pressure-gated by default `high=75` / `low=60`; on an unplaced 256 MB BAR1 the copy path remains without `-nvrmflip256`, while the boot-arg lets `NVRM auto-go` enable zero-copy flip; P2 `#815` surface range guard is always-on |
| `dev/bar1-v341-lease-default` | Merged into `main` (`07a73e7`); kept as an archive |
| `dev/bar1-v341-lease-safe` | Installed/validated safe lease branch: v3.4.1-based 3C/3D work + safe surface-VRAM lease + `IOAccelVidMemoryList` lifetime fix (code through `0bc7b1c`) |
| `dev/bar1-v341` | Earlier 3C/3D and NVRM diagnostic history (reverted early lease; not the safe lease tip) |
| `dev/bar1-v341-ws-plugin` | P1 WindowServer plugin candidates: PR #795 deferred imported-page uploads (`NVMTL_WS_DEFER`) and PR #796 read-only private images (`NVMTL_WS_PRIVATE_NEW`, use `read`); default off, short hardware validation passed |
| `dev/bar1-v341-surface-guard` | P2 `#815` Safari readback guard (`mach_vm_region_recurse` range checks before host import/CPU copy); **merged into `main` (`fea9265`, always-on)**; original branch `471663f` kept as an archive |
| `dev/bar1-v341-metal-perf` | P3 Metal/WindowServer performance batch (`560a483`/`87f5cd9`/`d78d09d`): AIR hash reuse, WindowServer image pool, nvconv diagnostic skip; default off, single-variable validated (no regression; no clear gain) |
| `dev/bar1-v341-metal-metadata` | P5 Metal metadata/binding cache port on the P3 base (`NVMTL_META_CACHE=1`, default off): hardware A/B median +0.84% (within noise), no clear gain or regression; not merged, kept for reference |
| `dev/bar1-v341-flip256` | Merged into `main` (code `78ff003`, branch docs `9a9baed`); kept as an archive: host policy test `nvrm_flip_policy.h` + `tools/test_flip256_optin.py`. Opt-in `-nvrmflip256` boot-arg enables zero-copy scan-out flip on an unplaced 256 MB BAR1 (`NVRM auto-go` default stays copy path). Runtime probe and boot test on RTX 2070 256 MB: 0 refused/timeouts/late, tearing gone, IINA 60 presents/s |
| `fork/upstream-main` | Archive of previous `main` (upstream `main`/`9b26f25` + fork README, `70ff214`); upstream sync reference |

Tags: `p4c-2026-12-25` (annotated, at `90ae8d8`, earlier default-off line), `archive/main-70ff214` (previous `main`).
P1/P3/P5 are standalone candidates, not merged with each other or with `main`; P2 is merged into `main` and always-on. Local paths, `DEBUG.md`,
`plan.md` and USB package paths referred to below are the author's machine records.

### Implemented changes (based on v3.4.1)

- **Phase 1/2 — display budget and console park**
  - Small single-head BAR1 scanout reserve follows the actual mode instead of the 4K floor:
    `display_bytes 33,488,896 → 8,585,216 B`, surface budget `218,169,344 → 243,073,024 B`.
  - Console-only parked BAR1 blocks are retired after the first real modeset (`parked_bytes → 0`).
  - For a single 4K head, expected `display_bytes ≈ 33,488,896 B` and `budget ≈ 218,169,344 B`; 4K 60Hz
    and 120Hz use the same scanout allocation (120Hz requires DP 1.4 + DSC).
- **3D-lite — lazy BAR1 map/unmap**
  - Surface grants keep their RM handle/cookie/VRAM object while the kernel BAR1 mapping is removed for
    idle surfaces and restored on demand (`nvUnmapVram` / `nvMapVram`, ABI v3).
  - Manual idle reclaim and pressure reclaim were validated with exact mapped/unmapped accounting; this
    alone did not remove 16 MiB BAR1 fragmentation.
- **3C — explicit sysmem fallback (opt-in only)**
  - ABI v4 separates request/response flags and adds explicit `ALLOW_SYSMEM` fallback for non-scanout surfaces.
  - Forced sysmem initially corrupted shared surfaces; the fix refuses `surfvram` sharing of sysmem grants
    so the plugin uses a private image + copies. `sysmem_fallback` remains **0 by default**; modes `1`/`2`
    are testing modes and must not be left enabled for daily use.
- **3C4-vblank — Turing RM vblank fallback (upstream PR #804)**
  - Ported `620-rm-vblank-fallback.patch` (`6549f01`): Turing `nvEvoC5` has no RG-semaphore vblank HAL, so
    NVKMS registers an RM-level vblank callback. On this RTX 2070 it replaced the software timer fallback
    with the real panel vblank and improved IINA/window frame pacing.
- **3C5/3C6 — pending-gate reclaim**
  - Removed the `nvSVPend` eligibility gate for lazy BAR1 reclaim while preserving idle/scanout/pinned/
    type/surface-id guards; manual reclaim released 36 grants/96,468,992 B and pressure reclaim released
    11 grants/90,177,536 B in short validation.
- **3C7/3C8/3C9/3C10 — capacity, initial-unmapped grants and CE zeroing**
  - 16384-slot allocation and `NVVidMemory` registry tables with hash lookup, occupancy/peak/highwater
    counters and insert/drop diagnostics.
  - **`NVRM_VRAM_REQ_DEFER_MAP`** returns initially-unmapped VIDMEM grants (`mapped_bytes = 0`), removing
    the BAR1 budget/refusal problem at the source; CPU/display paths remap on demand.
  - Copy-engine zeroing (`debug.nvrmfb_vram_ce_zero`) zeros deferred grants without a temporary kernel
    BAR1 mapping; default off, validated with a CE probe and short tests.
- **3C11/3C12 safe — idle backing release, CE page-in and plugin surface-VRAM lease**
  - NVAccel can release an idle surface backing after checking RM `DupCount == 1` / `RefCount == 1`,
    non-scanout/type/idle/pending/GPU-map guards, and restore it on next import by copying the authoritative
    IOSurface pages into new VRAM through the copy engine (`nvaccel_vm_released`, `released_bytes`,
    `pagein`, `pagein_bytes`, `pagein_fail`).
  - Plugin-side lease (`debug.nvaccel_vm_surface_lease`, compiled default `1` on `main`; pressure-gated;
    `0` on tag `p4c-2026-12-25`): idle surface-VRAM wrappers drop their family-VRAM import and switch to a
    private image. The placed alias and imported buffer retire together through one deferred grace node
    under a single horizon (image destroyed before buffer); bindless descriptors are rewritten before
    retirement, and image attributes/refs/views are preserved. Eligibility excludes views, swizzles, MSAA,
    depth-like/unsupported types, sysmem, private images, scanout and busy/pending surfaces.
  - **`IOAccelVidMemoryList` lifetime fix (`0bc7b1c`)**: idle reclaim releases the backing while Apple's
    `IOAccelVidMemory` is still wired/listed. The page-in path must not call `IOAccelVidMemory::wire`
    again (it would call `vidmem_wired → IOAccelVidMemoryList::addMemory` on an already-linked node,
    leaving a dangling entry and crashing `unwireAllVidMemory` at shutdown). `NVVidMemory` now tracks
    `fBackingReleasedWired` and restores such a VM through `allocPhysical()` directly; only a
    family-unwired/parked VM goes through `wire()`.
- **P4 — pressure-gated lease / automatic idle backing release (compiled on by default on `main` since `07a73e7`; default watermarks 75/60)**
  - **Lease statistics/type audit**: process-local atomic counters `attempt/ok/skip/fail`,
    `pageoff/pageoff_fail`, `relbytes`, `retire_leak`, attempt/import texture types and skip/fail reasons;
    lease=1 logs two `syslog(LOG_NOTICE)` lines (`surfvram lease stats` / `surfvram lease audit`) at startup,
    every 60 ticks and on lease transitions; lease=0 stays quiet and no pointers are logged.
  - **Batch/idle/poll controls**: idle candidates are sorted oldest-first and capped per tick
    (`NVMTL_SURF_VRAM_BATCH`, default 4, clamped 1..64); `NVMTL_SURF_VRAM_IDLE_MS` is validated and clamped
    100..3600000 ms (default 4000); skipped/failed candidates wait another idle interval so an ineligible old
    wrapper cannot starve the batch; polling is 1 s while lease=1 and 5 s while lease=0.
  - **NVRMFB read-only pressure watermarks**: `debug.nvrmfb_vram_pressure` (0..100, max of live VIDMEM grant
    bytes / total VRAM and BAR1 budget occupancy), `debug.nvrmfb_vram_live_bytes`,
    `debug.nvrmfb_vram_total_bytes`, plus root-only writable `debug.nvrmfb_vram_pressure_high_pct` (default 75)
    and `..._low_pct` (default 60). NVAccel also queries the same data through the `nvVramPressure` platform
    call (`NVRM_VRAM_PRESSURE_ABI_VERSION 1`).
  - **Pressure-gated lease**: the plugin only drops idle surface imports while pressure is at/above the high
    watermark, with low-watermark hysteresis; a missing pressure sysctl keeps the pre-P4 fallback.
  - **Auto idle-backing release**: `debug.nvaccel_vm_auto_release=1` by default on `main` (`0` on tag
    `p4c-2026-12-25`); requires `surface_lease=1`. The periodic utilization timer (5 s throttle) applies the
    same pressure hysteresis and calls the existing guarded `nvVmReclaimIdleBackings` (RM refs, pending marks,
    scanout, GPU map, family try-lock, 5 s idle threshold); next use restores through the existing CE page-in
    path. Counters: `nvaccel_vm_auto_release_passes`, `nvaccel_vm_auto_release_state`.
  - **Format-list alias eligibility fix (`5f59bdf`)**: family-VRAM surface imports are linear buffer aliases
    with a format-view list (`_i.vfl != 0`). The early `c041ec5` revocation guard rejected `_i.vfl`, so the
    first P4 short test logged every attempt as `skip=type` (`ok=0/pageoff=0`). `_i.vfl` is a format list,
    not a live view; active views remain guarded by `_nviews`, `_swzView`, `_sampledDepthView`, `_tbView`
    and `_ownView`. The guard was removed and regression/negative-control tests were added.
  - **Next-use family-VRAM re-import + `relbytes` fix (`2cf690c`)**: the earlier P4 converted idle wrappers
    to private images permanently, which left long-lived WindowServer/IINA/terminal wrappers on the slow
    copy path (stutter and display glitches). Revoked wrappers now carry `_vramRevoked`; on next use (bind,
    render-pass attachments, view creation or CPU `replaceRegion`) they re-create the family-VRAM alias,
    swap image/buffer back, mark the surface tag current, rewrite the bindless slot and retire the old
    private image through the same grace horizon. Pending GPU writes block re-import; if the import is
    refused the private image remains as fallback. `reimport` / `reimport_fail` audit counters were added,
    and `relbytes` now captures the buffer size before retirement (previously always 0).
- **256 MB BAR1 zero-copy flip (opt-in `-nvrmflip256`, `78ff003`, merged from `dev/bar1-v341-flip256`)**
  - For an unplaced BAR1 below 512 MB, `NVRM auto-go` still keeps the copy path by default
    (`BAR1 not placed and below 512 MB`). Only when the `-nvrmflip256` boot-arg is present does
    `nvrmFlipSmallBarAllowed()` allow this small-BAR1 branch; the existing flow then sets
    `debug.nvaccel_iop_flip=1`, enables the NVAccel zero-copy flip path and publishes `nvrm-flip="on"`.
  - `kexts/NVRM/nvrm_flip_policy.h` is compiled and checked on the host by
    `tools/test_flip256_optin.py`: 256/64 MB unplaced BAR1 stays on the copy path without the boot-arg,
    `-nvrmflip256` allows small BAR1, and placed BAR1 or ≥512 MB does not use this policy; the test also
    checks the boot-arg/default-fallback gate in `NVRM.cpp`.
  - This is explicit opt-in: behavior is unchanged without `-nvrmflip256`; runtime `debug.nvaccel_iop_flip`
    changes do not survive a reboot, so persistence requires the ESP/OpenCore boot-arg (remove it to return
    to the copy path).
- **P2 — `#815` surface range guard (`fea9265`, merged from `dev/bar1-v341-surface-guard`, always-on / default enabled)**
  - Targets Safari's `nvmtlSurfaceOutDirtied:` → `nvmtl_vk_image_read` → `_platform_memmove` SIGSEGV, where a
    private-image readback destination lands in a `PROT_NONE` Guard region (issue #815; reproduced locally in
    `Safari-2026-12-28-041040.ips` with the same stack).
  - `plugin/NVMTLObjects.m` adds `nvmtl_range_access` and `nvmtl_iosurface_range_access`: before host-page
    import or CPU copy in `nvmtlSurfaceIn` / `nvmtlSurfaceOutDirtied:`, walk `mach_vm_region_recurse` over the
    full plane tail passed to the copy and require the needed read/write protection. On failure the upload or
    readback is skipped with a throttled `G13 surface-in/out: ... not a mapped readable/writable range` log
    instead of faulting.
  - The guard is **always-on with no switch**. `tools/test_surface_range_guard.py` compiles the production
    helper and checks mmap/PROT_NONE guard layouts plus positive/negative controls; `tools/test_surface_publication.py`
    is updated accordingly. It is crash mitigation (the skipped surface may be stale), not a fix for why a
    surface pointer reaches the Guard region.

### P4 packages

> The package, USB and `/Library/NullMoth/backup-*` paths below are records from the author's machine.
> Build and validation commands are documented below.

- **`lease-default` (baseline package, lease-default part of `main`)**: `build/pkgroot-phase3c12-lease-default` (92 files verified by
  `SHA256SUMS` + `sums_complete.sh` + `check_package.sh`; codesign verified; official 3.4.1
  Info.plist/CodeResources preserved; VERSION `3.4.1`). Built at `07a73e7`; it does not include the `78ff003`
  `-nvrmflip256` gate, and without the boot-arg its behavior equals the copy path.
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d` (17,397,200 B)
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7` (1,216,808 B)
  - NVAccel macOS 15 / Extensions: `dc4ff36c2e0b1fcfe3d56decb0a3fe3627b7cb5c0e65659f941d485e319330d0` (351,232 B)
  - NVAccel macOS 26: `e948fbf094f12bb21cb8cc0e026a3b2bb740c560dff3500d7a3327ac76e6f5ed` (353,760 B)
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b` (2,458,128 B)
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-default.tar.gz`
    (189,892,828 B, SHA256 `30853631dde379a6f1413dcff82fd17b68580df24b9efbfd1990ea0740dabf21`).
  - Latest reinstall 2026-12-25 23:34:24, boot good 23:36:02, backup
    `/Library/NullMoth/backup-20261225-233424.lQHgaL` (contains the earlier P5 candidate). Rollback to the
    default-off line: reinstall `build/pkgroot-phase3c12-lease-p4c`.
- **`lease-default-flip256` (previous installed test package, `main` including `78ff003`; before P2)**:
  `build/pkgroot-phase3c12-lease-default-flip256` (based on `lease-default`, replacing only NVRM; other kext
  hashes match the packages above; 92-file validation and codesign pass; VERSION `3.4.1`). Installed
  2026-12-26 03:38:58 with backup `/Library/NullMoth/backup-20261226-033858.BWW8qn`; ESP
  `EFI/OC/config.plist` boot-args append `-nvrmflip256` (65107 B / SHA256
  `05569e4bf581e137353e89c4a58d26d62710929aa5b31a1d3e4c1aa039bdc8f0`; original 65094 B/`67d4d77b…8ffa50f`
  backed up separately).
  - NVRM `1792017c6afc239cb922e082d702493502436d8188586a9cf2ae11cbfdb0ac6d` (17,397,216 B, UUID `6CB0933C-D42B-3AF8-B61E-ED7A3DA4C428`)
  - USB test tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-default-flip256.tar.gz`
    (189,893,233 B, SHA256 `a412e60e0db8173ce2cb06aea603cbe8400f10c1fea6576c58124eed6956ba02`, 164 entries, 2 symlinks)
  - Rollback: remove `-nvrmflip256` from ESP/OpenCore and reboot for the copy path; to restore the old driver
    fully, run this package's `uninstall.sh /Library/NullMoth/backup-20261226-033858.BWW8qn` or reinstall
    `lease-default`.
- **`upstream-9b26f25` (current installed package, `main` @ `901e881` = fork + upstream `9b26f25`; installed, reboot verified 02:33:26 CST)**:
  `build/pkgroot-upstream-9b26f25` (copied from `lease-default-flip256-surface-guard`, then replaced
  NVRM/NVRMFB/NVAccel/NVRMAGDC/NVMTLDriver/libnvencvt/air-runtime `libLLVM`/nvmtl/libvulkan_nouveau, deep ad-hoc re-signed the plugin
  bundle, updated licences to GPL-3.0-only; 92-file `SHA256SUMS`/`sums_complete`/`check_package`/
  `check_kext_libraries`/runtime preflight/codesign all pass; official 3.4.1 Info.plist preserved; VERSION `3.4.1`).
  - NVRM `1792017c6afc239cb922e082d702493502436d8188586a9cf2ae11cbfdb0ac6d` (17,397,216 B, identical to the
    previous package); NVRMFB `301a74e09055c44e0f45d2f1ae0fb8714d2bf9d9c971aaba8d3fd2bef26a0537` (1,225,840 B,
    new); NVAccel macOS 15 / package-root Extensions `dc4ff36c2e0b1fcfe3d56decb0a3fe3627b7cb5c0e65659f941d485e319330d0`
    (351,232 B) and macOS 26 `e948fbf094f12bb21cb8cc0e026a3b2bb740c560dff3500d7a3327ac76e6f5ed` (353,760 B)
    identical to the previous package; NVRMAGDC `50cbf34d39d0ebbf7f297db8e08d886fda68782abf7ce898cfe62b6ac0decf3a` (55,736 B)
  - Signed NVMTLDriver `3d87e1cdd5e8ba37afdab71083842387d2e8b735a0ecfd8d0335ee5ef3fcb3a3` (2,462,752 B; unsigned
    `9607c06acf2c8eb4e6c69234a616fc54cb6fd573f649e3f254a0b6d846f66fc4`, 2,425,504 B, minos 15.0 / sdk 26.5,
    release, 0 warnings)
  - libnvencvt.dylib `d56bb2829525f294b348cef51e8df9c2208ee049be848e3c2ebbfaefa0253efa` (584,848 B, signed);
    air-runtime/libLLVM.dylib `c7b010378e6e4d23c928155a9f9ac937ac8668c254d05b5e2b19782935a009b0`
    (30,319,360 B, rebuilt with LLVM 21.1.8, passes `check_air_runtime.py`); libnvmtl_translate.dylib
    `035b5296dd0000b2af3a020d95d4bfb952b4a2eb9ab3ba62719de47a524fd5bf` (15,615,392 B, code unchanged, hash
    updated by bundle deep signing)
  - **First installed 2027-01-01 02:18:58 CST** (`INSTALL_RC=0`; backup `/Library/NullMoth/backup-20270101-021816.XhYlMx`,
    old p2 package); **NVK rebuild reinstall 2027-01-01 03:43:00 CST** (`INSTALL_RC=0`; backup
    `/Library/NullMoth/backup-20270101-034256.EVQdhP`, latest undo
    `sudo ./uninstall.sh /Library/NullMoth/backup-20270101-034256.EVQdhP`); installed disk hashes match the
    package, plugin deep codesign passes, GPL licences installed; **EFI/OpenCore, boot-args and NVRAM were not
    changed**; rebooted 2027-01-01 02:32:35, `bootguard.log` good 02:33:26, no new `Kernel-*.panic`, new NVRMFB
    UUID `8930DA4E…` loaded and all key hashes match; lease-default defaults, `-nvrmflip256` and P2 guard retained
  - Host tests **322 passed / 0 failed / 1 skipped / 9 not run (332)**; licence test 0 failed; USB tarball
    `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-upstream-9b26f25.tar.gz` (158,246,290 B, SHA256
    `58315cd28b34867f4479d67ebcd9aa88a8f5e4951936e7a211854b96a35f54fb`, 164 entries / 2 symlinks / no
    AppleDouble), kit `NullMothRollback/upstream-9b26f25/`
  - Rollback: the latest NVK reinstall is undone with `sudo ./uninstall.sh /Library/NullMoth/backup-20270101-034256.EVQdhP`
    (restores the previous old-NVK package); full rollback to the old p2 package uses
    `uninstall.sh /Library/NullMoth/backup-20270101-021816.XhYlMx` or reinstall `lease-default-flip256-surface-guard` /
    the USB old tarball (`740e5fc4…f055`); see `upstream-9b26f25/ROLLBACK.txt` on the USB disk
  - `libvulkan_nouveau.dylib` rebuilt: `build/build_nvk.sh` release 3.1 (Mesa `90a959eb`, OGKM `610.57.04`,
    LLVM 22.1.8, SPIRV-LLVM-Translator 22.1.6, SPIRV-Tools PR #5534 local build, rustc 1.101.0; 0 warnings;
    `nvk-predload-width.patch` applied); unsigned `3818a338d275c33e1c17936e4968a1e578daf97aad3e3b8f3b711f3b76debb9d`
    (19,879,432 B); signed `54bc08b1d6314282d16c5a4bbd90e4421b9d40530281a948551fa45f54a80e1c` (20,053,040 B);
    system-only dependencies (`/usr/lib/libz.1.dylib`, no LC_RPATH); Vulkan smoke test enumerated RTX 2070
    (NVK TU106-A) api 1.4.363
- **`lease-default-flip256-surface-guard` (previous installed package / current rollback target, `main` including `78ff003` + P2 `fea9265`)**:
  `build/pkgroot-phase3c12-lease-default-flip256-surface-guard` (copied from `lease-default-flip256`, replacing
  and non-deep ad-hoc re-signing only `NVMTLDriver.bundle`; NVRM/NVRMFB/NVAccel match `lease-default-flip256`;
  92-file validation and codesign pass; VERSION `3.4.1`).
  - Signed NVMTLDriver `6c9143150b2b8c486dca51892146163c54bb6ad37f48f3661992fbff624411e1` (2,458,368 B; identical
    to the previously hardware-tested P2 plugin binary; unsigned `b7e8802b9d13b033f6e6dcd80a6ee083b6a108283b9f4652ca6d87bcc107b630`,
    2,421,144 B, minos 15.0)
  - Official Info.plist `a40b634f…f300a` and CodeResources `616b3fc6…20b` preserved; NVRM stays `1792017c…`
    (keeps `-nvrmflip256`) with lease-default compiled defaults
  - **Installed 2026-12-28 07:20:43** (backup `/Library/NullMoth/backup-20261228-072043.YxtcJF`; undo
    `sudo ./uninstall.sh /Library/NullMoth/backup-20261228-072043.YxtcJF`); rebooted 07:22:29, `bootguard.log`
    good 07:23:20, no new panic; loaded plugin `6c914315…` (CDHash `be028843…f2e`), NVRM `1792017c…` (UUID
    `6CB0933C…`), NVRMFB `7dcb0bb8…`, NVAccel `e948fbf0…`; `nvrm-flip="on"`, `debug.nvaccel_iop_flip=1`,
    `debug.nvaccel_iop_flips=4636` (07:24), `iop_fail`/`flip_refused`/`async_refused=0`; no `G13 surface`
    guard log yet; ongoing Safari observation
  - P2 guard is active by default; rollback by reinstalling `lease-default-flip256` (or the
    `flip256-test/ROLLBACK.txt` / `p2-surface-guard/ROLLBACK.txt` procedure)
- **`p4c` (previous validated package, default-off)**: `build/pkgroot-phase3c12-lease-p4c` (92 files verified
  by the same gates; official Info.plist/CodeResources preserved; VERSION `3.4.1`).
  - NVRM `e85cd7a59c194d3392f0a257883c4b1c3098a4619f88e5810c907d0357e9196d` (17,397,200 B)
  - NVRMFB `7dcb0bb823ddcddf33347fcb015f824856adc023780734169b57347a23d9b3b7` (1,216,808 B)
  - NVAccel macOS 15 / Extensions: `ff8ed9efd78956f4044887c86a62fda35a4210b8c5d63f4cf3e16d4462bf6005` (351,232 B)
  - NVAccel macOS 26: `c1eed9a088ff38b9cf238acf6502a6d4d08fb4719992e876a7e88325fad95844` (353,760 B)
  - NVMTLDriver signed release: `d5f9357ca24b7a2bc2cf0b2857b882dd97086e4758402701bca40b2f9f4d467b` (2,458,128 B; unsigned build `ee82d852…72ba`)
  - USB recovery tarball: `/Volumes/1401/NullMothRollback/custom-builds/pkgroot-phase3c12-lease-p4c.tar.gz`
    (189,892,268 B, SHA256 `36834d327d162eeec976a059ca5fe75ad537334d42900b54da1b9f9b84614c29`, 164 entries, 2 symlinks).
  - Installed 2026-12-24 17:52:30 with backup `/Library/NullMoth/backup-20261224-175230.aN9i3K` (contains
    `p4b`); previous safe2 backup `/Library/NullMoth/backup-20261224-093312.50Czto` remains the safe2 rollback target.
- **History**: `p4` (`build/pkgroot-phase3c12-lease-p4`) passed baseline checks but every lease attempt was
  `skip=type` (fixed in `5f59bdf` / `p4b`); `p4b` lease-only turned IINA/terminal wrappers into permanent
  private copies and caused stutter/glitches (fixed in `2cf690c` / `p4c`). Earlier packages are superseded;
  do not enable lease on `p4`/`p4b`.

### Validated results (RTX 2070 TU106, macOS 26.7.3)

- Host suite: `310 passed / 2 existing zstd dependency failures / 1 skip / 9 not run (322)` on the installed
  safe branch (Python 3.12). On current `main` @ `901e881` (lease-default + opt-in `-nvrmflip256` + always-on
  P2 surface guard + merged upstream `9b26f25`) with Python 3.14.6 and the zstd-path fix:
  **`322 passed / 0 failed / 1 skip / 9 not run (332)`**;
  NVRM (including the policy test), P2 guard, plugin, NVRMFB and NVAccel (macOS 15/26) builds 0 warnings.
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
    2026-12-25 04:34:07, no new kernel panic (only pre-existing `2026-12-24-045620` and `2026-12-22-094843`),
    defaults `surface_lease=0`, `auto_release=0`, `high=75`, `low=60`, `released=0`, `pagein=0`, `pressure=1`.
  - **`p4c` remains opt-in / default off**: normal pressure is ~1–6%, below the 75/60 watermarks, so nothing
    triggers unless explicitly enabled; on `main` (lease-default) the compiled defaults are on but still
    pressure-gated by the same 75/60 watermarks.
- **Lease-default baseline validation (`main`, plugin `d5f9357c…467b`, compiled defaults on)**:
  - Installed `build/pkgroot-phase3c12-lease-default` 2026-12-25 19:46:28 and again 23:34:24 (latest backup
    `/Library/NullMoth/backup-20261225-233424.lQHgaL`); `bootguard.log` good 19:48:26 and 23:36:02, no new
    kernel panic (only pre-existing `2026-12-24-045620` and `2026-12-22-094843`).
  - Defaults verified: `surface_lease=1`, `auto_release=1`, `high=75`, `low=60`, `pressure=2`,
    `auto_release_passes=0`, `auto_release_state=0`, `released=0`, `pagein=0`;
    `/Library/GPUBundles/nvmtl/nvrm610.conf` original 5 lines. Normal pressure ~1–6% is below 60/75, so
    compiled-on auto reclaim stays idle; currently `mapped=0` and `unmapped=230,686,720 B`.
- **256 MB BAR1 zero-copy flip opt-in validation (`-nvrmflip256`, 2026-12-26)**:
  - **Runtime probe** (original lease-default NVRM, runtime `debug.nvaccel_iop_flip=1`, no driver/EFI change):
    two 20 s runs gave `iop_flips +1229` / `+1162`; `flip_refused`/`async_refused`/`flip_latch_timeouts`/
    `flip_latch_late`/`vram_refused_*` all 0; kernel present stats 0 missed/skipped, and visible tearing
    disappeared.
  - **Douyin 30 s A/B** (same active playback, toggling only `debug.nvaccel_iop_flip`): copy path
    `59.53 presents/s`, stdev `2.92 ms`, max `48.16 ms`, >25 ms `37` intervals (2.1%); flip=1
    `59.97 presents/s`, stdev `2.06 ms`, max `34.12 ms`, >25 ms `4` (0.23%), >35 ms 0; both sides had
    kernel present stats 0 missed/skipped and 0 refused/timeout/late.
  - **IINA 30 s**: copy path `59.23 presents/s`, stdev `7.55 ms`, p95 `26.76 ms`, >25 ms `17.4%`; runtime
    flip=1 showed 42.2 presents/s during that sample (background/new-process activity; kernel present stats
    0 missed/skipped, not driver dropped frames); **boot-flip** measured `60.06 presents/s`, stdev `2.14 ms`,
    p95 `18.62 ms`, p99 `20.43 ms`, >25 ms `0.29%`, 0 missed/skipped, with tearing gone and smoother playback.
  - **Boot-flip hardware validation**: rebooted 2026-12-26 03:42:43 (ESP boot-arg `-nvrmflip256`, installed
    `lease-default-flip256` NVRM); log `auto-go: -nvrmflip256 set ...`, `nvrm-flip="on"`,
    `debug.nvaccel_iop_flip=1`; at 04:08 `iop_flips=60350` and still growing; `iop_fail`/`flip_refused`/
    `async_refused`/`surface_gpu_timeouts`/`flip_latch_timeouts`/`flip_latch_late`/`vram_refused_*` all 0;
    `bootguard.log` 03:43:37 good, no new kernel panic (only pre-existing `2026-12-24-045620` and
    `2026-12-22-094843`).
  - **Douyin boot-flip note**: the boot-flip sample showed `41.4 presents/s`, intervals clustered at 16/33 ms,
    max `63.1 ms`, but kernel 0 missed/skipped and driver refused/timeout/fail all 0; Douyin process CPU was
    ~54% in that segment (vs ~30% on copy path), indicating different/heavier content and submission cadence.
    WindowServer flips at content submission, so this is not directly comparable to the 59.5 presents/s copy
    path sample and does not indicate a regression; no frames were dropped or refused.
  - Full data: `reports/iop-pacing/COMPARISON-FLIP-20261226.md` (author's local record; USB copy
    `NullMothRollback/flip256/COMPARISON-FLIP-20261226.md`).
- **P2 surface range guard validation (`fea9265`, always-on)**:
  - 2026-12-28 local Safari crash `Safari-2026-12-28-041040.ips`: the `nvmtl.execution` queue faulted in
    `nvmtlSurfaceOutDirtied:` → `nvmtl_vk_image_read` → `_platform_memmove` writing into a `Guard` region
    (`0x3372a1000–0x337300000`, `---/---`), SIGSEGV; the loaded plugin was `d5f9357c…467b` (without P2). The
    signature matches issue #815, and P2's `G13 surface-out` guard blocks exactly this path.
  - Host: `test_surface_range_guard.py` (real mmap/PROT_NONE guard model plus negative controls) and
    `test_surface_publication.py` pass; full suite **315 passed / 0 failed / 1 skip / 9 not run (325)**;
    release plugin build 0 warnings, minos 15.0, unsigned `b7e8802b…b630`, signed `6c914315…11e1` (identical
    bytes to the historical P2 plugin).
  - Historical hardware validation (2026-12-25, `pkgroot-phase3c12-surface-guard`, plugin `6c914315…11e1`):
    installed 07:53:28, boot good 08:10:19, no new panic; Safari use showed no crash and no G13 guard hit,
    user reported no problem.
  - Combined package hardware validation (2026-12-28): `lease-default-flip256-surface-guard` installed
    07:20:43 (backup `/Library/NullMoth/backup-20261228-072043.YxtcJF`), rebooted 07:22:29, `bootguard.log`
    good 07:23:20, no new panic; plugin `6c914315…` (CDHash `be028843…f2e`), NVRM `1792017c…` (UUID
    `6CB0933C…`), NVRMFB `7dcb0bb8…`, NVAccel `e948fbf0…`; `nvrm-flip="on"`, `debug.nvaccel_iop_flip=1`,
    `debug.nvaccel_iop_flips=4636` (07:24), `iop_fail`/`flip_refused`/`async_refused=0`; no `G13 surface`
    guard log, no new panic; ongoing Safari observation.
- **Upstream `9b26f25` merge package validation (2027-01-01, installed, reboot verified)**:
  - `main` @ `901e881` (merge commit, parent `b3c380c` + `upstream/main` `9b26f25`; `origin/main` still
    `b3c380c`, ahead locally and not pushed); host suite **`322 passed / 0 failed / 1 skip / 9 not run
    (332)`** (Python 3.14.6); `tools/test_package_licenses.py` 0 failed; NVRM/NVRMFB/NVAccel (macOS 15/26)/
    NVRMAGDC/release plugin/`libnvencvt` builds 0 warnings.
  - Package `build/pkgroot-upstream-9b26f25`: 92-file validation (`SHA256SUMS`, `sums_complete`, `check_package`
    including AIR runtime via `check_air_runtime.py`), 13-kext dependency check, runtime preflight 26.7.3
    rc=0 and `codesign --verify --deep --strict` all pass; key hashes are in the P4 packages list above.
  - Installed 2027-01-01 02:18:58 CST (`INSTALL_RC=0`, backup `/Library/NullMoth/backup-20270101-021816.XhYlMx`);
    installed disk hashes verified; EFI/OpenCore, boot-args and NVRAM untouched; **reboot validation passed**
    (boot 2027-01-01 02:32:35, `bootguard.log` good 02:33:26, no new `Kernel-*.panic`, new NVRMFB UUID
    `8930DA4E-2D8B-3EFA-A61A-2839F604EBCF`, `debug.nvrmfb_vram_pressure_high_pct/low_pct=75/60`,
    `surface_lease/auto_release/iop_flip=1/1/1`, `nvrm-flip="on"`, `iop_flips` growing with `flip_refused=0`,
    present stats 60/s 0 skipped, no `G13 surface` guard log). USB tarball and kit synced (`upstream-9b26f25/`);
    `libvulkan_nouveau.dylib` rebuilt with release 3.1 and `nvk-predload-width.patch` (signed `54bc08b1…`;
    Vulkan smoke test passed; installer re-run 03:43:00 CST, backup `/Library/NullMoth/backup-20270101-034256.EVQdhP`).
- **P1/P3/P5 candidates (2026-12-25, standalone `dev/*` branches; not merged)**:
  - P1 `dev/bar1-v341-ws-plugin`: installed 08:24:14, boot good 08:27:02, plugin `47d275be…3d62`; `NVMTL_WS_DEFER=1` (boot 08:31:24) and `NVMTL_WS_PRIVATE_NEW=read` (boot 08:37:49) passed short tests.
  - P3 `dev/bar1-v341-metal-perf`: installed 08:46:33, boot good 08:49:05, plugin `9d483acb…3ea27`; all default-off switches validated: AIR hash reuse Geekbench Metal median 22,683 vs baseline 22,814 (no gain/no regression), WindowServer image pool `ws` short desktop test OK, nvconv diagnostic skip median 22,682 on quiet runs (no regression).
  - P5 `dev/bar1-v341-metal-metadata` (P3 base): installed 22:34:14, boot good 22:37:05, plugin `19c6bac5…fb1f0e`; Geekbench Metal default-off median 22,654 vs `NVMTL_META_CACHE=1` 22,844 (+0.84%, within noise), META+AIR 22,846, `NVMTL_ADDR_TEX_VERIFY=1` no FAILED; no clear gain/no regression, not merged, rolled back to lease-default.
  - Face Detection subtest remains 0 due to pre-existing Metal ML output vs CPU TFLite tolerance >1e-4 (not P1/P2/P3/P5).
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
- Controlled release of 429 backings and the subsequent clean reboot verify the `IOAccelVidMemoryList`
  shutdown fix in practice.

### Switches and safety

Most experimental behavior is default-off. On the lease-default baseline part of `main`, `debug.nvaccel_vm_surface_lease` and
`debug.nvaccel_vm_auto_release` compile as `1`, while high/low pressure watermarks stay `75`/`60` so idle
reclaim only starts above 75% pressure and stops at/below 60%. Runtime sysctl changes reset to compiled
defaults across reboots. `-nvrmflip256` is a separate opt-in flip switch and does not change lease watermarks.
The P2 surface range guard is always-on with no sysctl or environment switch.

| Sysctl / mechanism | Default | Meaning |
|---|---|---|
| `debug.nvaccel_vm_surface_lease` | `1` on `main` (`0` on tag `p4c-2026-12-25`) | Idle surface-VRAM import lease; only converts while NVRMFB pressure is at/above the high watermark (low-watermark hysteresis). Only use a build from the current safe/P4 tip; historical 3C12 `65de8e9` before the joint grace and list fixes was unsafe |
| `debug.nvaccel_vm_auto_release` | `1` on `main` (`0` on tag `p4c-2026-12-25`) | P4: with `surface_lease=1`, release idle surface backings when NVRMFB pressure is above the high watermark (5 s poll/throttle, hysteresis, existing guards) |
| `debug.nvrmfb_vram_pressure` | read-only | P4: 0..100 pressure = max(live VIDMEM grant bytes / total VRAM, BAR1 budget occupancy) |
| `debug.nvrmfb_vram_live_bytes` / `debug.nvrmfb_vram_total_bytes` | read-only | P4: live VIDMEM grant bytes (mapped + unmapped) and total VRAM from `VRAM,totalsize` |
| `debug.nvrmfb_vram_pressure_high_pct` / `..._low_pct` | `75` / `60` | P4 root-only high/low pressure watermarks (percent, clamped by consumers) |
| `debug.nvaccel_vm_auto_release_passes` / `..._state` | read-only | P4 auto-release high-pressure passes and hysteresis state (0 low / 1 high) |
| `debug.nvaccel_vm_reclaim_backing` | `0` | Pressure-triggered idle backing release when a new VIDMEM grant is refused |
| `debug.nvaccel_vm_release_idle` | root-only write | Manual one-pass idle backing release for controlled testing; read returns the last pass count |
| `debug.nvaccel_vm_lazy_bar1` | `0` | Lazy BAR1 unmap/remap and pressure reclaim |
| `debug.nvrmfb_vram_ce_zero` | `0` | CE zeroing for deferred (initially-unmapped) VIDMEM grants |
| `debug.nvaccel_vm_sysmem_fallback` | `0` | Explicit sysmem fallback; `1`/`2` are testing modes, not for daily use |
| `debug.nvrmfb_flip_latch` | `1` | Flip latch wait mode (default behavior) |
| `debug.nvaccel_iop_flip` | runtime `0`; set to `1` by `auto-go` at boot for a `main` NVRM with `-nvrmflip256` | NVAccel IOP zero-copy scan-out flip switch; `nvrm-flip="on"` means `auto-go` allowed it and the write succeeded. The boot value comes from the boot-arg; the sysctl alone does not persist across reboots |
| `-nvrmflip256` (boot-arg) | absent (default copy path) | Opt-in on `main` (`78ff003`): lets `NVRM auto-go` enable the existing zero-copy flip path only on an unplaced BAR1 smaller than 512 MB; placed BAR1 or ≥512 MB does not go through this small-window policy. RTX 2070 256 MB results: runtime probe +1229 flips/20 s with 0 refused/timeouts and tearing gone; boot `nvrm-flip="on"`, IINA `60.06 presents/s` (stdev `2.14 ms`, 0 missed/skipped), Douyin 0 missed/skipped/timeout; all error counters 0. Remove the boot-arg to return to the copy path |
| `debug.nvrm_memdiag` | absent/`0` | Diagnostic-only builds; never leave the early `memdiag=1` diagnostic NVRM installed for daily use |

`surface_lease=1` alone only drops the plugin's idle family-VRAM import; actual backing release needs
`debug.nvaccel_vm_reclaim_backing=1` under allocation pressure, a root manual `debug.nvaccel_vm_release_idle=1`,
or `debug.nvaccel_vm_auto_release=1` with `surface_lease=1` (default on for `main`/lease-default, still
pressure-gated at 75/60). Runtime sysctl changes do not persist across reboots. P4 plugin environment knobs:
`NVMTL_SURF_VRAM_BATCH` (default 4, 1..64), `NVMTL_SURF_VRAM_IDLE_MS` (default 4000, clamped 100..3600000).

This is experimental work on one hardware configuration. Keep a known-good driver backup and a recovery
path, verify package `SHA256SUMS` before installing, and follow the upstream OpenCore/1401 guidance. Do not
modify EFI/OpenCore or reset NVRAM as part of driver testing.

### Build and tests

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

`NVRM_VRAM_ABI_VERSION` is currently v4; NVRMFB and both NVAccel builds must come from the same tree. The
plugin build uses the Vulkan-Headers/plugin toolchain; custom installer packages are built outside this
repository and must pass `SHA256SUMS` verification before installation.

### Licensing and credits

This is an unofficial fork of [NullMoth Systems' driver](https://github.com/nullmoth/nvidia-macos-driver).
Upstream code and third-party components remain under their respective upstream licenses: current `main`
(which merged upstream `9b26f25`) and the new package built from it use **GPL-3.0-only** as required by
upstream `9b26f25` ("from the next release"; the package ships `licenses/NullMoth-LICENSE-GPL-3.0.txt`
and removes the PolyForm file); historical upstream v3.4.1 releases and older fork packages (including
the p2 rollback package) keep their **PolyForm Noncommercial 1.0.0** text; translator is
LGPL-3.0-or-later, NVK/Mesa changes are MIT, and other components keep their notices. See upstream
`LICENSE`, `NOTICE`, `licenses/`, `translator/`, `nvk/` and `vendor/`; nothing in this fork relicenses
upstream code.

Fork-specific original material that is not derived from upstream (for example this fork's README and
standalone documentation notes) is additionally released under **MITNC-1.0** (`LICENSE-MITNC-1.0`, SPDX
`LicenseRef-MITNC-1.0`), the MIT + NO CLAUDE License: MIT-style permissions excluding Anthropic, PBC,
its affiliates and Claude-branded systems. **MITNC-1.0 is source-available, not OSI open source.** It does
not replace or override the upstream license for files containing or derived from upstream code; where
upstream terms apply, they control. See `LICENSE-MITNC-1.0` for the full text.

The `620-rm-vblank-fallback.patch` originates from upstream PR #804 (Emilelu).
