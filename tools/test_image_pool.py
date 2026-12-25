#!/usr/bin/env python3
"""P3 WindowServer small-image pooling (upstream fork 87f5cd9), default-off in this fork.

Compiles the production pool_block_take/pool_take_vram functions with two encoding threads: the first thread's
simulated GPU clear is held while a second allocation runs; the second thread must not receive that uncleared
block. Checks failed-clear cleanup and memory-type refusal, the race fix (new block stays private until cleared,
then is re-checked/discarded if another thread supplied one), and the local opt-in image_pool_on policy
(default off; =1 all processes; =ws|windowserver NVIDIA WindowServer only).
"""
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
source = (root / 'plugin/nvmtl_vk.c').read_text()
objects = (root / 'plugin/NVMTLObjects.m').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


def function(src, name):
    match = re.search(r"^static [^\n]*\b" + name + r"\([^;]*?\)\n?\{", src, re.M)
    if not match:
        raise RuntimeError(f'cannot find production function {name}')
    start = match.start()
    end = src.index('{', start) + 1
    depth = 1
    while depth:
        depth += {'{': 1, '}': -1}.get(src[end], 0)
        end += 1
    return src[start:end]


check('image_pool_on is default-off and explicit opt-in',
      'if (e && (!strcmp(e, "1") || !strcmp(e, "all"))) on = 1;' in source and
      'else if (e && (!strcmp(e, "ws") || !strcmp(e, "windowserver")))' in source and
      'nvmtl_vk_vendor() == 0x10de && me && !strcmp(me, "WindowServer")' in source and
      'else on = 0;' in source)
check('pool_take_vram clears a fresh block before publishing it and re-checks the pool',
      'nvmtl_vk_heap_zero(&fresh->heap, what)' in source and
      'pthread_mutex_lock(&g_pool_lock);\n    for (blk = *pool_head(vram); blk; blk = blk->next)' in source and
      'if (fresh) { nvmtl_vk_heap_destroy(&fresh->heap); free(fresh->fr); free(fresh); }' in source)
check('P4 next-use re-import accepts a pooled private image (placed=1 inside a pool block)',
      'r->_i.img && (!r->_i.placed || r->_i.pool))' in objects)

HARNESS = r'''
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef struct { size_t off, len; } pool_range;
typedef struct { size_t size; uint32_t memtype; int ready; } nvk_heap;
typedef struct pool_block {
    struct pool_block *next; nvk_heap heap; size_t used; uint32_t nlive;
    int vram; pool_range *fr; uint32_t nfr, cfr;
} pool_block;
static pool_block *image_pool, *private_pool;
static pool_block **pool_head(int vram) { return vram == 3 ? &image_pool : &private_pool; }
static pthread_mutex_t g_pool_lock = PTHREAD_MUTEX_INITIALIZER;
static uint64_t g_pool_blocks, g_pool_live, g_pool_bytes;
static _Atomic int creates, destroys, zeroes, allocation_under_lock;
static int fail_zero, race;
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition = PTHREAD_COND_INITIALIZER;
static int first_zero, release_first, second_done;
#define NVMTL_POOL_BLOCK 64
#define NVMTL_POOL_MAX 16
#define nvlog(...) ((void)0)
static int nvmtl_vk_heap_create(size_t size, int host, nvk_heap *out) {
    (void)host;
    int locked = pthread_mutex_trylock(&g_pool_lock);
    if (!locked) pthread_mutex_unlock(&g_pool_lock);
    else atomic_fetch_add(&allocation_under_lock, 1);
    *out = (nvk_heap){.size = size, .memtype = 0};
    atomic_fetch_add(&creates, 1); return 0;
}
static void nvmtl_vk_heap_destroy(nvk_heap *heap) { (void)heap; atomic_fetch_add(&destroys, 1); }
static int nvmtl_vk_heap_zero(nvk_heap *heap, const char *what) {
    (void)what;
    int n = atomic_fetch_add(&zeroes, 1);
    if (race && n == 0) {
        pthread_mutex_lock(&gate); first_zero = 1; pthread_cond_broadcast(&condition);
        while (!release_first) pthread_cond_wait(&condition, &gate);
        pthread_mutex_unlock(&gate);
    }
    if (fail_zero) return -1;
    heap->ready = 1; return 0;
}
@@TAKE@@
@@POOL@@
typedef struct { pool_block *block; int ready; size_t offset; } result;
static void *worker(void *ptr) {
    result *r = ptr;
    r->block = pool_take_vram(3, 1, 8, &r->offset, "test image");
    r->ready = r->block && r->block->heap.ready;
    return NULL;
}
static void *second_worker(void *ptr) {
    worker(ptr);
    pthread_mutex_lock(&gate); second_done = 1; pthread_cond_broadcast(&condition); pthread_mutex_unlock(&gate);
    return NULL;
}
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "race")) {
        race = 1;
        pthread_t a, b; result ra = {0}, rb = {0};
        if (pthread_create(&a, NULL, worker, &ra)) return 2;
        pthread_mutex_lock(&gate);
        while (!first_zero) pthread_cond_wait(&condition, &gate);
        pthread_mutex_unlock(&gate);
        if (pthread_create(&b, NULL, second_worker, &rb)) return 2;
        pthread_mutex_lock(&gate);
        while (!second_done) pthread_cond_wait(&condition, &gate);
        release_first = 1; pthread_cond_broadcast(&condition); pthread_mutex_unlock(&gate);
        pthread_join(a, NULL); pthread_join(b, NULL);
        int ok = ra.ready && rb.ready && ra.block == rb.block && ra.offset != rb.offset
            && g_pool_blocks == 1 && g_pool_live == 2 && g_pool_bytes == 16
            && creates == 2 && destroys == 1 && allocation_under_lock == 0;
        printf("ready=%d,%d blocks=%llu allocations=%d freed=%d under-lock=%d outcomes_ok=%d\n", ra.ready, rb.ready,
            (unsigned long long)g_pool_blocks, creates, destroys, allocation_under_lock, ok);
        return ok ? 0 : 1;
    }
    if (!strcmp(argv[1], "failure")) {
        fail_zero = 1; size_t off = 0;
        pool_block *p = pool_take_vram(3, 1, 8, &off, "failed clear");
        int ok = p == NULL && image_pool == NULL && !g_pool_blocks && !g_pool_live
            && !g_pool_bytes && creates == 1 && destroys == 1;
        printf("failure_ok=%d\n", ok);
        return ok ? 0 : 1;
    }
    if (!strcmp(argv[1], "type")) {
        size_t off = 0;
        pool_block *p = pool_take_vram(3, 2, 8, &off, "wrong memory type");
        int ok = p == NULL && image_pool == NULL && !g_pool_blocks && creates == destroys && !zeroes;
        printf("type_ok=%d\n", ok);
        return ok ? 0 : 1;
    }
    return 2;
}
'''

