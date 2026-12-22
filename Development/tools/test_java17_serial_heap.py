#!/usr/bin/env python3
"""Exercise the Java 17 direct Serial and Parallel heap ownership code with mock kernel calls."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / '.tools/java17/openjdk/src/hotspot/os/bsd/os_bsd.cpp').read_text()
start = src.index('#ifdef __PROSPERO__\n// A single Serial or Parallel GC heap')
end = src.index('size_t os::large_page_size()', start)
fixture = r'''
#include <cassert>
#include <cstdint>
#include <cstring>
#include <sys/mman.h>
#define __PROSPERO__ 1
#define fatal(x) abort()
#include <cstdlib>
struct os { static bool pd_release_memory_special(char*, size_t); };
void ps5_lts_trace(const char*) {}
void ps5_lts_trace_number(const char*, uint64_t) {}
alignas(16384) static unsigned char backing[65536];
unsigned long long sceKernelGetDirectMemorySize() {return sizeof(backing);}
''' + src[start:end] + r'''
static int fail, maps, releases, unmaps;
extern "C" int sceKernelAllocateDirectMemory(int64_t, int64_t, size_t, size_t, int kind, int64_t* out){
 assert(kind==12); *out=65536; return fail==1;
}
extern "C" int sceKernelMapDirectMemory(void** ptr,size_t n,int prot,int flags,int64_t p,size_t align){
 assert(n==65536 && p==65536 && prot==(PROT_READ|PROT_WRITE) && flags==0 && align==16384);
 maps++; *ptr=backing+(fail==3); return fail==2;
}
extern "C" int sceKernelMunmap(void*,size_t n){assert(n==65536);unmaps++;return fail==4;}
extern "C" int sceKernelReleaseDirectMemory(int64_t p,size_t n){
 assert(p==65536 && n==65536); releases++;return fail==5;
}
int main(){
 assert(!ps5_reserve_direct_heap(65535,65536));
 assert(!ps5_reserve_direct_heap(131072,65536));
 fail=1; assert(!ps5_reserve_direct_heap(65536,16384) && !maps && !releases);
 fail=2; assert(!ps5_reserve_direct_heap(65536,16384) && releases==1 && !unmaps);
 fail=3; assert(!ps5_reserve_direct_heap(65536,16384) && releases==2 && unmaps==1);
 fail=0; memset(backing,0xff,sizeof(backing));
 char* ptr=ps5_reserve_direct_heap(65536,16384);
 assert(ptr && !ps5_reserve_direct_heap(65536,16384));
 for(auto b:backing)assert(!b);
 assert(!os::pd_release_memory_special(ptr+1,65536));
 assert(!os::pd_release_memory_special(ptr,16384));
 fail=4;assert(!os::pd_release_memory_special(ptr,65536) && releases==2);
 fail=0;assert(os::pd_release_memory_special(ptr,65536) && releases==3);
 assert(!os::pd_release_memory_special(ptr,65536));
 ptr=ps5_reserve_direct_heap(65536,16384);
 fail=5;assert(!os::pd_release_memory_special(ptr,65536) && releases==4);
 assert(!ps5_reserve_direct_heap(65536,16384));
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'serial-heap'
    subprocess.run(['clang++', '-std=c++17', '-fsanitize=address,undefined', '-x', 'c++',
                    '-', '-o', exe], input=fixture, text=True, check=True)
    subprocess.run([exe], check=True)
print('PASS Java 17 shared heap mock mapping, zeroing, rollback, exact release and refusal')
