#!/usr/bin/env python3
"""Check real target compiler include order with a conflicting generated header."""
import argparse
import os
from pathlib import Path
import tempfile

import package_native
from java_lts import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llvm-home', required=True, type=Path)
    llvm = parser.parse_args().llvm_home.resolve() / 'bin'
    with tempfile.TemporaryDirectory() as work:
        previous = package_native.WORK
        try:
            package_native.WORK = folder = Path(work)
            for name in ('jni.h', 'jni_md.h'):
                (folder / name).write_text('#error stale JNI header in shared work directory\n')
            for major, slots in ((17,234), (21,235)):
                headers = ROOT / f'.tools/java{major}/openjdk/build/ps5-bootstrap/support/modules_include/java.base'
                probe = ROOT / ('java25/lts/probe' if major == 17 else 'java25/lts/probe21')
                source = folder / 'generation.cpp'
                source.write_text(f'''#include "jni_checks.hpp"
static_assert(sizeof(JNINativeInterface_) == {slots} * sizeof(void*));
''')
                package_native.compile_unit(llvm, source, folder / 'generation.o',
                                            [headers, headers / 'freebsd', probe], os.environ)
                print(f'PASS target Java {major} explicit JNI table ({slots} slots) with stale headers present')
        finally:
            package_native.WORK = previous


if __name__ == '__main__':
    main()
