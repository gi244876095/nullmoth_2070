#!/usr/bin/env python3
"""The NVK build drops weak flat-namespace imports of optional Vulkan entrypoints before signing (#682).

The helper's own parser/encoder selftest must pass, a copy with target removal disabled must fail that selftest as a
negative control, and build_nvk.sh must run the helper and its --check on the linked dylib before the build finishes.
"""
import pathlib
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
helper = root / 'build/nvk_drop_weak_imports.py'
build = root / 'build/build_nvk.sh'
fails = 0


def check(name, ok):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name)
    fails += 0 if ok else 1


check('build_nvk.sh invokes the weak-bind helper', 'nvk_drop_weak_imports.py' in build.read_text())
check('build_nvk.sh checks that no weak flat bind remains', 'nvk_drop_weak_imports.py" --check' in build.read_text())
r = subprocess.run([sys.executable, str(helper), '--selftest'], capture_output=True, text=True, timeout=30)
check('the weak-bind helper selftest passes', r.returncode == 0 and 'PASS' in r.stdout)
with tempfile.TemporaryDirectory() as d:
    broken = pathlib.Path(d) / 'helper.py'
    text = helper.read_text()
    old = '    return ordinal == -2 and (flags & BIND_SYMBOL_FLAGS_WEAK_IMPORT) != 0'
    assert old in text
    broken.write_text(text.replace(old, '    return False'))
    r = subprocess.run([sys.executable, str(broken), '--selftest'], capture_output=True, text=True, timeout=30)
    check('NEG: a helper that removes nothing fails its selftest', r.returncode != 0)
sys.exit(1 if fails else 0)
