#!/usr/bin/env python3
"""d04dd86 Metal metadata/binding batch, ported default-off behind NVMTL_META_CACHE=1.

Source gates plus compiled production snippets:
- nvmtl_surf_wrap_whole (partial IOSurface wrappers use private backing)
- nvmtl_air_analysis_cacheable and the function-constant row memo
- NVMTLResSet's direct-mapped cache (NVMTL_RESSET_CACHE=0 fallback)
- nvmtl_bind_slot + nvmtl_address_snapshot cached/incremental texture-address entries
  (NVMTL_ADDR_TEX_INC=0 fallback and NVMTL_ADDR_TEX_VERIFY diagnostic)
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
plugin = root / 'plugin'
dev = (plugin / 'NVMTLDevice.m').read_text()
lib = (plugin / 'NVMTLLibraryLoad.m').read_text()
objs = (plugin / 'NVMTLObjects.m').read_text()
objh = (plugin / 'NVMTLObjects.h').read_text()
vk = (plugin / 'nvmtl_vk.c').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


def section(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


# --- source gates -------------------------------------------------------------------------------------------------
check('master switch NVMTL_META_CACHE is explicit opt-in and default off',
      'const char *e = getenv("NVMTL_META_CACHE"); on = e && e[0] == \'1\';' in section(
          dev, 'static inline int nvmtl_meta_cache_on(void)', '\n}\n'))
check('surface wrap-whole helper and alias decision are master-gated',
      'static int nvmtl_surf_wrap_whole(' in dev and
      'if (nvmtl_meta_cache_on() && !nvmtl_surf_wrap_whole(surf, w, h, bpp)) return -1;' in dev and
      ': (nvmtl_meta_cache_on() && !nvmtl_surf_wrap_whole(surf, w, h, bpp)) ? "a part of the surface"' in dev)
check('surface cache key uses the byte key only when enabled and keeps the NSArray key in the else branch',
      'if (nvmtl_meta_cache_on()) {\n            const uint64_t k7[7]' in dev and
      'key = [NSData dataWithBytes:k7 length:sizeof k7];' in dev and
      'key = @[@(IOSurfaceGetID(surf)), @(plane), @(w), @(h), @(d.pixelFormat), @(t->_ropt), @(t->_fbo)];' in dev)
check('pixel-sampler log formatting is skipped only when enabled in release without opt-in logging',
      'if (!nvmtl_meta_cache_on() || !NVMTL_RELEASE || nvmtl_process_env_on())' in dev and
      'nvlog("pixel sampler: %s",s->_pixelState.description.UTF8String);' in dev)
check('AIR analysis cacheable helper requires the master switch, length and immutable marker',
      'static BOOL nvmtl_air_analysis_cacheable(NSString *ll)' in lib and
      'const char *e = getenv("NVMTL_META_CACHE"); on = e && e[0] == \'1\';' in
      section(lib, 'static BOOL nvmtl_air_analysis_cacheable', '\n}\n') and
      'return on && ll.length >= 4096 && objc_getAssociatedObject(ll, NVMTL_AIRTEXT_KEY) != nil;' in lib)
check('function-table fast reject and literal search are master-gated',
      'const BOOL meta = nvmtl_meta_cache_on();' in section(lib, 'BOOL nvmtl_air_reads_function_table', '\n}\n') and
      'if (meta && [air rangeOfString:@"_function_table" options:NSLiteralSearch].location == NSNotFound) return NO;' in lib and
      'if ([air rangeOfString:f options:(meta ? NSLiteralSearch : 0)].location != NSNotFound) return YES;' in lib)
check('function AIR key shares the digest on immutable text and still caches per function by default',
      'if (onText && (h = objc_getAssociatedObject(air, &kTextKey)))' in objs and
      'if (onText) objc_setAssociatedObject(air, &kTextKey, @(v), OBJC_ASSOCIATION_RETAIN);' in objs and
      'objc_setAssociatedObject(fn, &kKey, @(v), OBJC_ASSOCIATION_RETAIN_NONATOMIC);' in objs)
check('surface CPU dump early return and approximate clock are master-gated',
      'const int meta = nvmtl_meta_cache_on();\n    if (meta && (!rt || !rt->_surf)) return;' in objs and
      'uint64_t now = clock_gettime_nsec_np(meta ? CLOCK_UPTIME_RAW_APPROX : CLOCK_MONOTONIC_RAW);' in objs)
check('1D view acceptance is master-gated with the old strict check in the off branch',
      'const BOOL viewBad = nvmtl_meta_cache_on()' in objs and
      '&& [self nvi]->mtl_type != (uint32_t)tt)' in objs and
      '([self nvi]->mtl_type > 1 || (tt == MTLTextureType1D && slices.length != 1))' in objs)
check('function-constant row helper memoizes only through nvmtl_air_analysis_cacheable and is used under the master gate',
      'static NSArray *nvmtl_air_fc_rows(NSString *air, NSUInteger *rows)' in objs and
      'const BOOL onText = nvmtl_air_analysis_cacheable(air);' in section(
          objs, 'static NSArray *nvmtl_air_fc_rows', '\n\n@implementation NVMTLFunction') and
      objs.count('nvmtl_air_fc_rows(') == 3 and
      'if (nvmtl_meta_cache_on()) {\n            NSUInteger rows = 0;\n            NSArray *fr = nvmtl_air_fc_rows(_air, &rows);' in objs and
      'if (nvmtl_meta_cache_on()) {\n            for (NSDictionary *r in nvmtl_air_fc_rows(air, NULL))' in objs)
check('endEncoding visibility grouping allocation is skipped only when enabled and empty',
      'if (!nvmtl_meta_cache_on() || _visRecords.count) {' in objs)
rs = objs[objs.index('@implementation NVMTLResSet'):]
rs = rs[:rs.index('\n@end')]
check('NVMTLResSet direct-mapped cache is master-gated with NVMTL_RESSET_CACHE=0 fallback',
      '#define NVMTL_RESSET_DM 128' in rs and
      'on = (m && m[0] == \'1\') && !(e && e[0] == \'0\');' in rs and
      'if (dm && _dm && _dm[nvmtl_resset_dm_slot(p)] == p)' in rs and
      'if (!_dm) _dm = calloc(NVMTL_RESSET_DM, sizeof *_dm);' in rs and
      'if (_dm) memset(_dm, 0, NVMTL_RESSET_DM * sizeof *_dm);' in rs and
      'free(_dm); _dm = NULL;' in rs and
      'const void **_dm;' in objh and 'const void *_dm[' not in objh)
vk_opts = section(vk, 'static int g_addr_tex_inc, g_addr_tex_verify;', 'static int nvmtl_bind_slot(')
check('texture-address cache options require the master switch and keep both fallbacks',
      'const int meta = nvmtl_meta_cache_on();' in vk_opts and
      'g_addr_tex_inc = meta && !(inc && inc[0] == \'0\');' in vk_opts and
      'g_addr_tex_verify = meta && verify && verify[0] == \'1\';' in vk_opts)
check('binding slots mark dirty/invalidate only under the master switch',
      'if (nvmtl_meta_cache_on() && binding >= NVMTL_NBUF && binding < NVMTL_NBUF + NVMTL_NTEX) {' in vk and
      'if (nvmtl_addr_tex_inc_on()) t->address_tex_dirty[set][k >> 6] |= 1ull << (k & 63);' in vk and
      'else t->address_tex_valid[set] = 0;' in vk)
check('address snapshot uses the cache under the master switch and keeps the old rebuild loop in the else',
      'if (nvmtl_meta_cache_on()) {\n        // d04dd86: a changed slot marks its entry' in vk and
      'memcpy(addresses + 2 * NVMTL_NBUF, t->address_tex[which], sizeof t->address_tex[which]);' in vk and
      'addresses[2 * NVMTL_NBUF + i] = (s && s->kind == NVMTL_SLOT_TEX && s->h) ? (uint64_t)s->size : 0;' in vk)
snap_opts = section(vk, 'static int g_snap_walk;', 'static VkDescriptorSet nvmtl_snapshot_set_md(')
check('sparse descriptor walk is master-gated with NVMTL_SNAP_WALK=0 fallback',
      'g_snap_walk = nvmtl_meta_cache_on() && !(e && e[0] == \'0\');' in snap_opts and
      'const int sparse = mask && nvmtl_meta_cache_on() && nvmtl_snap_walk_on();' in vk and
      'if (sparse) {\n            while (i < NVMTL_STEX_BASE' in vk)
check('legacy sub-switches never enable features without NVMTL_META_CACHE=1',
      'on = !(e && e[0] == \'0\')' not in vk_opts and
      'g_snap_walk = !(e && e[0] == \'0\')' not in snap_opts and
      'on = !(e && e[0] == \'0\');' not in rs)

with tempfile.TemporaryDirectory() as td:
    d = pathlib.Path(td)

    # --- nvmtl_surf_wrap_whole ------------------------------------------------------------------------------------
    fn = section(dev, 'static int nvmtl_surf_wrap_whole(', '\n}\n') + '\n}\n'
    harness = r'''
#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
typedef void *IOSurfaceRef;
typedef struct { size_t width, height, ew, bytes; } Surf;
static size_t IOSurfaceGetWidth(IOSurfaceRef s) { return ((Surf *)s)->width; }
static size_t IOSurfaceGetHeight(IOSurfaceRef s) { return ((Surf *)s)->height; }
static size_t IOSurfaceGetElementWidth(IOSurfaceRef s) { return ((Surf *)s)->ew; }
static size_t IOSurfaceGetBytesPerElement(IOSurfaceRef s) { return ((Surf *)s)->bytes; }
''' + fn + r'''
int main(void) {
    Surf base = { 100, 50, 1, 4 };
    printf("%d %d %d %d %d %d %d %d\n",
        nvmtl_surf_wrap_whole(&base, 100, 50, 4),
        nvmtl_surf_wrap_whole(&base, 99, 50, 4),
        nvmtl_surf_wrap_whole(&base, 100, 49, 4),
        nvmtl_surf_wrap_whole(&base, 100, 50, 0),
        nvmtl_surf_wrap_whole(&(Surf){101,50,1,4}, 100, 50, 4),
        nvmtl_surf_wrap_whole(&(Surf){100,50,1,0}, 100, 50, 4),
        nvmtl_surf_wrap_whole(&(Surf){0,50,1,4}, 100, 50, 4),
        nvmtl_surf_wrap_whole(&(Surf){101,50,2,2}, 26, 50, 4));
    return 0;
}
'''
    src = d / 'surf.c'; exe = d / 'surf'
    src.write_text(harness)
    r = subprocess.run(['xcrun', 'clang', '-O1', str(src), '-o', str(exe)], capture_output=True, text=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.strip() if r.returncode == 0 else ''
    check('surf_wrap_whole covers all visible pixels, not row padding, and refuses partial/zero shapes',
          r.returncode == 0 and out == '1 0 0 1 0 0 0 1', out or r.stderr[-400:])

    # --- AIR analysis cacheable + FC rows memo --------------------------------------------------------------------
    air_helpers = section(lib, 'static const void *NVMTL_AIRTEXT_KEY', '// NVMTL_AIR_HASH_REUSE=1')
    fc_helpers = section(objs, 'static NSArray *nvmtl_air_fc_rows(', '\n\n@implementation NVMTLFunction')
    harness = r'''
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define nvlog(...) ((void)0)
''' + air_helpers + '\n' + fc_helpers + r'''
int main(void) {
    NSString *pad = [@"" stringByPaddingToLength:4200 withString:@"x" startingAtIndex:0];
    NSString *row1 = @"!1 = !{!\"x\", !\".MTL_FC_INIT_FLOAT\", !\"float\", !\"c1\", i32 3, i1 true}";
    NSString *row2 = @"!2 = !{!\"x\", !\".MTL_FC_INIT_UINT\", !\"uint\", !\"c2\", i32 7, i1 false}";
    NSString *air = [NSString stringWithFormat:@"%@\n%@\n%@\n", pad, row1, row2];
    nvmtl_air_text_made(air);
    NSUInteger nrows1 = 0, nrows2 = 0;
    NSArray *r1 = nvmtl_air_fc_rows(air, &nrows1);
    NSArray *r2 = nvmtl_air_fc_rows(air, &nrows2);
    NSDictionary *e0 = r1.count ? r1[0] : nil;
    NSArray *empty = nvmtl_air_fc_rows(@"", NULL);
    NSString *shortAir = @"!1 = !{!\"x\", !\".MTL_FC_INIT_FLOAT\", !\"float\", !\"c1\", i32 3, i1 true}";
    NSArray *s1 = nvmtl_air_fc_rows(shortAir, NULL), *s2 = nvmtl_air_fc_rows(shortAir, NULL);
    NSString *unmarked = [[NSString alloc] initWithData:[air dataUsingEncoding:NSUTF8StringEncoding] encoding:NSUTF8StringEncoding];
    NSArray *u1 = nvmtl_air_fc_rows(unmarked, NULL), *u2 = nvmtl_air_fc_rows(unmarked, NULL);
    NSString *bad = [pad stringByAppendingString:@"\n!9 = !{!\"x\", !\".MTL_FC_INIT_FLOAT\"}\n"];
    NSUInteger badRows = 0;
    NSArray *br = nvmtl_air_fc_rows(bad, &badRows);
    printf("cache=%d memo=%d rows=%lu,%lu count=%lu,%lu empty=%lu short=%d,%d unmarked=%d,%d bad=%lu,%lu name=%s type=%s idx=%ld req=%d,%d\n",
        nvmtl_air_analysis_cacheable(air), r1 == r2, (unsigned long)nrows1, (unsigned long)nrows2,
        (unsigned long)r1.count, (unsigned long)r2.count, (unsigned long)empty.count,
        nvmtl_air_analysis_cacheable(shortAir), s1 == s2,
        nvmtl_air_analysis_cacheable(unmarked), u1 == u2,
        (unsigned long)badRows, (unsigned long)br.count,
        e0 ? [e0[@"name"] UTF8String] : "-", e0 ? [e0[@"type"] UTF8String] : "-", e0 ? [e0[@"index"] longValue] : -1L,
        e0 ? [e0[@"required"] boolValue] : -1, r1.count > 1 ? [r1[1][@"required"] boolValue] : -1);
    return 0;
}
'''
    src = d / 'air.m'; exe = d / 'air'
    src.write_text(harness)
    r = subprocess.run(['xcrun', 'clang', '-fobjc-arc', '-O1', '-framework', 'Foundation', str(src), '-o', str(exe)],
                       capture_output=True, text=True)
    if r.returncode:
        check('AIR analysis helper block compiles', False, r.stderr[-800:])
        exe = None
    else:
        def air_run(env):
            e = dict(os.environ)
            for k in ('NVMTL_META_CACHE', 'NVMTL_AIR_HASH_REUSE'):
                e.pop(k, None)
            e.update(env)
            return subprocess.run([str(exe)], capture_output=True, text=True, env=e).stdout.strip()
        o0 = air_run({})
        check('AIR cache off by default: marked text is not cacheable and FC rows are not memoized',
              'cache=0 memo=0 rows=2,2 count=2,2 empty=0 short=0,0 unmarked=0,0 bad=1,0 name=c1 type=float idx=3 req=1,0' in o0, o0)
        om = air_run({'NVMTL_META_CACHE': '1'})
        check('AIR cache enabled: marked long text memoizes identical FC rows, short/external text stays per-call',
              'cache=1 memo=1 rows=2,2 count=2,2 empty=0 short=0,0 unmarked=0,0 bad=1,0 name=c1 type=float idx=3 req=1,0' in om, om)
        oz = air_run({'NVMTL_META_CACHE': '0', 'NVMTL_AIR_HASH_REUSE': '1'})
        check('AIR cache off with NVMTL_META_CACHE=0 and AIR reuse on remains off',
              'cache=0 memo=0' in oz, oz)

    # --- NVMTLResSet direct-mapped cache --------------------------------------------------------------------------
    iface = re.search(r'@interface NVMTLResSet : NSMutableSet .*?@end', objh, re.S).group(0)
    impl = objs[objs.index('static NSMutableSet *nvmtl_identity_set('):objs.index('@implementation NVMTLResSet')]
    impl += objs[objs.index('@implementation NVMTLResSet'):]
    impl = impl[:impl.index('\n@end') + len('\n@end')]
    harness = r'''
#import <Foundation/Foundation.h>
#include <assert.h>
#include <os/lock.h>
#include <stdatomic.h>
#include <stdlib.h>
static _Atomic unsigned long gRes2Tick;
static long refs;
static void nvmtl_resref(id o, int d) { (void)o; refs += d; }
static BOOL nvmtl_resset_arg_ok(const void *op, void *ret) { (void)op; (void)ret; return YES; }
''' + iface + '\n' + impl + r'''
@interface Tok : NSObject @end
@implementation Tok @end
static int has_dm(NVMTLResSet *s, id o) {
    const void *p = (__bridge const void *)o;
    for (unsigned i = 0; s->_dm && i < 128; i++) if (s->_dm[i] == p) return 1;
    return 0;
}
int main(void) { @autoreleasepool {
    NVMTLResSet *set = [NVMTLResSet new];
    Tok *a = [Tok new], *b = [Tok new];
    [set addObject:a];
    int dm1 = has_dm(set, a);
    [set addObject:a];
    long count1 = (long)set.count;
    [set addObject:b];
    long count2 = (long)set.count;
    [set removeObject:a];
    int afterRemove = !has_dm(set, a) && has_dm(set, b);
    [set nvmtlTakeAll];
    int afterTake = !has_dm(set, b);
    [set addObject:b];
    int reAdd = has_dm(set, b);
    [set removeAllObjects];
    int afterClear = !has_dm(set, b);
    printf("dm1=%d count=%ld,%ld afterRemove=%d afterTake=%d reAdd=%d afterClear=%d refs=%ld\n",
           dm1, count1, count2, afterRemove, afterTake, reAdd, afterClear, refs);
    return 0;
} }
'''
    src = d / 'resset.m'; exe = d / 'resset'
    src.write_text(harness)
    r = subprocess.run(['xcrun', 'clang', '-fobjc-arc', '-O1', '-framework', 'Foundation', str(src), '-o', str(exe)],
                       capture_output=True, text=True)
    if r.returncode:
        check('NVMTLResSet direct-map harness compiles', False, r.stderr[-800:])
    else:
        def rs_run(env):
            e = dict(os.environ)
            for k in ('NVMTL_META_CACHE', 'NVMTL_RESSET_CACHE'):
                e.pop(k, None)
            e.update(env)
            return subprocess.run([str(exe)], capture_output=True, text=True, env=e).stdout.strip()
        o0 = rs_run({})
        check('NVMTLResSet off by default: no _dm entry written; membership/refcounts unchanged',
              o0 == 'dm1=0 count=1,2 afterRemove=0 afterTake=1 reAdd=0 afterClear=1 refs=0', o0)
        om = rs_run({'NVMTL_META_CACHE': '1'})
        check('NVMTLResSet enabled: _dm caches retained members and clears on remove, takeAll and removeAll',
              om == 'dm1=1 count=1,2 afterRemove=1 afterTake=1 reAdd=1 afterClear=1 refs=0', om)
        of = rs_run({'NVMTL_META_CACHE': '1', 'NVMTL_RESSET_CACHE': '0'})
        check('NVMTLResSet NVMTL_RESSET_CACHE=0 falls back to MRU only',
              of == 'dm1=0 count=1,2 afterRemove=0 afterTake=1 reAdd=0 afterClear=1 refs=0', of)

    # --- texture-address cache: bind_slot + address_snapshot ------------------------------------------------------
    opts = section(vk, 'static int g_addr_tex_inc, g_addr_tex_verify;', 'static int nvmtl_bind_slot(')
    bind = vk[vk.index('static int nvmtl_bind_slot('):]
    bind = bind[:bind.index('\n}\n') + 3]
    snap = vk[vk.index('static int nvmtl_address_snapshot('):]
    snap = snap[:snap.index('\n}\n') + 3]
    harness = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
#include <stdatomic.h>
#define nvlog(...) ((void)0)
static int nvmtl_meta_cache_on(void) { const char *e = getenv("NVMTL_META_CACHE"); return e && e[0] == '1'; }
#define NVMTL_NBUF 32
#define NVMTL_NTEX 128
#define NVMTL_NBIND 321
#define NVMTL_TABLES_PER_PAGE 256
#define NVMTL_TABLE_BYTES ((2 * NVMTL_NBUF + NVMTL_NTEX) * sizeof(uint64_t))
#define NVMTL_LV_PAGE 1
enum { NVMTL_SLOT_NONE = 0, NVMTL_SLOT_BUF, NVMTL_SLOT_TEX, NVMTL_SLOT_SAMP, NVMTL_SLOT_TEXBUF };
typedef struct { uint8_t kind; void *h; size_t off; size_t size; uint64_t address; } nvmtl_slot;
typedef struct { void *map; void *buf; uint64_t size; } nvk_buffer;
typedef struct nvmtl_bindtable {
    nvmtl_slot s[2][NVMTL_NBIND];
    uint8_t dirty[2]; uint64_t chg[2][4]; uint64_t texgen[2];
    uint64_t address_tex[2][NVMTL_NTEX]; uint8_t address_tex_valid[2];
    uint64_t address_tex_dirty[2][(NVMTL_NTEX + 63) / 64];
} nvmtl_bindtable;
typedef struct nvmtl_address_page { nvk_buffer buffer; struct nvmtl_address_page *next; int life; } nvmtl_address_page;
typedef struct nvk_cmdbuf {
    void *table; nvmtl_address_page *address_pages; unsigned address_count;
    uint32_t icb_slot, icb_ntabs; const uint64_t *icb_tabs[2];
} nvk_cmdbuf;
typedef void *VkBuffer;
typedef uint64_t VkDeviceSize;
typedef struct { void *buffer; uint64_t offset; uint64_t range; } VkDescriptorBufferInfo;
typedef struct { int x; } nvmtl_pl_state;
static nvmtl_pl_state g_pl; static pthread_mutex_t g_pl_lock = PTHREAD_MUTEX_INITIALIZER;
static void nvmtl_pl_made(void *p) { (void)p; }
static nvk_buffer g_dummyBuf = { .buf = (void *)0x1000 };
static int nvmtl_handle_plausible(const void *h) { return h != NULL; }
static void nvmtl_hz_slot_bound(nvk_cmdbuf *c, nvmtl_bindtable *t, uint32_t set, uint32_t b, uint8_t k, void *h) {
    (void)c; (void)t; (void)set; (void)b; (void)k; (void)h;
}
static nvmtl_address_page *nvmtl_keep_page_pop(void) { return NULL; }
static void nvmtl_live_relabel(nvk_buffer *b, int why) { (void)b; (void)why; }
static uint64_t nvmtl_vk_buffer_address(const nvk_buffer *b) { return (uint64_t)(uintptr_t)b->buf; }
static void nvmtl_vk_buffer_destroy(nvk_buffer *b) { free(b->map); memset(b, 0, sizeof *b); }
static int nvmtl_vk_buffer_create(uint64_t size, int flags, nvk_buffer *out) {
    (void)flags; out->map = calloc(1, (size_t)size); out->buf = (void *)0x2000; out->size = size; return out->map ? 0 : -1;
}
''' + opts + '\n' + bind + '\n' + snap + r'''
static int snap_one(nvk_cmdbuf *c, uint32_t which, uint64_t *addr_out) {
    VkDescriptorBufferInfo out;
    if (nvmtl_address_snapshot(c, which, &out)) return -1;
    nvmtl_address_page *p = c->address_pages;
    unsigned slot = (c->address_count - 1) % NVMTL_TABLES_PER_PAGE;
    addr_out[0] = (uint64_t)(uintptr_t)out.buffer; addr_out[1] = out.offset; addr_out[2] = out.range;
    uint64_t *a = (uint64_t *)((uint8_t *)p->buffer.map + slot * NVMTL_TABLE_BYTES);
    addr_out[3] = a[2 * NVMTL_NBUF + 5]; addr_out[4] = a[2 * NVMTL_NBUF + 7];
    addr_out[5] = a[2]; addr_out[6] = a[NVMTL_NBUF]; addr_out[7] = a[2 * NVMTL_NBUF + 1];
    return 0;
}
int main(void) {
    nvmtl_bindtable *t = calloc(1, sizeof *t);
    nvk_cmdbuf c = {0}; c.table = t;
    uint64_t a[8];
    int inc = nvmtl_addr_tex_inc_on(), verify = nvmtl_addr_tex_verify_on();
    /* first texture at slot 5, size already set as bind_texture_view does after bind_slot */
    t->s[0][NVMTL_NBUF + 5].size = 0x5555;
    nvmtl_bind_slot(&c, 0, NVMTL_NBUF + 5, NVMTL_SLOT_TEX, (void *)0x10000, 0);
    int pre_valid = t->address_tex_valid[0], pre_dirty = t->address_tex_dirty[0][0] != 0;
    if (snap_one(&c, 0, a)) return 2;
    int after_valid = t->address_tex_valid[0], after_dirty = t->address_tex_dirty[0][0] != 0;
    uint64_t p5 = a[3];
    /* buffer-only change leaves the texture cache untouched */
    t->s[0][2].address = 0x9000; t->s[0][2].size = 0x40;
    nvmtl_bind_slot(&c, 0, 2, NVMTL_SLOT_BUF, (void *)0x30000, 8);
    int buf_dirty = t->address_tex_dirty[0][0] != 0;
    if (snap_one(&c, 0, a)) return 2;
    uint64_t p5b = a[3], pbuf = a[5];
    /* texture view change dirties only its entry; size is written after bind_slot */
    nvmtl_bind_slot(&c, 0, NVMTL_NBUF + 7, NVMTL_SLOT_TEX, (void *)0x10008, 0);
    t->s[0][NVMTL_NBUF + 7].size = 0x7777;
    int dirty7 = (t->address_tex_dirty[0][0] >> 7) & 1;
    int valid_after_dirty = t->address_tex_valid[0];
    if (snap_one(&c, 0, a)) return 2;
    uint64_t p5c = a[3], p7 = a[4]; int dirty7_after = t->address_tex_dirty[0][0] != 0;
    /* rebind same handle with a new size (as a recycled view slot could) is not a bind_slot change; a new handle is */
    nvmtl_bind_slot(&c, 0, NVMTL_NBUF + 7, NVMTL_SLOT_TEX, (void *)0x10010, 0);
    t->s[0][NVMTL_NBUF + 7].size = 0x8888;
    int valid_after_rebind = t->address_tex_valid[0], dirty_after_rebind = t->address_tex_dirty[0][0] != 0;
    if (snap_one(&c, 0, a)) return 2;
    uint64_t p7b = a[4];
    /* unbind slot 5 */
    nvmtl_bind_slot(&c, 0, NVMTL_NBUF + 5, NVMTL_SLOT_NONE, NULL, 0);
    if (snap_one(&c, 0, a)) return 2;
    uint64_t p5gone = a[3];
    /* second set keeps its own cache, and writes its table into the next page slot */
    t->s[1][NVMTL_NBUF + 5].size = 0xaaaa;
    nvmtl_bind_slot(&c, 1, NVMTL_NBUF + 5, NVMTL_SLOT_TEX, (void *)0x20000, 0);
    if (snap_one(&c, 1, a)) return 2;
    uint64_t p1_5 = a[3]; int valid1 = t->address_tex_valid[1];
    printf("inc=%d verify=%d pre=%d,%d post=%d,%d p5=%llx p5b=%llx buf=%llx pbuf=%llx dirty7=%d validDirty=%d p5c=%llx p7=%llx dirtyAfter=%d validRebind=%d dirtyRebind=%d p7b=%llx p5gone=%llx p1_5=%llx valid1=%d\n",
        inc, verify, pre_valid, pre_dirty, after_valid, after_dirty,
        (unsigned long long)p5, (unsigned long long)p5b, (unsigned long long)buf_dirty, (unsigned long long)pbuf,
        dirty7, valid_after_dirty, (unsigned long long)p5c, (unsigned long long)p7, dirty7_after,
        valid_after_rebind, dirty_after_rebind, (unsigned long long)p7b, (unsigned long long)p5gone,
        (unsigned long long)p1_5, valid1);
    return 0;
}
'''
    src = d / 'addr.c'; exe = d / 'addr'
    src.write_text(harness)
    r = subprocess.run(['xcrun', 'clang', '-O1', '-std=gnu11', '-pthread', str(src), '-o', str(exe)],
                       capture_output=True, text=True)
    if r.returncode:
        check('texture-address cache harness compiles', False, r.stderr[-1200:])
    else:
        def ad_run(env):
            e = dict(os.environ)
            for k in ('NVMTL_META_CACHE', 'NVMTL_ADDR_TEX_INC', 'NVMTL_ADDR_TEX_VERIFY', 'NVMTL_SNAP_WALK'):
                e.pop(k, None)
            e.update(env)
            return subprocess.run([str(exe)], capture_output=True, text=True, env=e).stdout.strip()

        def parse_addr(out):
            return dict(kv.split('=') for kv in out.split())

        o0 = ad_run({'NVMTL_ADDR_TEX_INC': '1', 'NVMTL_ADDR_TEX_VERIFY': '1'})
        v0 = parse_addr(o0)
        check('address cache off by default even when sub-switches are set: no cache valid flag, old loop still fills entries',
              v0.get('inc') == '0' and v0.get('verify') == '0' and
              v0.get('pre') == '0,0' and v0.get('post') == '0,0' and
              v0.get('p5') == '5555' and v0.get('p5c') == '5555' and v0.get('p7') == '7777' and
              v0.get('p7b') == '8888' and v0.get('p5gone') == '0' and v0.get('p1_5') == 'aaaa' and v0.get('valid1') == '0',
              o0)
        om = ad_run({'NVMTL_META_CACHE': '1'})
        vm = parse_addr(om)
        check('enabled address cache: first snapshot validates, texture changes dirty only their entry, buffer changes do not, unbind clears',
              vm.get('inc') == '1' and vm.get('verify') == '0' and
              vm.get('pre') == '0,1' and vm.get('post') == '1,0' and vm.get('p5') == '5555' and
              vm.get('buf') == '0' and vm.get('p5b') == '5555' and vm.get('pbuf') == '9008' and
              vm.get('dirty7') == '1' and vm.get('validDirty') == '1' and
              vm.get('p5c') == '5555' and vm.get('p7') == '7777' and vm.get('dirtyAfter') == '0' and
              vm.get('validRebind') == '1' and vm.get('dirtyRebind') == '1' and vm.get('p7b') == '8888' and
              vm.get('p5gone') == '0' and vm.get('p1_5') == 'aaaa' and vm.get('valid1') == '1',
              om)
        ov = ad_run({'NVMTL_META_CACHE': '1', 'NVMTL_ADDR_TEX_VERIFY': '1'})
        vv = parse_addr(ov)
        check('enabled address cache with NVMTL_ADDR_TEX_VERIFY=1 produces no mismatch and same entries',
              vv.get('verify') == '1' and vv.get('p5') == '5555' and vv.get('p7') == '7777' and
              vv.get('p7b') == '8888' and vv.get('p5gone') == '0', ov)
        of = ad_run({'NVMTL_META_CACHE': '1', 'NVMTL_ADDR_TEX_INC': '0'})
        vf = parse_addr(of)
        check('enabled NVMTL_ADDR_TEX_INC=0 fallback invalidates the whole cache on texture change and rebuilds all entries',
              vf.get('inc') == '0' and vf.get('post') == '1,0' and
              vf.get('p5') == '5555' and vf.get('p7') == '7777' and vf.get('p5c') == '5555' and vf.get('p7b') == '8888' and
              vf.get('p5gone') == '0' and vf.get('p1_5') == 'aaaa' and vf.get('valid1') == '1' and
              vf.get('validDirty') == '0' and vf.get('dirty7') == '0' and
              vf.get('validRebind') == '0' and vf.get('dirtyRebind') == '0', of)

    # --- sparse mask index walk (production loop head) -----------------------------------------------------------
    walk_head = section(vk, '    const int sparse = mask && nvmtl_meta_cache_on() && nvmtl_snap_walk_on();',
                        '        if (!NVMTL_E78_HAS(mask, i)) continue;') + '        if (!NVMTL_E78_HAS(mask, i)) continue;\n'
    harness = r"""
