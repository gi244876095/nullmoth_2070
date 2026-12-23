/*
 * NullMoth NVIDIA driver for macOS
 * Copyright (c) 2026 NullMoth Systems.
 * SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
 */

#include "nv-xnu.h"

extern "C" void nv_xnu_power_state(bool *acPlugged, bool *haveBattery);   // nv_xnu_power.cpp
#include <sys/kauth.h>
#include <mach/mach_time.h>
#include <mach/semaphore.h>
#include <kern/task.h>
#include <kern/clock.h>
#include <sys/systm.h>
#include <sys/proc.h>
#include <sys/random.h>
#include <mach/vm_param.h>
#include <kern/locks.h>

#define NV_XNU_TRC do { static bool _t = false; if (!_t) { _t = true; kprintf("NVRM-xnu: >%s\n", __func__); } } while (0)

static inline void nvx_memset(void *d, int c, size_t n) { __asm__ __volatile__("rep stosb" : "+D"(d), "+c"(n) : "a"(c) : "memory"); }
static inline void nvx_memcpy(void *d, const void *s, size_t n) { __asm__ __volatile__("rep movsb" : "+D"(d), "+S"(s), "+c"(n) : : "memory"); }

// NVRM 512-byte allocation UAF diagnostic (default off).
//
// kalloc.type.var7.512 reports "element modified after free" at the next 512B allocation that is validated. The
// allocated block is not the culprit: some earlier code wrote through a stale pointer into a freed 512B block.
// Observing which allocation was freed and by which stack, and quarantining freed 512B blocks so that the
// allocator never hands the corrupted block out (and never panics on it), turns the crash into a logged event.
// The diagnostic is selected by debug.nvrm_memdiag (root-only, default 0). Only the live size map runs all the
// time for 257..512B allocations; quarantine, zeroing and scanning happen only while the switch is 1.
#define NV_UAF_BUCKET_LO    257u
#define NV_UAF_BUCKET_HI    512u
#define NV_UAF_LIVE_N       16384u   // power of two
#define NV_UAF_QMAX         4096u    // power of two; 4096 * 512B = 2 MiB held while enabled
#define NV_UAF_QHASH        8192u    // power of two
#define NV_UAF_ALLOC_FRAMES 4
#define NV_UAF_FREE_FRAMES  12

struct nv_uaf_live {
    uintptr_t ptr;
    uint64_t  alloc_ra[NV_UAF_ALLOC_FRAMES];
    uint16_t  size;
    uint8_t   state;     // 0 empty, 1 live
    uint8_t   nalloc;
};
struct nv_uaf_q {
    uintptr_t ptr;
    uint64_t  seq;
    uint64_t  tick;
    uint64_t  alloc_ra[NV_UAF_ALLOC_FRAMES];
    uint64_t  free_ra[NV_UAF_FREE_FRAMES];
    uint32_t  size;
    uint32_t  state;     // 1 quarantined, 2 reported/leaked
    uint8_t   nalloc, nfree, reported, pad;
};
struct nv_uaf_event {
    uint32_t  kind;      // 1 write-after-free, 2 double free
    uintptr_t ptr;
    uint64_t  val, seq, tick;
    uint32_t  size, off;
    uint8_t   nalloc, nfree, nfirstfree, pad;
    uint64_t  alloc_ra[NV_UAF_ALLOC_FRAMES];
    uint64_t  free_ra[NV_UAF_FREE_FRAMES];
    uint64_t  first_free_ra[NV_UAF_FREE_FRAMES];
};
static nv_uaf_live  nv_uaf_live_tbl[NV_UAF_LIVE_N];
static nv_uaf_q     nv_uaf_q_tbl[NV_UAF_QMAX];
static int32_t      nv_uaf_qhash[NV_UAF_QHASH];
static uint32_t     nv_uaf_q_head, nv_uaf_q_active, nv_uaf_scan_cursor, nv_uaf_q_seq;
static IOSimpleLock *nv_uaf_lock;
int nv_xnu_memdiag = 0;

