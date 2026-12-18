#!/usr/bin/env python3
"""Compile the SDK TLS adapter against both target LTS trees without touching the SDK."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from java_compiler_tls import stage_compiler_tls
from java_lts import ROOT, sha, tool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llvm-home', required=True, type=Path)
    llvm = parser.parse_args().llvm_home.resolve()
    sdk = ROOT / '.tools/native-sdk/ps5-payload-sdk'
    archive = sdk / 'target/lib/libc.a'
    original = sha(archive)
    for major in (17, 21):
        share = ROOT / f'.tools/java{major}/openjdk/src/hotspot/share'
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            private = work / 'libc.a'
            shutil.copyfile(archive, private)
            backend = stage_compiler_tls(ROOT, work, llvm / 'bin', sdk, private, share, java17=True)
            data = subprocess.check_output([tool(llvm, 'llvm-nm'), '--defined-only', backend], text=True)
            definitions = {line.split()[-1] for line in data.splitlines() if line.strip()}
            expected = {'ps5_emutls_' + name for name in
                        ('malloc', 'realloc', 'free', 'setspecific', 'getspecific', 'key_create')}
            expected.update(('__wrap_pthread_create', '__wrap_pthread_join'))
            if expected - definitions or sha(archive) != original or sha(private) == original:
                raise RuntimeError(f'Java {major} compiler TLS adapter verification failed')
            print(f'PASS Java {major} scoped target TLS adapter and preserved SDK archive')


if __name__ == '__main__':
    main()
