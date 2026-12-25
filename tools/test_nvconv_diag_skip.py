#!/usr/bin/env python3
"""P3 rejected-convolution diagnostic skip (upstream fork d78d09d), default-off NVMTL_NVCONV_DIAG_SKIP=1.

A rejected ndArrayConvolution2D layer still runs MPS on every dispatch. By default the old diagnostic path stays
(format reason, allocate an NSString key and lock the seen set). Setting NVMTL_NVCONV_DIAG_SKIP=1 in the plugin
environment skips that formatting/locking in the three inline rejection paths and in NVC_SKIP, while returning 0
from nvmtl_nvconv_try exactly as before so MPS still runs. Checks the source gate and compiles the production
diagnostics helper against environment values.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
src = (root / 'plugin/NVMTLObjects.m').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


check('diagnostic skip is explicit opt-in and default on',
      'const char *e = getenv("NVMTL_NVCONV_DIAG_SKIP"); on = !(e && e[0] == \'1\');' in src and
      'on = !(e && e[0] == \'1\')' in src)
check('NVC_SKIP gates the logging/formatting helper',
      '#define NVC_SKIP(why) do { if (nvmtl_nvc_diagnostics_on()) nvmtl_nvc_skip_log(why, grid); return 0; } while (0)' in src)
check('all three inline rejection paths format only when diagnostics are on and still return 0',
      src.count('if (nvmtl_nvc_diagnostics_on()) {') >= 3 and
      'parameter blocks %u / %u bytes (first array sizes' in src and
      'output sizes %u,%u,%u,%u vs cout' in src and
      'output strides %u,%u,%u,%u for cout' in src and
      src.count('nvmtl_nvc_skip_log(why, grid);\n        }\n        return 0;') >= 2 and
      'nvmtl_nvc_skip_log(why, grid);\n        }\n        return 0; }' in src)

helper = re.search(r'^static inline BOOL nvmtl_nvc_diagnostics_on\(void\) \{.*?\n\}', src, re.M | re.S).group(0)
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
typedef int BOOL;
#define YES 1
#define NO 0
''' + helper + r'''
int main(void) { printf("%d\n", nvmtl_nvc_diagnostics_on() ? 1 : 0); return 0; }
'''
with tempfile.TemporaryDirectory() as d:
    c, exe = pathlib.Path(d) / 'diag.c', pathlib.Path(d) / 'diag'
    c.write_text(HARNESS)
    subprocess.run(['cc', '-O0', str(c), '-o', str(exe)], check=True)
    for label, val, want in [('unset', None, '1'), ('0', '0', '1'), ('1', '1', '0'), ('other', 'yes', '1')]:
        env = dict(os.environ); env.pop('NVMTL_NVCONV_DIAG_SKIP', None)
        if val is not None: env['NVMTL_NVCONV_DIAG_SKIP'] = val
        got = subprocess.check_output([str(exe)], env=env, text=True).strip()
        check(f'model: NVMTL_NVCONV_DIAG_SKIP {label} -> diagnostics_on={want}', got == want, got)

if fails:
    print(f'FAILED: {fails} checks'); sys.exit(1)
print('PASS: convolution diagnostic skip helper, guarded inline returns and default-off gate')