static inline uint32_t nv_uaf_hash(uintptr_t p)
{
    uint64_t x = (uint64_t)p;
    x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33;
    return (uint32_t)x;
}
extern "C" bool nv_xnu_memdiag_init(void)
{
    if (__atomic_load_n(&nv_uaf_lock, __ATOMIC_ACQUIRE)) return true;
    IOSimpleLock *l = IOSimpleLockAlloc();
    if (!l) return false;
    IOSimpleLock *z = NULL;
    if (!__atomic_compare_exchange_n(&nv_uaf_lock, &z, l, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        IOSimpleLockFree(l);
    }
    return true;
}
static inline bool nv_uaf_fp_ok(uintptr_t a)
{
    return (a & 7u) == 0 && a >= 0xffffffe000000000ULL && a < 0xffffffff00000000ULL;
}
static inline bool nv_uaf_ra_ok(uintptr_t a)
{
    return a >= 0xffffff0000000000ULL && a < 0xffffffe000000000ULL;
}
// Walk the frame pointers of this thread. Frames 0 (this helper) and 1 (its caller) are omitted from the result.
__attribute__((noinline)) static int nv_uaf_capture(uint64_t *out, int max)
{
    int n = 0;
    uintptr_t *fp = (uintptr_t *)__builtin_frame_address(0);
    for (int d = 0; d < 32 && n < max; d++) {
        if (!nv_uaf_fp_ok((uintptr_t)fp)) break;
        const uintptr_t ret = fp[1];
        uintptr_t *const next = (uintptr_t *)fp[0];
        if (d >= 2 && nv_uaf_ra_ok(ret)) out[n++] = (uint64_t)ret;
        if (!nv_uaf_fp_ok((uintptr_t)next) || (uintptr_t)next <= (uintptr_t)fp ||
            (uintptr_t)next > (uintptr_t)fp + 0x40000ULL) break;
        fp = next;
    }
    return n;
}
// Quarantine pointer index: open addressing so a colliding key can never hide a double free.
static int32_t nv_uaf_qh_find(uintptr_t ptr)
{
    uint32_t i = nv_uaf_hash(ptr) & (NV_UAF_QHASH - 1);
    for (uint32_t k = 0; k < NV_UAF_QHASH; k++) {
        const int32_t v = nv_uaf_qhash[i];
        if (v == 0) return -1;
        nv_uaf_q *e = &nv_uaf_q_tbl[v - 1];
        if (e->state == 1 && e->ptr == ptr) return v - 1;
        i = (i + 1) & (NV_UAF_QHASH - 1);
    }
    return -1;
}
static void nv_uaf_qh_del(uintptr_t ptr)
{
    uint32_t hole = nv_uaf_hash(ptr) & (NV_UAF_QHASH - 1);
    int32_t found = -1;
    for (uint32_t k = 0; k < NV_UAF_QHASH; k++) {
        const int32_t v = nv_uaf_qhash[hole];
        if (v == 0) return;
        if (v > 0 && nv_uaf_q_tbl[v - 1].state == 1 && nv_uaf_q_tbl[v - 1].ptr == ptr) { found = v; break; }
        hole = (hole + 1) & (NV_UAF_QHASH - 1);
    }
    if (found < 0) return;
    uint32_t j = (hole + 1) & (NV_UAF_QHASH - 1);
    while (nv_uaf_qhash[j] != 0) {
        const uint32_t idx = (uint32_t)(nv_uaf_qhash[j] - 1);
        const uint32_t home = nv_uaf_hash(nv_uaf_q_tbl[idx].ptr) & (NV_UAF_QHASH - 1);
        if (((j - home) & (NV_UAF_QHASH - 1)) >= ((j - hole) & (NV_UAF_QHASH - 1))) {
            nv_uaf_qhash[hole] = nv_uaf_qhash[j];
            hole = j;
        }
        j = (j + 1) & (NV_UAF_QHASH - 1);
    }
    nv_uaf_qhash[hole] = 0;
}
static void nv_uaf_qh_add(uintptr_t ptr, uint32_t slot)
{
    uint32_t i = nv_uaf_hash(ptr) & (NV_UAF_QHASH - 1);
    for (uint32_t k = 0; k < NV_UAF_QHASH; k++) {
        if (nv_uaf_qhash[i] == 0) { nv_uaf_qhash[i] = (int32_t)slot + 1; return; }
        i = (i + 1) & (NV_UAF_QHASH - 1);
    }
}
static bool nv_uaf_dirty(const void *p, uint32_t size, uint32_t *off, uint64_t *val)
{
    const uint64_t *w = (const uint64_t *)p;
    const uint32_t nw = size / 8;
    for (uint32_t i = 0; i < nw; i++) if (w[i]) { *off = i * 8; *val = w[i]; return true; }
    const uint8_t *b = (const uint8_t *)p;
    for (uint32_t i = nw * 8; i < size; i++) if (b[i]) { *off = i; *val = b[i]; return true; }
    return false;
}
static void nv_uaf_live_put(uintptr_t ptr, uint16_t size, const uint64_t *ra, int nra)
{
    uint32_t i = nv_uaf_hash(ptr) & (NV_UAF_LIVE_N - 1);
    for (uint32_t k = 0; k < NV_UAF_LIVE_N; k++) {
        nv_uaf_live *e = &nv_uaf_live_tbl[i];
        if (e->state == 0) {
            nvx_memset(e, 0, sizeof *e);
            e->ptr = ptr; e->size = size; e->state = 1;
            e->nalloc = (uint8_t)(nra > NV_UAF_ALLOC_FRAMES ? NV_UAF_ALLOC_FRAMES : nra);
            for (int j = 0; j < e->nalloc; j++) e->alloc_ra[j] = ra[j];
            return;
        }
        if (e->ptr == ptr) {
            e->size = size; e->nalloc = (uint8_t)(nra > NV_UAF_ALLOC_FRAMES ? NV_UAF_ALLOC_FRAMES : nra);
            for (int j = 0; j < e->nalloc; j++) e->alloc_ra[j] = ra[j];
            return;
        }
        i = (i + 1) & (NV_UAF_LIVE_N - 1);
    }
}
static bool nv_uaf_live_take(uintptr_t ptr, uint16_t *size, uint64_t *ra, uint8_t *nra)
{
    uint32_t i = nv_uaf_hash(ptr) & (NV_UAF_LIVE_N - 1);
    for (uint32_t k = 0; k < NV_UAF_LIVE_N; k++) {
        nv_uaf_live *e = &nv_uaf_live_tbl[i];
        if (e->state == 0) return false;
        if (e->ptr == ptr) {
            *size = e->size; *nra = e->nalloc;
            for (int j = 0; j < e->nalloc; j++) ra[j] = e->alloc_ra[j];
            // Backward-shift deletion keeps every probe chain intact (no tombstones).
            uint32_t hole = i, j = (i + 1) & (NV_UAF_LIVE_N - 1);
            for (uint32_t m = 0; m < NV_UAF_LIVE_N; m++) {
                nv_uaf_live *ej = &nv_uaf_live_tbl[j];
                if (ej->state == 0) break;
                const uint32_t home = nv_uaf_hash(ej->ptr) & (NV_UAF_LIVE_N - 1);
                if (((j - home) & (NV_UAF_LIVE_N - 1)) >= ((j - hole) & (NV_UAF_LIVE_N - 1))) {
                    nv_uaf_live_tbl[hole] = *ej;
                    hole = j;
                }
                j = (j + 1) & (NV_UAF_LIVE_N - 1);
            }
            nv_uaf_live_tbl[hole].ptr = 0; nv_uaf_live_tbl[hole].state = 0; nv_uaf_live_tbl[hole].nalloc = 0;
            return true;
        }
        i = (i + 1) & (NV_UAF_LIVE_N - 1);
    }
    return false;
}
static void nv_uaf_log_event(const nv_uaf_event *e)
{
    char nm[32]; nm[0] = 0; proc_selfname(nm, sizeof nm);
    const int pid = proc_selfpid();
    if (e->kind == 2) {
        kprintf("NVRM-xnu: UAF-DIAG double-free: ptr=0x%08x%08x size=%u first-seq=%llu pid=%d (%s)\n",
                (unsigned)(e->ptr >> 32), (unsigned)e->ptr, e->size,
                (unsigned long long)e->seq, pid, nm);
    } else {
        kprintf("NVRM-xnu: UAF-DIAG write-after-free: ptr=0x%08x%08x size=%u off=%u val=0x%08x%08x seq=%llu pid=%d (%s)\n",
                (unsigned)(e->ptr >> 32), (unsigned)e->ptr, e->size, e->off,
                (unsigned)(e->val >> 32), (unsigned)e->val,
                (unsigned long long)e->seq, pid, nm);
    }
    if (e->nalloc) {
        kprintf("NVRM-xnu: UAF-DIAG   alloc:");
        for (int i = 0; i < e->nalloc; i++)
            kprintf(" 0x%08x%08x", (unsigned)(e->alloc_ra[i] >> 32), (unsigned)e->alloc_ra[i]);
        kprintf("\n");
    }
    if (e->kind == 2 && e->nfirstfree) {
        kprintf("NVRM-xnu: UAF-DIAG   first-free:");
        for (int i = 0; i < e->nfirstfree; i++)
            kprintf(" 0x%08x%08x", (unsigned)(e->first_free_ra[i] >> 32), (unsigned)e->first_free_ra[i]);
        kprintf("\n");
    }
    if (e->nfree) {
        kprintf("NVRM-xnu: UAF-DIAG   %s:", e->kind == 2 ? "second-free" : "free");
        for (int i = 0; i < e->nfree; i++)
            kprintf(" 0x%08x%08x", (unsigned)(e->free_ra[i] >> 32), (unsigned)e->free_ra[i]);
        kprintf("\n");
    }
}
// Mark a quarantined entry reported/leaked (never returned to kalloc, so a later stale write cannot panic) and fill ev.
static void nv_uaf_q_report_locked(uint32_t slot, nv_uaf_event *ev)
{
    nv_uaf_q *e = &nv_uaf_q_tbl[slot];
    uint32_t off = 0; uint64_t val = 0;
    (void)nv_uaf_dirty((const void *)e->ptr, e->size, &off, &val);
    ev->kind = 1; ev->ptr = e->ptr; ev->size = e->size; ev->off = off; ev->val = val;
    ev->seq = e->seq; ev->tick = e->tick;
    ev->nalloc = e->nalloc; ev->nfree = e->nfree; ev->nfirstfree = 0;
    for (int i = 0; i < e->nalloc; i++) ev->alloc_ra[i] = e->alloc_ra[i];
    for (int i = 0; i < e->nfree; i++) ev->free_ra[i] = e->free_ra[i];
    const uintptr_t p = e->ptr;
    nv_uaf_qh_del(p);
    e->reported = 1; e->state = 2;
    if (nv_uaf_q_active) nv_uaf_q_active--;
}
static int nv_uaf_scan_locked(int budget, nv_uaf_event *evs, int maxev)
{
    int nev = 0;
    if (!nv_uaf_q_active) return 0;
    for (int k = 0; k < budget; k++) {
        const uint32_t slot = nv_uaf_scan_cursor++ & (NV_UAF_QMAX - 1);
        nv_uaf_q *e = &nv_uaf_q_tbl[slot];
        if (e->state != 1 || e->reported) continue;
        uint32_t off = 0; uint64_t val = 0;
        if (!nv_uaf_dirty((const void *)e->ptr, e->size, &off, &val)) continue;
        if (nev < maxev) nv_uaf_q_report_locked(slot, &evs[nev++]);
        else { e->reported = 1; }
    }
    return nev;
}

extern "C" {

NvU64 os_page_size     = PAGE_SIZE;
NvU64 os_page_mask     = ~(NvU64)(PAGE_SIZE - 1);
NvU8  os_page_shift    = PAGE_SHIFT;
NvU64 os_max_page_size = PAGE_SIZE;
NV_STATUS NV_API_CALL os_alloc_mem(void **address, NvU64 size)
{ NV_XNU_TRC;
    void *p = kern_os_malloc((size_t)size);
    *address = p;
    if (p == NULL) return NV_ERR_NO_MEMORY;
    nvx_memset(p, 0, (size_t)size);
    if (size >= NV_UAF_BUCKET_LO && size <= NV_UAF_BUCKET_HI &&
        __atomic_load_n(&nv_uaf_lock, __ATOMIC_ACQUIRE) != NULL) {
        nv_uaf_event evs[2]; int nev = 0;
        const int diag = __atomic_load_n(&nv_xnu_memdiag, __ATOMIC_RELAXED) != 0;
        uint64_t ra[NV_UAF_ALLOC_FRAMES]; int nra = 0;
        if (diag) nra = nv_uaf_capture(ra, NV_UAF_ALLOC_FRAMES);
        IOInterruptState is = IOSimpleLockLockDisableInterrupt(nv_uaf_lock);
        nv_uaf_live_put((uintptr_t)p, (uint16_t)size, ra, nra);
        nev = nv_uaf_scan_locked(2, evs, 2);
        IOSimpleLockUnlockEnableInterrupt(nv_uaf_lock, is);
        for (int i = 0; i < nev; i++) nv_uaf_log_event(&evs[i]);
    }
    return NV_OK;
}
void  NV_API_CALL os_free_mem(void *address)
{ NV_XNU_TRC;
    if (address == NULL) return;
    if (__atomic_load_n(&nv_uaf_lock, __ATOMIC_ACQUIRE) == NULL) { kern_os_free(address); return; }
    nv_uaf_event evs[2]; int nev = 0;
    void *release = NULL;
    uint64_t quarantined_seq = 0;
    int do_free = 1;
    const int diag = __atomic_load_n(&nv_xnu_memdiag, __ATOMIC_RELAXED) != 0;
    uint16_t size = 0; uint64_t alloc_ra[NV_UAF_ALLOC_FRAMES]; uint8_t nalloc = 0;
    IOInterruptState is = IOSimpleLockLockDisableInterrupt(nv_uaf_lock);
    int double_free = 0;
    if (diag) {
        const int32_t qi = nv_uaf_qh_find((uintptr_t)address);
        if (qi >= 0) {
            nv_uaf_q *old = &nv_uaf_q_tbl[qi];
            nv_uaf_event *ev = &evs[nev++];
            nvx_memset(ev, 0, sizeof *ev);
            ev->kind = 2; ev->ptr = (uintptr_t)address; ev->size = old->size; ev->seq = old->seq;
            ev->nalloc = old->nalloc;
            for (int i = 0; i < old->nalloc; i++) ev->alloc_ra[i] = old->alloc_ra[i];
            ev->nfirstfree = old->nfree;
            for (int i = 0; i < old->nfree; i++) ev->first_free_ra[i] = old->free_ra[i];
            ev->nfree = (uint8_t)nv_uaf_capture(ev->free_ra, NV_UAF_FREE_FRAMES);
            nv_uaf_qh_del((uintptr_t)address);
            old->reported = 1; old->state = 2;
            if (nv_uaf_q_active) nv_uaf_q_active--;
            double_free = 1; do_free = 0;
        }
    }
    if (!double_free && nv_uaf_live_take((uintptr_t)address, &size, alloc_ra, &nalloc)) {
        if (diag) {
            const uint32_t slot = nv_uaf_q_head++ & (NV_UAF_QMAX - 1);
            nv_uaf_q *e = &nv_uaf_q_tbl[slot];
            if (e->state == 1) {
                uint32_t off = 0; uint64_t val = 0;
                if (nv_uaf_dirty((const void *)e->ptr, e->size, &off, &val)) {
                    if (nev < 2) nv_uaf_q_report_locked(slot, &evs[nev++]);
                    else { nv_uaf_qh_del(e->ptr); e->reported = 1; e->state = 2;
                           if (nv_uaf_q_active) nv_uaf_q_active--; }
                } else {
                    nv_uaf_qh_del(e->ptr);
                    e->state = 0; if (nv_uaf_q_active) nv_uaf_q_active--;
                    release = (void *)e->ptr;
                }
            }
            nvx_memset(e, 0, sizeof *e);
            e->ptr = (uintptr_t)address; e->size = size; e->state = 1;
            e->seq = ++nv_uaf_q_seq; e->tick = mach_absolute_time();
            if (e->seq <= 8) quarantined_seq = e->seq;
            e->nalloc = nalloc;
            for (int i = 0; i < nalloc; i++) e->alloc_ra[i] = alloc_ra[i];
            e->nfree = (uint8_t)nv_uaf_capture(e->free_ra, NV_UAF_FREE_FRAMES);
            nv_uaf_q_active++;
            nv_uaf_qh_add((uintptr_t)address, slot);
            uint8_t *p = (uint8_t *)address;
            for (uint32_t i = 0; i < size; i++) p[i] = 0;
            do_free = 0;
        }
    }
    if (nev < 2) nev += nv_uaf_scan_locked(2, evs + nev, 2 - nev);
    IOSimpleLockUnlockEnableInterrupt(nv_uaf_lock, is);
    for (int i = 0; i < nev; i++) nv_uaf_log_event(&evs[i]);
    if (quarantined_seq)
        kprintf("NVRM-xnu: UAF-DIAG quarantine #%llu: ptr=0x%08x%08x size=%u\n",
                (unsigned long long)quarantined_seq,
                (unsigned)((uintptr_t)address >> 32), (unsigned)(uintptr_t)address, (unsigned)size);
    if (release) kern_os_free(release);
    if (do_free) kern_os_free(address);
}
void *NV_API_CALL os_mem_copy(void *dst, const void *src, NvU32 length) { static unsigned long n = 0; if (++n <= 4 || (n % 1000000) == 0) kprintf("NVRM-xnu: >os_mem_copy #%lu len=%u\n", n, length); nvx_memcpy(dst, src, length); return dst; }
NV_STATUS NV_API_CALL os_memcpy_from_user(void *dst, const void *src, NvU32 length) { NV_XNU_TRC; return copyin((user_addr_t)(uintptr_t)src, dst, length) ? NV_ERR_INVALID_ADDRESS : NV_OK; }
NV_STATUS NV_API_CALL os_memcpy_to_user(void *dst, const void *src, NvU32 length) { NV_XNU_TRC; return copyout(src, (user_addr_t)(uintptr_t)dst, length) ? NV_ERR_INVALID_ADDRESS : NV_OK; }
void *NV_API_CALL os_mem_set(void *dst, NvU8 c, NvU32 length)
{
    static unsigned long n = 0; n++;
    if (n <= 4 || (n % 1000000) == 0) kprintf("NVRM-xnu: >os_mem_set #%lu len=%u\n", n, length);
    nvx_memset(dst, c, length);
    return dst;
}
NvS32 NV_API_CALL os_mem_cmp(const NvU8 *a, const NvU8 *b, NvU32 length) { NV_XNU_TRC; return memcmp(a, b, length); }
NvU32 NV_API_CALL os_string_length(const char *s) { NV_XNU_TRC; return (NvU32)strlen(s); }
char *NV_API_CALL os_string_copy(char *dst, const char *src) { NV_XNU_TRC; char *d = dst; while ((*d++ = *src++) != 0) {} return dst; }
NvS32 NV_API_CALL os_string_compare(const char *a, const char *b) { NV_XNU_TRC; return strcmp(a, b); }
NvS32 NV_API_CALL os_snprintf(char *buf, NvU32 size, const char *fmt, ...)
{ NV_XNU_TRC;
    va_list ap; va_start(ap, fmt); int n = vsnprintf(buf, size, fmt, ap); va_end(ap); return n;
}
NvU32 NV_API_CALL os_get_cpu_count(void) { NV_XNU_TRC; return 4; }
NvU32 NV_API_CALL os_get_cpu_number(void) { NV_XNU_TRC; return 0; }

int NV_API_CALL nv_printf(NvU32 debuglevel, const char *printf_format, ...)
{ NV_XNU_TRC;
    char buf[512];
    va_list ap; va_start(ap, printf_format);
    vsnprintf(buf, sizeof buf, printf_format, ap);
    va_end(ap);
    buf[sizeof buf - 1] = 0;
    kprintf("%s", buf);
    IOLog("%s", buf);
    return 0;
}
int NV_API_CALL nv_dev_vprintf(struct nv_state_t *nv, NV_LOG_LEVEL level, const char *format, va_list ap)
{ NV_XNU_TRC;
    char buf[512];
    vsnprintf(buf, sizeof buf, format, ap);
    buf[sizeof buf - 1] = 0;
    kprintf("%s", buf);
    IOLog("%s", buf);
    return 0;
}
NV_STATUS NV_API_CALL nv_log_error(nv_state_t *nv, NvU32 error_number, const char *format, va_list ap)
{ NV_XNU_TRC;
    char buf[512];
    vsnprintf(buf, sizeof buf, format, ap);
    buf[sizeof buf - 1] = 0;
    kprintf("NVRM: Xid %u: %s\n", error_number, buf);
    IOLog("NVRM: Xid %u: %s\n", error_number, buf);
    return NV_OK;
}
#include <kern/thread_call.h>
#define NV_XNU_LOG_SLOTS 256
#define NV_XNU_LOG_LEN   256
static struct { volatile int ready; char text[NV_XNU_LOG_LEN]; } nv_xnu_log_ring[NV_XNU_LOG_SLOTS];
static volatile unsigned nv_xnu_log_head, nv_xnu_log_tail, nv_xnu_log_dropped;
static volatile int nv_xnu_log_draining;
static thread_call_t nv_xnu_log_call;

static void nv_xnu_log_drain(thread_call_param_t, thread_call_param_t)
{
    if (__atomic_exchange_n(&nv_xnu_log_draining, 1, __ATOMIC_ACQUIRE)) return;
    for (;;) {
        unsigned t = nv_xnu_log_tail;
        auto *slot = &nv_xnu_log_ring[t & (NV_XNU_LOG_SLOTS - 1)];
        if (!__atomic_load_n(&slot->ready, __ATOMIC_ACQUIRE)) break;
        IOLog("%s", slot->text);
        __atomic_store_n(&slot->ready, 0, __ATOMIC_RELEASE);
        nv_xnu_log_tail = t + 1;
    }
    unsigned d = __atomic_exchange_n(&nv_xnu_log_dropped, 0u, __ATOMIC_RELAXED);
    if (d) IOLog("NVRM-xnu: out_string ring full -- %u RM line(s) dropped (serial still has them)\n", d);
    __atomic_store_n(&nv_xnu_log_draining, 0, __ATOMIC_RELEASE);
}

void nv_xnu_log_init(void)
{
    static bool diagInit;
    if (!diagInit) { diagInit = true; (void)nv_xnu_memdiag_init(); }
    if (!nv_xnu_log_call) nv_xnu_log_call = thread_call_allocate(nv_xnu_log_drain, NULL);
}

void NV_API_CALL out_string(const char *str)
{
    if (!str) return;
    kprintf("%s", str);
    if (!nv_xnu_log_call) return;
    unsigned h = __atomic_load_n(&nv_xnu_log_head, __ATOMIC_RELAXED);
    for (;;) {
        if (__atomic_load_n(&nv_xnu_log_ring[h & (NV_XNU_LOG_SLOTS - 1)].ready, __ATOMIC_ACQUIRE)) {
            __atomic_fetch_add(&nv_xnu_log_dropped, 1u, __ATOMIC_RELAXED); thread_call_enter(nv_xnu_log_call); return;
        }
        if (__atomic_compare_exchange_n(&nv_xnu_log_head, &h, h + 1, false, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) break;
    }
    auto *slot = &nv_xnu_log_ring[h & (NV_XNU_LOG_SLOTS - 1)];
    unsigned i = 0; for (; i < NV_XNU_LOG_LEN - 1 && str[i]; i++) slot->text[i] = str[i];
    slot->text[i] = 0;
    __atomic_store_n(&slot->ready, 1, __ATOMIC_RELEASE);
    thread_call_enter(nv_xnu_log_call);
}
void NV_API_CALL os_dbg_init(void) { NV_XNU_TRC;}
void NV_API_CALL os_dbg_set_level(NvU32 level) { NV_XNU_TRC;}
void NV_API_CALL os_dbg_breakpoint(void) { NV_XNU_TRC; kprintf("NVRM-xnu: os_dbg_breakpoint\n"); }

NV_STATUS NV_API_CALL os_alloc_mutex(void **pp) { NV_XNU_TRC; *pp = IOLockAlloc(); return *pp ? NV_OK : NV_ERR_NO_MEMORY; }
void      NV_API_CALL os_free_mutex(void *p) { NV_XNU_TRC; if (p) IOLockFree((IOLock *)p); }
NV_STATUS NV_API_CALL os_acquire_mutex(void *p) { NV_XNU_TRC; IOLockLock((IOLock *)p); return NV_OK; }
NV_STATUS NV_API_CALL os_cond_acquire_mutex(void *p) { NV_XNU_TRC; return IOLockTryLock((IOLock *)p) ? NV_OK : NV_ERR_TIMEOUT_RETRY; }
void      NV_API_CALL os_release_mutex(void *p) { NV_XNU_TRC; IOLockUnlock((IOLock *)p); }

// The saved interrupt state is CARRIED BY THE CALLER, never stored in the lock.
//
// This used to hold the state in the lock object: acquire did `sp->s = IOSimpleLockLockDisableInterrupt(...)`
// and returned 0, and release passed `sp->s` back. That is a kernel panic, and it was reported 37 times in the
// Support logs as
//     panic [kalloc.type.varN.16]: element modified after free (off:8, val:0x0000000000000002, sz:16)
// with the trace NVRM::autoGo -> rm_init_rm -> RmInitRm -> nvlogInit -> tlsInitialize ->
// portSyncSpinlockCreate -> os_alloc_spinlock -> kern_os_malloc -> kalloc_ext. The figures identify it
// exactly: the old struct was 16 bytes, `s` sat at offset 8, and a saved interrupt mask is a small integer
// like 0x2 - so the allocator was reporting OUR write at offset 8 of a 16-byte block that had already been
// freed. Two ways it goes wrong, and both were live:
//   - two CPUs holding the same lock overwrite each other's saved state, so one of them restores the wrong
//     interrupt mask on release;
//   - a lock freed while a thread sits between acquire and release gets `sp->s` written after the free,
//     which is the poison the allocator catches at the next 16-byte allocation - usually the next spinlock
//     this very driver asks for during init, which is why the panic kept landing on NVRM's own start-up.
// The allocator reports corruption at the NEXT allocation of that size class, so a trace like the one above
// names the finder, not always the culprit; here they are the same code, and the numbers (size 16, offset 8,
// a small mask value) tie the report to this struct rather than to a guess.
//
// NVIDIA's own contract is plain in the signatures it declares for us: acquire RETURNS the state and release
// is handed it back as `old`. Honouring it removes the shared mutable field altogether, so the lock object is
// immutable once created and there is nothing for a late writer to corrupt.
struct nv_xnu_spin { IOSimpleLock *l; };
NV_STATUS NV_API_CALL os_alloc_spinlock(void **pp)
{ NV_XNU_TRC;
    nv_xnu_spin *sp = (nv_xnu_spin *)kern_os_malloc(sizeof *sp);
    if (!sp) return NV_ERR_NO_MEMORY;
    sp->l = IOSimpleLockAlloc();
    if (!sp->l) { kern_os_free(sp); return NV_ERR_NO_MEMORY; }
    *pp = sp; return NV_OK;
}
void  NV_API_CALL os_free_spinlock(void *p) { NV_XNU_TRC; nv_xnu_spin *sp = (nv_xnu_spin *)p; if (sp) { IOSimpleLockFree(sp->l); kern_os_free(sp); } }
NvU64 NV_API_CALL os_acquire_spinlock(void *p) { NV_XNU_TRC; nv_xnu_spin *sp = (nv_xnu_spin *)p; return (NvU64)IOSimpleLockLockDisableInterrupt(sp->l); }
void  NV_API_CALL os_release_spinlock(void *p, NvU64 old) { NV_XNU_TRC; nv_xnu_spin *sp = (nv_xnu_spin *)p; IOSimpleLockUnlockEnableInterrupt(sp->l, (IOInterruptState)old); }

void     *NV_API_CALL os_alloc_rwlock(void) { NV_XNU_TRC; return IORWLockAlloc(); }
void      NV_API_CALL os_free_rwlock(void *p) { NV_XNU_TRC; if (p) IORWLockFree((IORWLock *)p); }
NV_STATUS NV_API_CALL os_acquire_rwlock_read(void *p) { NV_XNU_TRC; IORWLockRead((IORWLock *)p); return NV_OK; }
NV_STATUS NV_API_CALL os_acquire_rwlock_write(void *p) { NV_XNU_TRC; IORWLockWrite((IORWLock *)p); return NV_OK; }
NV_STATUS NV_API_CALL os_cond_acquire_rwlock_read(void *p) { NV_XNU_TRC; return lck_rw_try_lock(IORWLockGetMachLock((IORWLock *)p), LCK_RW_TYPE_SHARED) ? NV_OK : NV_ERR_TIMEOUT_RETRY; }
NV_STATUS NV_API_CALL os_cond_acquire_rwlock_write(void *p) { NV_XNU_TRC; return lck_rw_try_lock(IORWLockGetMachLock((IORWLock *)p), LCK_RW_TYPE_EXCLUSIVE) ? NV_OK : NV_ERR_TIMEOUT_RETRY; }
void      NV_API_CALL os_release_rwlock_read(void *p) { NV_XNU_TRC; IORWLockUnlock((IORWLock *)p); }
void      NV_API_CALL os_release_rwlock_write(void *p) { NV_XNU_TRC; IORWLockUnlock((IORWLock *)p); }

void *NV_API_CALL os_alloc_semaphore(NvU32 initial)
{ NV_XNU_TRC;
    semaphore_t *s = (semaphore_t *)kern_os_malloc(sizeof *s);
    if (!s) return NULL;
    if (semaphore_create(kernel_task, s, SYNC_POLICY_FIFO, (int)initial) != KERN_SUCCESS) { kern_os_free(s); return NULL; }
    return s;
}
void      NV_API_CALL os_free_semaphore(void *p) { NV_XNU_TRC; semaphore_t *s = (semaphore_t *)p; if (s) { semaphore_destroy(kernel_task, *s); kern_os_free(s); } }
NV_STATUS NV_API_CALL os_acquire_semaphore(void *p) { NV_XNU_TRC; return semaphore_wait(*(semaphore_t *)p) == KERN_SUCCESS ? NV_OK : NV_ERR_GENERIC; }
NV_STATUS NV_API_CALL os_cond_acquire_semaphore(void *p) { NV_XNU_TRC; return semaphore_wait_noblock(*(semaphore_t *)p) == KERN_SUCCESS ? NV_OK : NV_ERR_TIMEOUT_RETRY; }
NV_STATUS NV_API_CALL os_release_semaphore(void *p) { NV_XNU_TRC; semaphore_signal(*(semaphore_t *)p); return NV_OK; }

NvBool NV_API_CALL os_semaphore_may_sleep(void) { NV_XNU_TRC; return NV_TRUE; }
volatile thread_t nv_xnu_isr_thread = NULL;
volatile int nv_xnu_in_isr = 0;
NvBool NV_API_CALL os_is_isr(void) { return (nv_xnu_isr_thread != NULL && nv_xnu_isr_thread == current_thread()) ? NV_TRUE : NV_FALSE; }
NvBool NV_API_CALL os_is_administrator(void) { NV_XNU_TRC; return (kauth_getuid() == 0) ? NV_TRUE : NV_FALSE; }
NV_STATUS NV_API_CALL os_get_euid(NvU32 *pSecToken) { NV_XNU_TRC; if (!pSecToken) return NV_ERR_INVALID_ARGUMENT; *pSecToken = (NvU32)kauth_getuid(); return NV_OK; }

NvU64 NV_API_CALL os_get_monotonic_time_ns(void)    { NV_XNU_TRC; uint64_t ns; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns; }
NvU64 NV_API_CALL os_get_monotonic_time_ns_hr(void) { NV_XNU_TRC; uint64_t ns; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns; }
NV_STATUS NV_API_CALL os_get_system_time(NvU32 *sec, NvU32 *usec) { NV_XNU_TRC; clock_sec_t s; clock_usec_t us; clock_get_calendar_microtime(&s, &us); *sec = (NvU32)s; *usec = (NvU32)us; return NV_OK; }
// A battery means a notebook, and the firmware asks both questions to decide whether to run its mobile policy at
// all. Both used to answer a flat no, so a laptop was treated as a desktop no matter what it was running on.
extern "C" NvBool nv_xnu_power_is_notebook(void);   // os-xnu2.cpp: the NVPCF device or a battery in ACPI, with a platform-power boot-arg set
NvBool NV_API_CALL nv_is_chassis_notebook(void)
{
    NV_XNU_TRC;
    bool ac, bat; nv_xnu_power_state(&ac, &bat);
    return (bat || nv_xnu_power_is_notebook()) ? NV_TRUE : NV_FALSE;
}
NvBool NV_API_CALL nv_acpi_is_battery_present(void) { NV_XNU_TRC; bool ac, bat; nv_xnu_power_state(&ac, &bat); return bat ? NV_TRUE : NV_FALSE; }
NvBool NV_API_CALL nv_platform_supports_s0ix(void)  { NV_XNU_TRC; return NV_FALSE; }
NvBool NV_API_CALL os_is_nvswitch_present(void)     { NV_XNU_TRC; return NV_FALSE; }

NV_STATUS NV_API_CALL os_delay(NvU32 ms) { NV_XNU_TRC; IOSleep(ms); return NV_OK; }
NV_STATUS NV_API_CALL os_delay_us(NvU32 us) { NV_XNU_TRC; IODelay(us); return NV_OK; }
NvU64 NV_API_CALL os_get_cpu_frequency(void) { NV_XNU_TRC; return 0; }
NvU32 NV_API_CALL os_get_current_process(void) { NV_XNU_TRC; return (NvU32)proc_selfpid(); }
void  NV_API_CALL os_get_current_process_name(char *buf, NvU32 len) { NV_XNU_TRC; proc_selfname(buf, (int)len); }
NV_STATUS NV_API_CALL os_get_current_thread(NvU64 *id) { NV_XNU_TRC; *id = (NvU64)(uintptr_t)current_thread(); return NV_OK; }
void *NV_API_CALL os_get_pid_info(void) { NV_XNU_TRC; return NULL; }
void  NV_API_CALL os_put_pid_info(void *pid_info) { NV_XNU_TRC;}
NV_STATUS NV_API_CALL os_find_ns_pid(void *pid_info, NvU32 *ns_pid) { NV_XNU_TRC; return NV_ERR_NOT_SUPPORTED; }
NV_STATUS NV_API_CALL os_get_random_bytes(NvU8 *buf, NvU16 n) { NV_XNU_TRC; read_random(buf, n); return NV_OK; }

#define NV_XNU_MAX_PCI 256
static nv_xnu_pci_slot nv_xnu_slots[NV_XNU_MAX_PCI];
static int nv_xnu_nslots;
void nv_xnu_register_pci(IOPCIDevice *pci, NvU32 domain, NvU8 bus, NvU8 slot, NvU8 function)
{
    if (!pci) return;
    for (int i = 0; i < nv_xnu_nslots; i++) {
        nv_xnu_pci_slot *s = &nv_xnu_slots[i];
        if (s->pci == pci ||
            (s->domain == domain && s->bus == bus && s->slot == slot && s->function == function)) {
            return; // already registered
        }
    }
    // Retained: RM keeps these handles for config-space access for as long as the driver runs, and a device behind
    // Thunderbolt or a dock can be terminated meanwhile. The table lives as long as the kext.
    if (nv_xnu_nslots < NV_XNU_MAX_PCI) { pci->retain(); nv_xnu_slots[nv_xnu_nslots++] = { pci, domain, bus, slot, function }; }
}

// The RM enumerates the whole PCI tree through os_pci_init_handle to find the
// host bridge (FHB), root ports and P2P bridges for its chipset object. Only the
// GPU used to be registered here, so that enumeration came up empty and the RM
// logged "FHB/P2P/3DCTRL not found in cached bus topology" + "Unable to get PCI
// port handles". Walk every IOPCIDevice in the IORegistry and register them all
// so the RM sees the real topology.
void nv_xnu_register_all_pci(void)
{
    OSDictionary *match = IOService::serviceMatching("IOPCIDevice");
    if (!match) return;
    OSIterator *it = IOService::getMatchingServices(match);
    if (it) {
        OSObject *obj;
        while ((obj = it->getNextObject()) != NULL) {
            IOPCIDevice *pd = OSDynamicCast(IOPCIDevice, obj);
            if (pd) {
                nv_xnu_register_pci(pd, 0, pd->getBusNumber(), pd->getDeviceNumber(), pd->getFunctionNumber());
            }
        }
        it->release();
    }
    match->release();
}
void *NV_API_CALL os_pci_init_handle(NvU32 domain, NvU8 bus, NvU8 slot, NvU8 function, NvU16 *vendor, NvU16 *device)
{ NV_XNU_TRC;
    for (int i = 0; i < nv_xnu_nslots; i++) {
        nv_xnu_pci_slot *s = &nv_xnu_slots[i];
        if (s->domain == domain && s->bus == bus && s->slot == slot && s->function == function) {
            if (vendor) *vendor = s->pci->configRead16(0x00);
            if (device) *device = s->pci->configRead16(0x02);
            return s;
        }
    }
    return NULL;
}
#define NV_PCI_H(h) do { if (!(h)) { static bool _w; if (!_w) { _w = true; kprintf("NVRM-xnu: %s: NULL pci handle\n", __func__); } return NV_ERR_INVALID_ARGUMENT; } } while (0)
NV_STATUS NV_API_CALL os_pci_read_byte(void *h, NvU32 off, NvU8 *v)   { NV_XNU_TRC; NV_PCI_H(h); *v = ((nv_xnu_pci_slot *)h)->pci->configRead8(off);  return NV_OK; }
NV_STATUS NV_API_CALL os_pci_read_word(void *h, NvU32 off, NvU16 *v)  { NV_XNU_TRC; NV_PCI_H(h); *v = ((nv_xnu_pci_slot *)h)->pci->configRead16(off); return NV_OK; }
// The GPU's Product Device Identifier lives in NVIDIA's DVSEC 3 in PCIe extended config space; RM builds the GPU UUID
// from it the way NVIDIA's own driver does (nv-pci.c). A board without that capability answers NOT_SUPPORTED and RM
// falls back to the PBI read. The walk is bounded the way nv-pci.c bounds it: offsets 0x100..0xfff, DWORD aligned,
// at most (0x1000 - 0x100) / 8 links, since a malformed chain must not loop.
NV_STATUS NV_API_CALL nv_pci_read_gpu_pdi_from_dvsec(nv_state_t *nv, NvU64 *pdi)
{ NV_XNU_TRC;
    if (!nv || !pdi || !nv->handle) return NV_ERR_INVALID_ARGUMENT;
    IOPCIDevice *pci = ((nv_xnu_pci_slot *)nv->handle)->pci;
    if (!pci) return NV_ERR_INVALID_ARGUMENT;
    NvU32 cap = 0x100;
    for (NvU32 i = 0; i < (0x1000 - 0x100) / 8; i++) {
        if (cap < 0x100 || cap >= 0x1000 || (cap & 3)) return NV_ERR_INVALID_OFFSET;
        const NvU32 hdr0 = pci->extendedConfigRead32(cap);
        if (hdr0 == 0xffffffffu) return NV_ERR_INVALID_READ;
        if ((hdr0 & 0xffff) == 0x0023) {                       // DVSEC
            const NvU32 hdr1 = pci->extendedConfigRead32(cap + 0x4);
            const NvU32 hdr2 = pci->extendedConfigRead32(cap + 0x8);
            if ((hdr1 & 0xffff) == 0x10de && (hdr2 & 0xffff) == 0x3) {   // NVIDIA, DVSEC 3 = GPU PDI
                const NvU32 len = (hdr1 >> 20) & 0xfff;
                if (len < 0x14 || cap > 0x1000 - 0x14) return NV_ERR_INVALID_DATA;
                const NvU64 v = ((NvU64)pci->extendedConfigRead32(cap + 0x10) << 32) | pci->extendedConfigRead32(cap + 0xc);
                if (v == 0 || v == ~0ull) return NV_ERR_NOT_SUPPORTED;
                *pdi = v;
                return NV_OK;
            }
        }
        cap = (hdr0 >> 20) & 0xfff;
        if (cap == 0) return NV_ERR_NOT_SUPPORTED;
    }
    return NV_ERR_INVALID_OFFSET;
}
NV_STATUS NV_API_CALL os_pci_read_dword(void *h, NvU32 off, NvU32 *v) { NV_XNU_TRC; NV_PCI_H(h); *v = ((nv_xnu_pci_slot *)h)->pci->configRead32(off); return NV_OK; }
NV_STATUS NV_API_CALL os_pci_write_byte(void *h, NvU32 off, NvU8 v)   { NV_XNU_TRC; NV_PCI_H(h); ((nv_xnu_pci_slot *)h)->pci->configWrite8(off, v);  return NV_OK; }
NV_STATUS NV_API_CALL os_pci_write_word(void *h, NvU32 off, NvU16 v)  { NV_XNU_TRC; NV_PCI_H(h); ((nv_xnu_pci_slot *)h)->pci->configWrite16(off, v); return NV_OK; }
NV_STATUS NV_API_CALL os_pci_write_dword(void *h, NvU32 off, NvU32 v) { NV_XNU_TRC; NV_PCI_H(h); ((nv_xnu_pci_slot *)h)->pci->configWrite32(off, v); return NV_OK; }

struct nv_xnu_map { IOMemoryDescriptor *md; IOMemoryMap *map; void *va; NvU64 phys; NvU64 size; void *alias; };
extern "C" { void *nv_pm_alias(NvU64, NvU64, void **); void nv_pm_alias_drop(void *); bool nv_pm_is_gpu(NvU64, NvU64);
             void nv_pm_foreign(NvU64, NvU64, NvU32, void *); }
// Every kernel mapping RM makes is tracked here (VA -> physical for the framebuffer's overlap and aperture checks).
// WAS 1024: a resizable BAR1 has a 4 GB surface budget and the accelerator maps each allocation, so an RTX 3050 and
// an RTX 5070 filled the table after ~20 minutes; every later surface then had no physical address and was refused.
#define NV_XNU_MAX_MAPS 8192
static nv_xnu_map nv_xnu_maps[NV_XNU_MAX_MAPS];
static unsigned nv_xnu_maps_high;
// Two writers used to be able to pick the same free slot, and a release could clear an entry while a lookup
// was reading it, which is a double release of the same map or a lookup over a freed one. The writers
// (os_map_kernel_space, os_unmap_kernel_space) are the only paths that allocate or clear a slot and both run
// in thread context, so a mutex serialises them. The lookups, by contrast, are also reached from the
// framebuffer's interrupt path, where a mutex is not allowed, so they stay lock-free and are made safe by
// ordering instead: a slot's va is published LAST with a release store and cleared FIRST on teardown, so a
// lookup that sees a va sees the rest of that entry fully written, and never reads an entry being freed.
static IOLock *nv_xnu_maps_lock;
extern "C" bool nv_xnu_maps_init(void)
{
    if (!nv_xnu_maps_lock) nv_xnu_maps_lock = IOLockAlloc();
    return nv_xnu_maps_lock != NULL;
}
static inline void nv_xnu_map_publish(nv_xnu_map *m, IOMemoryDescriptor *md, IOMemoryMap *map,
                                      void *va, NvU64 phys, NvU64 size, void *alias)
{
    m->md = md; m->map = map; m->phys = phys; m->size = size; m->alias = alias;
    __atomic_store_n(&m->va, va, __ATOMIC_RELEASE);
}
void *NV_API_CALL os_map_kernel_space(NvU64 start, NvU64 size, NvU32 mode)
{
    IOOptionBits cache = (mode == NV_MEMORY_CACHED) ? kIOMapDefaultCache : (mode == NV_MEMORY_WRITECOMBINED ? kIOMapWriteCombineCache : kIOMapInhibitCache);
    kprintf("NVRM-xnu: >os_map_kernel_space start=0x%llx size=0x%llx mode=%u\n", start, size, mode);
    if (!nv_pm_is_gpu(start, size)) {
        void *cookie = NULL; void *ava = nv_pm_alias(start, size, &cookie);
        if (ava) {
            IOLockLock(nv_xnu_maps_lock);
            for (int i = 0; i < NV_XNU_MAX_MAPS; i++) if (nv_xnu_maps[i].va == NULL) {
                nv_xnu_map_publish(&nv_xnu_maps[i], NULL, NULL, ava, start, size, cookie);
                if ((unsigned)i + 1 > nv_xnu_maps_high) nv_xnu_maps_high = (unsigned)i + 1;
                break;
            }
            IOLockUnlock(nv_xnu_maps_lock);
            return ava;
        }
        nv_pm_foreign(start, size, mode, __builtin_return_address(0));
    }
    IOMemoryDescriptor *md = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress)start, (IOByteCount)size, kIODirectionInOut);
    if (!md) { kprintf("NVRM-xnu:   withPhysicalAddress FAILED\n"); }
    IOMemoryMap *map = md ? md->map(cache) : NULL;
    if (md && !map) { kprintf("NVRM-xnu:   md->map(cache=0x%x) FAILED\n", (unsigned)cache); md->release(); md = NULL; }
    void *va = map ? (void *)map->getVirtualAddress() : NULL;
    if (!va) return NULL;
    IOLockLock(nv_xnu_maps_lock);
    for (int i = 0; i < NV_XNU_MAX_MAPS; i++) if (nv_xnu_maps[i].va == NULL) {
        nv_xnu_map_publish(&nv_xnu_maps[i], md, map, va, start, size, NULL);
        if ((unsigned)i + 1 > nv_xnu_maps_high) nv_xnu_maps_high = (unsigned)i + 1;
        const unsigned high = nv_xnu_maps_high;
        IOLockUnlock(nv_xnu_maps_lock);
        kprintf("NVRM-xnu:   mapped -> 0x%llx (slot %d, high water %u/%u)\n",
                (unsigned long long)(uintptr_t)va, i, high, (unsigned)NV_XNU_MAX_MAPS);
        return va;
    }
    IOLockUnlock(nv_xnu_maps_lock);
    {
        static bool warned;
        if (!warned) { warned = true;
            kprintf("NVRM-xnu: *** nv_xnu_maps FULL at %u entries -- leaking bookkeeping for "
                    "0x%llx (+0x%llx). The mapping is still VALID and returned; raise "
                    "NV_XNU_MAX_MAPS. ***\n", (unsigned)NV_XNU_MAX_MAPS,
                    (unsigned long long)start, (unsigned long long)size); }
    }
    return va;
}
NvU64 nv_xnu_phys_for_kernel_va(const void *va)
{
    // Lookups stop at the high-water mark (every slot ever filled is below it), so a larger table costs nothing
    // until it is actually used.
    for (unsigned i = 0; i < nv_xnu_maps_high; i++) {
        const char *base = (const char *)__atomic_load_n(&nv_xnu_maps[i].va, __ATOMIC_ACQUIRE);
        if (base && (const char *)va >= base && (const char *)va < base + nv_xnu_maps[i].size)
            return nv_xnu_maps[i].phys + (NvU64)((const char *)va - base);
    }
    return 0;
}
void NV_API_CALL os_unmap_kernel_space(void *va, NvU64 size)
{ NV_XNU_TRC;
    IOLockLock(nv_xnu_maps_lock);
    for (unsigned i = 0; i < nv_xnu_maps_high; i++) if (nv_xnu_maps[i].va == va) {
        // The va goes first, so a lookup running beside this never walks into an entry being torn down.
        __atomic_store_n(&nv_xnu_maps[i].va, (void *)NULL, __ATOMIC_RELEASE);
        IOMemoryDescriptor *md = nv_xnu_maps[i].md; IOMemoryMap *map = nv_xnu_maps[i].map;
        void *alias = nv_xnu_maps[i].alias;
        nv_xnu_maps[i].md = NULL; nv_xnu_maps[i].map = NULL; nv_xnu_maps[i].alias = NULL;
        nv_xnu_maps[i].phys = 0; nv_xnu_maps[i].size = 0;
        IOLockUnlock(nv_xnu_maps_lock);
        if (alias) nv_pm_alias_drop(alias);
        else { if (map) map->release(); if (md) md->release(); }
        return;
    }
    IOLockUnlock(nv_xnu_maps_lock);
}
int nv_xnu_kmap_overlap(NvU64 phys, NvU64 len)
{
    for (unsigned i = 0; i < nv_xnu_maps_high; i++) {
        if (!__atomic_load_n(&nv_xnu_maps[i].va, __ATOMIC_ACQUIRE) || nv_xnu_maps[i].alias) continue;
        if (phys < nv_xnu_maps[i].phys + nv_xnu_maps[i].size && nv_xnu_maps[i].phys < phys + len) return 1;
    }
    return 0;
}
void  NV_API_CALL os_io_write_byte(NvU32 addr, NvU8 v)   { NV_XNU_TRC; __asm__ __volatile__("outb %0, %1" :: "a"(v), "d"((NvU16)addr)); }
void  NV_API_CALL os_io_write_word(NvU32 addr, NvU16 v)  { NV_XNU_TRC; __asm__ __volatile__("outw %0, %1" :: "a"(v), "d"((NvU16)addr)); }
void  NV_API_CALL os_io_write_dword(NvU32 addr, NvU32 v) { NV_XNU_TRC; __asm__ __volatile__("outl %0, %1" :: "a"(v), "d"((NvU16)addr)); }
NvU8  NV_API_CALL os_io_read_byte(NvU32 addr)  { NV_XNU_TRC; NvU8 v;  __asm__ __volatile__("inb %1, %0" : "=a"(v) : "d"((NvU16)addr)); return v; }
NvU16 NV_API_CALL os_io_read_word(NvU32 addr)  { NV_XNU_TRC; NvU16 v; __asm__ __volatile__("inw %1, %0" : "=a"(v) : "d"((NvU16)addr)); return v; }
NvU32 NV_API_CALL os_io_read_dword(NvU32 addr) { NV_XNU_TRC; NvU32 v; __asm__ __volatile__("inl %1, %0" : "=a"(v) : "d"((NvU16)addr)); return v; }

NV_STATUS NV_API_CALL os_registry_init(void) { NV_XNU_TRC; return NV_OK; }
NvBool NV_API_CALL os_is_vgx_hyper(void) { NV_XNU_TRC; return NV_FALSE; }
NvBool NV_API_CALL os_is_grid_supported(void) { NV_XNU_TRC; return NV_FALSE; }
NvBool NV_API_CALL os_is_efi_enabled(void) { NV_XNU_TRC; return NV_TRUE; }
NV_STATUS NV_API_CALL os_get_is_openrm(NvBool *b) { NV_XNU_TRC; *b = NV_TRUE; return NV_OK; }
void   NV_API_CALL os_disable_console_access(void) { NV_XNU_TRC;}
void   NV_API_CALL os_enable_console_access(void) { NV_XNU_TRC;}
NV_STATUS NV_API_CALL os_flush_cpu_cache_all(void) { NV_XNU_TRC; return NV_OK; }
NV_STATUS NV_API_CALL os_flush_user_cache(void) { NV_XNU_TRC; return NV_OK; }
void   NV_API_CALL os_flush_cpu_write_combine_buffer(void) { NV_XNU_TRC; __asm__ __volatile__("sfence" ::: "memory"); }

}
