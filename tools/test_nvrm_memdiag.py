#!/usr/bin/env python3
"""Default-off NVRM 512 B allocation UAF diagnostic (debug.nvrm_memdiag).

The kalloc.type.var7.512 panic in DEV-0073 reports a block modified after free at the next allocation; the
diagnostic keeps a size map for 392..512 B (MEMORY_DESCRIPTOR) allocations, and while debug.nvrm_memdiag=1 quarantines freed blocks
(instead of returning them to kalloc), zeroes and scans them, logging the free/alloc frame addresses on a
write-after-free or double free. Checks the switch is root-only, default 0, allowlisted and registered, and
that the quarantine only runs while the switch is on (default 0 leaves kern_os_free behaviour intact)."""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
osx = (root / 'kexts/NVRM/os-xnu.cpp').read_text()
nvrm = (root / 'kexts/NVRM/NVRM.cpp').read_text()
allow = (root / 'tools/test_sysctl_allowlist.py').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


check('diagnostic switch is default 0 and exported to the kext',
      re.search(r'^int nv_xnu_memdiag = 0;$', osx, re.M) is not None and
      'extern "C" int nv_xnu_memdiag;' in nvrm)
check('NVRM declares debug.nvrm_memdiag as root-only RW (no ANYBODY), registered and allowlisted',
      re.search(r'SYSCTL_INT\(_debug, OID_AUTO, nvrm_memdiag, CTLFLAG_RW \| CTLFLAG_LOCKED, &nv_xnu_memdiag, 0,', nvrm) is not None and
      'CTLFLAG_ANYBODY' not in (re.search(r'SYSCTL_INT\(_debug, OID_AUTO, nvrm_memdiag,[^;]+;', nvrm, re.S).group(0)) and
      'sysctl_register_oid(&sysctl__debug_nvrm_memdiag);' in nvrm and '"nvrm_memdiag"' in allow)
init = osx[osx.index('void nv_xnu_log_init(void)'):osx.index('\n}\n', osx.index('void nv_xnu_log_init(void)'))]
check('the diagnostic spinlock is initialized with the NVRM xnu log setup (before RM allocations)',
      'nv_xnu_memdiag_init()' in init and 'IOSimpleLockAlloc()' in osx)
check('the size map covers MEMORY_DESCRIPTOR sizes in the kalloc 512 bucket (392..512 B, 8-byte steps)',
      '#define NV_UAF_BUCKET_LO    392u' in osx and '#define NV_UAF_BUCKET_HI    512u' in osx and
      'os_free_mem' in osx and 'if (do_free) kern_os_free(address);' in osx)
free_fn = osx[osx.index('void  NV_API_CALL os_free_mem('):osx.index('\n}\n', osx.index('void  NV_API_CALL os_free_mem('))]
alloc_fn = osx[osx.index('NV_STATUS NV_API_CALL os_alloc_mem('):osx.index('\n}\n', osx.index('NV_STATUS NV_API_CALL os_alloc_mem('))]
check('quarantine only happens while debug.nvrm_memdiag is on; default 0 still calls kern_os_free without the scan',
      'const int diag = __atomic_load_n(&nv_xnu_memdiag, __ATOMIC_RELAXED) != 0;' in free_fn and
      'if (!diag) { kern_os_free(address); return; }' in free_fn and 'do_free = 0;' in free_fn and
      'if (release) kern_os_free(release);' in free_fn and
      '__atomic_load_n(&nv_xnu_memdiag, __ATOMIC_RELAXED)' in alloc_fn and
      'if (!diag) { kern_os_free(address); return; }' in free_fn and
      'pPmaAllocInfo' in osx and 'memdesc_like' in free_fn)
check('quarantined blocks are zeroed, scanned, and reported with free stacks and double-free detection',
      'for (uint32_t i = 0; i < size; i++) p[i] = 0;' in free_fn and
      'nv_uaf_scan_locked(' in free_fn and
      'UAF-DIAG write-after-free:' in osx and 'UAF-DIAG double-free:' in osx and
      'nv_uaf_capture(' in free_fn and 'nv_uaf_q_report_locked' in osx and
      'nv_uaf_live_take(' in free_fn and 'nv_uaf_live_put(' in alloc_fn)
check('default 0 keeps the live size map lock-free (4-way atomic keys) and scans only under the diag switch',
      'nv_uaf_live_tbl' in osx and 'NV_UAF_LIVE_WAYS' in osx and '__atomic_load_n(&nv_uaf_live_tbl' in osx and
      'NV_UAF_QMAX         131072u' in osx)
check('the address logging survives unified-log redaction by printing two 32-bit halves',
      'ptr=0x%08x%08x size=%u off=%u val=0x%08x%08x' in osx and 'alloc:' not in osx[osx.index('static void nv_uaf_log_event'):osx.index('static void nv_uaf_q_report_locked')])


def looks_enabled(src):
    return ('nv_xnu_memdiag = 0' in src and 'const int diag = __atomic_load_n(&nv_xnu_memdiag' in src and
            'UAF-DIAG write-after-free:' in src and 'if (do_free) kern_os_free(address);' in src)


check('diagnostic contract passes on the current tree', looks_enabled(osx))
for label, src in [
    ('without default 0', osx.replace('int nv_xnu_memdiag = 0;', 'int nv_xnu_memdiag = 1;')),
    ('without the switch gate', osx.replace('const int diag = __atomic_load_n(&nv_xnu_memdiag, __ATOMIC_RELAXED) != 0;', 'const int diag = 1;')),
    ('without a write-after-free log', osx.replace('UAF-DIAG write-after-free:', 'UAF-DIAG write:')),
    ('without the normal free path', osx.replace('if (do_free) kern_os_free(address);', '')),
]:
    check(f'control: {label} is rejected', not looks_enabled(src))

print('PASS' if not fails else 'FAILED')
sys.exit(1 if fails else 0)
