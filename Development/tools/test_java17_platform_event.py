#!/usr/bin/env python3
"""Exercise the actual Java 17 PlatformEvent methods with host pthreads."""
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
src = root / '.tools/java17/openjdk/src/hotspot'
work = root / 'build/java-lts/event17-test'
work.mkdir(parents=True, exist_ok=True)
header = (src / 'os/posix/os_posix.hpp').read_text()
body = (src / 'os/posix/os_posix.cpp').read_text()
declaration = header[header.index('class PlatformEvent :'):header.index('// JSR166 support', header.index('class PlatformEvent :'))]
methods = body[body.index('os::PlatformEvent::PlatformEvent()'):body.index('// JSR166 support', body.index('os::PlatformEvent::PlatformEvent()'))]
test = work / 'events.cpp'
test.write_text(r'''
#include <pthread.h>
#include <thread>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <unistd.h>
static int refused;
static int mutex_init(pthread_mutex_t *p,const pthread_mutexattr_t *a){
 return refused&1 ? ENOMEM : pthread_mutex_init(p,a);
}
static int cond_init(pthread_cond_t *p,const pthread_condattr_t *a){
 return refused&2 ? ENOMEM : pthread_cond_init(p,a);
}
#define pthread_mutex_init mutex_init
#define pthread_cond_init cond_init
#include "runtime/ps5Synchronization.hpp"
#undef pthread_cond_init
#undef pthread_mutex_init
#undef assert
#define assert(x,...) do{if(!(x)) abort();}while(0)
#define guarantee assert
#define assert_status assert
#define MACOS_ONLY(x) x
using jlong=long long;
constexpr int OS_OK=0, OS_TIMEOUT=1, mtSynchronizer=0;
constexpr bool FilterSpuriousWakeups=true;
template<int> class CHeapObj{};
namespace Atomic {
 int cmpxchg(volatile int* p,int a,int b){return __sync_val_compare_and_swap(p,a,b);}
 int xchg(volatile int* p,int value){return __atomic_exchange_n(p,value,__ATOMIC_SEQ_CST);}
}
namespace OrderAccess { void fence(){__sync_synchronize();} }
static jlong millis_to_nanos_bounded(jlong n){return n*1000000;}
static void to_abstime(timespec* t,jlong ns,bool,bool){
 clock_gettime(CLOCK_REALTIME,t);
 ns+=t->tv_nsec;t->tv_sec+=ns/1000000000;t->tv_nsec=ns%1000000000;
}
static pthread_mutexattr_t ma, *_mutexAttr=&ma;
static pthread_condattr_t ca, *_condAttr=&ca;
static const char* trace;
static void ps5_lts_trace_number(const char* label,int rc){assert(rc==ENOMEM);trace=label;}
[[noreturn]] static void fatal(const char*,int rc){
 assert(rc==ENOMEM && trace && strstr(trace,refused==1?"mutex init":"condition init"));
 _exit(42);
}
namespace os {
''' + declaration + '}\n' + methods + r'''
int main(int argc,char** argv){
 alarm(15);
 assert(!pthread_mutexattr_init(&ma) && !pthread_condattr_init(&ca));
 if(argc>1){
   refused=atoi(argv[1]);
   new os::PlatformEvent;
   return 1;
 }
 auto pool=ps5_sync::prime(&ma,&ca);
 assert(pool.mutexes && pool.relative);
 refused=3;
 auto *a=new os::PlatformEvent, *b=new os::PlatformEvent;
 assert(a->park(1)==OS_TIMEOUT);
 a->unpark();assert(a->park(1)==OS_OK);
 std::thread worker([&]{
   for(int i=0;i<2000;i++){a->park();b->unpark();}
 });
 for(int i=0;i<2000;i++){a->unpark();assert(b->park(2000)==OS_OK);}
 worker.join();
}
''')
exe = work / 'events'
subprocess.run(['clang++','-std=c++17','-D__PROSPERO__','-fsanitize=address,undefined',
                '-I',src/'share',test,'-o',exe],check=True)
subprocess.run([exe],check=True)
for mode in ('1','2'):
    assert subprocess.run([exe,mode]).returncode == 42
print('PASS Java 17 PlatformEvent timeout, saved permit, 2000 handoffs and checked initialization failures')