#include <stdio.h>
#include <stdint.h>
#define NVMTL_STEX_BASE 193
#define NVMTL_E78_HAS(m, i) (!(m) || (((m)[(i) >> 6] >> ((i) & 63)) & 1))
static int walk_on;
static int nvmtl_meta_cache_on(void) { return 1; }
static int nvmtl_snap_walk_on(void) { return walk_on; }
static unsigned walk(const uint64_t *mask, unsigned *out) {
    unsigned n = 0;
""" + walk_head + r"""        out[n++] = i;
    }
    return n;
}
int main(void) {
    unsigned out[300], bad = 0;
    uint64_t all[4] = { ~0ull, ~0ull, ~0ull, ~0ull };
    walk_on = 0;
    unsigned n0 = walk(all, out);
    for (unsigned i = 0; i < 193; i++) if (i >= n0 || out[i] != i) bad |= 1;
    if (n0 != 193) bad |= 1;
    walk_on = 1;
    unsigned nn = walk(NULL, out);
    if (nn != 193) bad |= 2;
    for (unsigned i = 0; i < 193; i++) if (i >= nn || out[i] != i) bad |= 2;
    uint64_t zero[4] = { 0, 0, 0, 0 };
    if (walk(zero, out) != 0) bad |= 4;
    uint64_t sel[4] = { (1ull << 0) | (1ull << 5) | (1ull << 63), (1ull << 0) | (1ull << 63), (1ull << 0), (1ull << 0) | (1ull << 1) };
    unsigned ns = walk(sel, out);
    unsigned want[] = { 0, 5, 63, 64, 127, 128, 192 };
    if (ns != 7) bad |= 8;
    for (unsigned i = 0; i < 7 && i < ns; i++) if (out[i] != want[i]) bad |= 8;
    uint64_t high[4] = { 0, 0, 0, 1ull << 0 };
    unsigned nh = walk(high, out);
    if (nh != 1 || out[0] != 192) bad |= 16;
    unsigned na = walk(all, out);
    if (na != 193) bad |= 32;
    for (unsigned i = 0; i < 193 && i < na; i++) if (out[i] != i) bad |= 32;
    printf("%u\n", bad);
    return 0;
}
"""
    src = d / 'walk.c'; exe = d / 'walk'
    src.write_text(harness)
    r = subprocess.run(['xcrun', 'clang', '-O1', str(src), '-o', str(exe)], capture_output=True, text=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.strip() if r.returncode == 0 else ''
    check('sparse descriptor walk visits exactly the mask bits in ascending order, masks out past STEX_BASE, and keeps the full walk when off/null',
          r.returncode == 0 and out == '0', out or r.stderr[-500:])

if fails:
    print(f'FAILED: {fails} checks')
    sys.exit(1)
print('PASS: d04dd86 metadata batch gated default-off; surface, AIR, ResSet and address-table caches verified')
