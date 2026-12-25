#!/usr/bin/env python3
"""WindowServer plugin performance port (upstream PR #795 + PR #796), default-off controls.

P1 of the post-P4 plan:
  #795 defer WindowServer's imported-page surface uploads (`NVMTL_WS_DEFER`)
  #796 keep WindowServer's read-only private surface images briefly for untagged surfaces
       (`NVMTL_WS_PRIVATE_NEW`, `NVMTL_WS_PRIVATE_KEEP_MB`, `NVMTL_WS_PRIVATE_KEEP_MS`)

Both ports are opt-in and default OFF in this fork until hardware validation. These tests check the
source contracts of the deferral ownership/ordering, the private-image eligibility gates, the bounded
keep cache, and negative controls for the unsafe forms upstream rejected (render-target private images,
unbarriered overwrites, missing default-off gates).
"""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
dev = (root / 'plugin/NVMTLDevice.m').read_text()
vk = (root / 'plugin/nvmtl_vk.c').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


def bounds(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


# --- #795 deferred imported-page host upload: gating and ordering -------------------------------------
defer_fun = bounds(vk, 'static int nvws_defer_on(void)', '\n}\n')
check('NVMTL_WS_DEFER is default off and only explicit modes enable it',
      'if (!e || !*e || !strcmp(e, "0")) on = 0;' in defer_fun and
      'else if (!strcmp(e, "all")) on = 1;' in defer_fun and
      'else if (!strcmp(e, "1") || !strcmp(e, "windowserver") || !strcmp(e, "ws")) on = ws;' in defer_fun and
      'else on = 0;' in defer_fun and
      'getprogname()' in defer_fun and '!strcmp(m, "WindowServer")' in defer_fun)
check('negative control: absent env does not fall through to WindowServer-on',
      'else { const char *m = getprogname(); on = m && !strcmp(m, "WindowServer"); }' not in defer_fun)

write_host = bounds(vk, 'int nvmtl_vk_image_write_host(nvk_queue *q, nvk_image *img, void *base, size_t row_bytes, size_t bytes, nvk_buffer *cache)', '\n}\n')
check('write_host barriers an earlier upload before importing/overwriting this image',
      write_host.index('nvmtl_vk_image_upload_barrier(img);') < write_host.index('nvmtl_host_pages(cache, base, bytes, &tmp)'))
check('write_host defers only >=2 MiB imported-page uploads and only when NVMTL_WS_DEFER allows it',
      'if (bytes >= (2u << 20) && nvws_defer_on())' in write_host and
      'calloc(1, sizeof *au)' in write_host and
      'nvk_cmdbuf c, *cp = au ? &au->cb : &c;' in write_host and
      'if (r0) {' in write_host and 'nvmtl_host_pages_done(cache, hp);' in write_host and
      'nvmtl_asyncup_store(img, (uint64_t)(uintptr_t)au);' in write_host)
check('write_host keeps a shared host-page lease until the deferred upload finishes; cache/temp follow existing ownership',
      'const int hp_cache = (hp == cache);' in write_host and
      'const int hp_lease = (!hp_cache && t_hp_leased && t_hp_leased == hb.buf);' in write_host and
      'if (hp_lease) { t_hp_leased = NULL; au->lease = hb; au->has_lease = 1; }' in write_host and
      'else nvmtl_host_pages_done(cache, hp);' in write_host)
check('write_host uses the async submit begin (no fence wait) and returns 0 with the token stored',
      'nvmtl_vk_submit_begin_at(cp, &au->infl, "surface upload (imported pages, deferred)")' in write_host and
      'nvmtl_vk_submit_wait_at(cp, "surface upload (imported pages)")' in write_host and
      write_host.index('nvmtl_vk_submit_begin_at(cp, &au->infl') < write_host.index('nvmtl_vk_submit_wait_at(cp, "surface upload (imported pages)")'))
check('deferred upload ownership releases the lease on finish and frees the async token',
      'if (au->has_lease) nvws_release_lease(&au->lease);' in vk and
      'else nvmtl_vk_buffer_destroy(&au->stage);' in vk and
      'free(au);' in bounds(vk, 'static void nvmtl_asyncup_finish(uint64_t token)\n{', '\n}\n'))
check('both synchronous image overwrite paths wait for a pending/deferred upload first',
      'nvmtl_vk_image_upload_barrier(img);   // a deferred or async upload to this image lands before the overwrite' in
      bounds(vk, 'int nvmtl_vk_image_write(nvk_queue *q, nvk_image *img, const void *src, size_t row_bytes)', '\n}\n') and
      'nvmtl_vk_image_upload_barrier(img);' in
      bounds(vk, 'int nvmtl_vk_image_write_region_level_layer(nvk_queue *q, nvk_image *img, const void *src, size_t row_bytes', '\n}\n'))
check('the async upload handle struct is defined once with the deferred lease fields',
      len(re.findall(r'\} nvmtl_asyncup;', vk)) == 1 and 'nvk_buffer lease;' in vk and 'int has_lease;' in vk and
      'typedef struct { nvmtl_inflight infl; nvk_buffer stage; nvk_cmdbuf cb; } nvmtl_asyncup;' not in vk)

# --- #796 private-image path + bounded keep cache -----------------------------------------------------
priv_mode = bounds(dev, 'static int nvmtl_ws_private_mode(void)', '\n}\n')
check('NVMTL_WS_PRIVATE_NEW is default off; read/1 applies to WindowServer only; all enables the test mode everywhere',
      'if (!e || !*e || !strcmp(e, "0")) mode = 0;' in priv_mode and
      'else if (!strcmp(e, "all")) mode = 2;' in priv_mode and
      'else if (!strcmp(e, "read") || !strcmp(e, "1") || !strcmp(e, "windowserver") || !strcmp(e, "ws")) mode = ws ? 1 : 0;' in priv_mode and
      'else mode = 0;' in priv_mode)
check('negative control: absent env does not enable the WindowServer default-on form',
      'dispatch_once' not in priv_mode and '? 1 : 0;' in priv_mode and
      'else { const char *m = getprogname(); mode = (m && !strcmp(m, "WindowServer")) ? 1 : 0; }' not in priv_mode)

new_texture = bounds(dev, '- (id<MTLTexture>)nvmtlNewSurfaceTexture:(MTLTextureDescriptor *)d surface:(IOSurfaceRef)surf plane:(NSUInteger)plane cache:(NSMapTable *)cache', '\n    return t; }')
check('private-new eligibility is ShaderRead only and excludes RenderTarget / ShaderWrite wrappers',
      'const int ws_ro = (d.usage & MTLTextureUsageShaderRead) && !(d.usage & (MTLTextureUsageRenderTarget | MTLTextureUsageShaderWrite));' in new_texture and
      'const int priv_ok = wsm == 2 || (wsm == 1 && ws_ro);' in new_texture)
check('the keep cache is consulted only for eligible private wrappers and falls back to the weak surface cache',
      'nvmtl_wsk_get(surf, plane, w, h, d.pixelFormat, t->_ropt, t->_fbo)' in new_texture and
      'if (!backing) backing = key ? [cache objectForKey:key] : nil;' in new_texture)
image_create = bounds(dev, 'static int nvmtl_surface_image_create(NVMTLTexture *t, IOSurfaceRef surf, NSUInteger plane, uint32_t w, uint32_t h,', '\n}\n')
check('untagged single-plane read-only surfaces can use the private image path only with share on and a current tag absent',
      'const int ws_mode = nvmtl_ws_private_mode();' in image_create and
      'IOSurfaceGetPlaneCount(surf) <= 1 && nvmtl_vk_surface_share_on()' in image_create and
      '!nvmtl_vram_tag_current(surf, 0, IOSurfaceGetSeed(surf)) && priv_ok' in image_create and
      'if (!ws_priv_new && surf && plane == 0' in image_create)
check('new private wrappers are strongly kept only when eligible (key, !vramOn, surf, priv_ok)',
      'if (key && !t->_vramOn) {' in new_texture and
      'nvmtl_wsk_put(t, surf, plane, w, h, d.pixelFormat, t->_ropt, t->_fbo, (uint64_t)w * (uint64_t)h * (uint64_t)(bpp ? bpp : 4));' in new_texture)
check('the keep cache is bounded (16 slots, MB cap, idle purge) and keys on cookie + surface identity',
      '#define NVMTL_WSK_SLOTS 16' in dev and
      'NVMTL_WS_PRIVATE_KEEP_MB' in dev and 'NVMTL_WS_PRIVATE_KEEP_MS' in dev and
      'e->cookie == cookie' in dev and 'e->backing && e->backing->_surf == surf' in dev and
      'g_wsk_bytes + bytes <= maxb' in dev and 'o->lastNs + idle <= now' in dev and
      'nvmtl_wsk_schedule_purge();' in dev)
check('evictions release strong entries outside the lock and never while holding the unfair lock',
      bounds(dev, 'static void nvmtl_wsk_purge(uint64_t now)', '\n}\n').index('os_unfair_lock_unlock(&g_wsk_lock);') <
      bounds(dev, 'static void nvmtl_wsk_purge(uint64_t now)', '\n}\n').rindex('gone = nil;') and
      bounds(dev, 'static NVMTLTexture *nvmtl_wsk_get(', '\n}\n').index('os_unfair_lock_unlock(&g_wsk_lock);') <
      bounds(dev, 'static NVMTLTexture *nvmtl_wsk_get(', '\n}\n').rindex('gone = nil;') and
      bounds(dev, 'static void nvmtl_wsk_put(', '\n}\n').index('os_unfair_lock_unlock(&g_wsk_lock);') <
      bounds(dev, 'static void nvmtl_wsk_put(', '\n}\n').rindex('gone = nil;'))

if fails:
    print(f'FAILED: {fails} checks')
    sys.exit(1)
print('PASS: #795/#796 WindowServer plugin performance port contracts and default-off gates')
