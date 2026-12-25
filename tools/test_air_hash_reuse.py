#!/usr/bin/env python3
"""P3 AIR hash reuse (upstream fork 560a483, default-off NVMTL_AIR_HASH_REUSE=1).

Linker/lowerer output was allocated as a fresh NSString without the immutable-AIR marker, so repeated dispatches
rehashed the whole linked module (and could not reuse retained AIR flags/digests/analyses). The helper copies the
output and marks it through nvmtl_air_text_made only when NVMTL_AIR_HASH_REUSE=1; default off keeps the old object
and behaviour. Compiles the production helper block against Foundation and checks both modes plus negative controls.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
src = (root / 'plugin/NVMTLLibraryLoad.m').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


start = src.index('static const void *NVMTL_AIRTEXT_KEY')
end = src.index('// newFunctionWithName scanned', start)
helpers = src[start:end]
check('NVMTL_AIR_HASH_REUSE is explicit opt-in and default off',
      'const char *e = getenv("NVMTL_AIR_HASH_REUSE");' in helpers and
      'on = e && e[0] == \'1\';' in helpers and 'on = 1;' not in helpers)
check('the four linked/tile/mesh text allocation sites use the marked helper',
      src.count('nvmtl_air_text_from_bytes(') == 5 and
      'initWithBytes:out length:len encoding:NSUTF8StringEncoding' not in src and
      'initWithBytes:out length:(len && out[len-1] == 0)' not in src and
      'initWithBytes:p length:(n && p[n-1] == 0)' not in src)

HARNESS = r'''
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#define nvlog(...) ((void)0)
''' + helpers + r'''
int main(int argc, char **argv) {
    (void)argc; (void)argv;
    NSMutableData *d = [NSMutableData dataWithLength:5000];
    unsigned char *p = d.mutableBytes; for (NSUInteger i=0;i<d.length;i++) p[i] = 'a' + (i % 26);
    NSString *s = nvmtl_air_text_from_bytes(p, d.length);
    if (!s) return 2;
    const BOOL marked = objc_getAssociatedObject(s, NVMTL_AIRTEXT_KEY) != nil;
    NSString *want = [[NSString alloc] initWithBytes:p length:d.length encoding:NSUTF8StringEncoding];
    if (![s isEqualToString:want]) return 2;
    memset(p, 'Z', d.length);
    if (![s isEqualToString:want]) return 2;   /* owns a copy of the original bytes */
    NSString *shortS = nvmtl_air_text_from_bytes("abc", 3);
    const BOOL shortMarked = objc_getAssociatedObject(shortS, NVMTL_AIRTEXT_KEY) != nil;
    const unsigned char bad[] = {0xff};
    NSString *badS = nvmtl_air_text_from_bytes(bad, 1);
    NSString *nilS = nvmtl_air_text_from_bytes(NULL, 0);
    printf("marked=%d shortmarked=%d badnil=%d nilnil=%d\n", marked, shortMarked, badS == nil, nilS == nil);
    return (!shortMarked && badS == nil && nilS == nil) ? 0 : 3;
}
'''
with tempfile.TemporaryDirectory() as d:
    path = pathlib.Path(d) / 'test.m'
    exe = pathlib.Path(d) / 'test'
    path.write_text(HARNESS)
    r = subprocess.run(['xcrun', 'clang', '-fobjc-arc', '-O1', '-framework', 'Foundation', str(path), '-o', str(exe)],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:]); sys.exit('could not compile AIR reuse harness')
    for label, envval, expect in [('default off', None, 'marked=0 shortmarked=0 badnil=1 nilnil=1'),
                                  ('enabled', '1', 'marked=1 shortmarked=0 badnil=1 nilnil=1'),
                                  ('not enabled by 0', '0', 'marked=0 shortmarked=0 badnil=1 nilnil=1')]:
        env = dict(os.environ)
        if envval is None: env.pop('NVMTL_AIR_HASH_REUSE', None)
        else: env['NVMTL_AIR_HASH_REUSE'] = envval
        out = subprocess.check_output([str(exe)], text=True, env=env).strip()
        check(f'model: {label} -> {out}', out == expect, out)

if fails:
    print(f'FAILED: {fails} checks'); sys.exit(1)
print('PASS: AIR hash reuse helper, opt-in gate, copy ownership and negative controls')
