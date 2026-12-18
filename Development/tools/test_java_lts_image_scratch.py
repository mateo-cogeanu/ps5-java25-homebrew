#!/usr/bin/env python3
"""Exercise the actual Java 17/21 PS5 class-image arrays and zlib callbacks on the host."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from java_lts import ROOT, tool

HARNESS = r'''
#include <cassert>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <sys/mman.h>
#include <unistd.h>
#include <zlib.h>
#include <thread>
#include <atomic>
#include <vector>
#include <cerrno>

static bool fail_heap, fail_map;
static std::atomic<int> maps{0};
static void* try_malloc(size_t n) { return fail_heap ? nullptr : malloc(n); }
static void* try_map(void* p,size_t n,int prot,int flags,int fd,off_t off) {
    if(fail_map){errno=ENOMEM;return MAP_FAILED;}
    void* memory=mmap(p,n,prot,flags,fd,off);
    if(memory!=MAP_FAILED) ++maps;
    return memory;
}
static int drop_map(void* p,size_t n) {
    int result=munmap(p,n);
    if(!result)--maps;
    return result;
}
#define __PROSPERO__ 1
#define SHARE_RUNTIME_PS5LTSBOOTSTRAP_HPP
static void ps5_lts_trace_number(const char*,uint64_t){}
#define malloc try_malloc
#define mmap try_map
#define munmap drop_map
#include "runtime/ps5NativeHeap.hpp"
#undef malloc
#undef mmap
#undef munmap
#include "ps5ImageArray.hpp"
extern "C" void* JVM_PS5AllocateNativeScratch(size_t n){return ps5_native_heap::allocate(n);}
extern "C" void JVM_PS5ReleaseNativeScratch(void* p){ps5_native_heap::release(p);}
@CALLBACKS@
static void arrays() {
    for(size_t n: {1u,32u,33u,256u,4096u,4097u,32768u}) {
        auto p=JIMAGE_NEW_ARRAY(unsigned char,n);
        assert(reinterpret_cast<uintptr_t>(p)%alignof(max_align_t)==0);
        memset(p,42,n);
        assert(p[n-1]==42);
        JIMAGE_DELETE_ARRAY(p);
    }
}
int main() {
    unsigned char content[65536], encoded[70000], decoded[65536];
    memset(content,73,sizeof content);
    uLongf length=sizeof encoded;
    assert(compress(encoded,&length,content,sizeof content)==Z_OK);
    for(bool fallback:{false,true}) {
        fail_heap=fallback;
        std::vector<std::thread> pool;
        for(int i=0;i<8;i++)pool.emplace_back(arrays);
        for(auto& thread:pool)thread.join();
        assert(maps==0);
        z_stream z{};
        z.zalloc=ps5_jimage_zalloc;z.zfree=ps5_jimage_zfree;
        assert(inflateInit(&z)==Z_OK);
        if(fallback)assert(maps>0);
        z.next_in=encoded;z.avail_in=length;z.next_out=decoded;z.avail_out=sizeof decoded;
        assert(inflate(&z,Z_FINISH)==Z_STREAM_END);
        assert(z.total_out==sizeof content&&!memcmp(content,decoded,sizeof content));
        assert(inflateEnd(&z)==Z_OK&&maps==0);
    }
    fail_map=true;
    assert(!ps5_jimage_zalloc(nullptr,1,16));
    assert(!ps5_jimage_zalloc(nullptr,1,8192));
    assert(!ps5_native_heap::allocate(SIZE_MAX));
    z_stream z{};
    z.zalloc=ps5_jimage_zalloc;z.zfree=ps5_jimage_zfree;
    assert(inflateInit(&z)==Z_MEM_ERROR&&maps==0);
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llvm-home', required=True, type=Path)
    args = parser.parse_args()
    for major in (17, 21):
        source = ROOT / f'.tools/java{major}/openjdk/src'
        native = source / 'java.base/share/native'
        zip_source = (native / 'libzip/zip_util.c').read_text()
        start = zip_source.index('static voidpf ps5_jimage_zalloc')
        end = zip_source.index('#endif', start)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'image.cpp'
            path.write_text(HARNESS.replace('@CALLBACKS@', zip_source[start:end]))
            exe = path.with_suffix('')
            subprocess.run([tool(args.llvm_home, 'clang++'), '-std=c++17', '-O1', '-g',
                            '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                            '-pthread', '-I', source / 'hotspot/share', '-I', native / 'libjimage',
                            path, '-lz', '-o', exe], check=True)
            subprocess.run([exe], check=True, timeout=30)
        print(f'PASS Java {major} class-image scratch allocations, fallback, zlib round trip and exhaustion')


if __name__ == '__main__':
    main()