POLICY = r'''
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
static const char *process, *override;
static uint16_t vendor;
static const char *test_getprogname(void) { return process; }
static const char *test_getenv(const char *key) { (void)key; return override; }
static uint16_t nvmtl_vk_vendor(void) { return vendor; }
#define getprogname test_getprogname
#define getenv test_getenv
#define NVMTL_POOL_MAX (4u << 20)
#define NVMTL_POOL_BLOCK (32u << 20)
#define nvlog(...) ((void)0)
@@POLICY@@
int main(int argc, char **argv) {
    if (argc != 5) return 2;
    process = strcmp(argv[1], "NULL") ? argv[1] : NULL;
    vendor = (uint16_t)strtoul(argv[2], NULL, 16);
    override = strcmp(argv[3], "NULL") ? argv[3] : NULL;
    return image_pool_on() == atoi(argv[4]) ? 0 : 1;
}
'''


def compile_program(directory, name, source):
    path = directory / (name + '.c')
    path.write_text(source)
    exe = directory / name
    subprocess.run(['xcrun', 'clang', '-std=c11', '-O2', '-Wall', '-Wextra', '-pthread', str(path), '-o', str(exe)], check=True)
    return exe


def run(exe, *args):
    return subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=10)


if fails:
    print(f'FAILED: {fails} checks'); sys.exit(1)
try:
    with tempfile.TemporaryDirectory() as temporary:
        directory = pathlib.Path(temporary)
        harness_src = HARNESS.replace('@@TAKE@@', function(source, 'pool_block_take')).replace('@@POOL@@', function(source, 'pool_take_vram'))
        exe = compile_program(directory, 'pool', harness_src)
        for case in ('race', 'failure', 'type'):
            result = run(exe, case)
            check(f'pool model: {case}', result.returncode == 0, (result.stdout + result.stderr).strip()[:200])
        exe = compile_program(directory, 'policy', POLICY.replace('@@POLICY@@', function(source, 'image_pool_on')))
        cases = [
            ('WindowServer', '10de', 'NULL', '0'), ('WindowServer', '10de', '0', '0'),
            ('WindowServer', '10de', '1', '1'), ('WindowServer', '10de', 'all', '1'),
            ('WindowServer', '10de', 'ws', '1'), ('WindowServer', '10de', 'windowserver', '1'),
            ('Safari', '10de', 'ws', '0'), ('WindowServer', '1002', 'ws', '0'),
            ('Safari', '10de', '1', '1'), ('NULL', '10de', 'ws', '0'),
            ('WindowServer', '10de', 'invalid', '0'),
        ]
        for case in cases:
            result = run(exe, *case)
            check(f'policy model: {case}', result.returncode == 0, result.stderr.strip()[:120])
except Exception as exc:  # missing helper on a pre-P3 tree must fail, not pass
    print(f'FAILED: {exc}'); sys.exit(1)
if fails:
    print(f'FAILED: {fails} checks'); sys.exit(1)
print('PASS: image pool race/failure/type models and default-off WindowServer scope policy')
