#!/usr/bin/env python3
"""Exercise the Java 17 compressor allocation paths with real zlib and injected failures."""
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
src = (root / '.tools/java17/openjdk/src/java.base/share/native/libzip/Deflater.c').read_text()
init = src[src.index('#ifdef __PROSPERO__\nextern void *JVM_PS5AllocateNativeScratch'):src.index('static void throwInternalErrorHelper')]
end = src[src.index('JNIEXPORT void JNICALL\nJava_java_util_zip_Deflater_end'):]
work = root / 'build/java-lts/deflater17-test'
work.mkdir(parents=True, exist_ok=True)
test = work / 'deflater.c'
test.write_text(r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <zlib.h>
#define __PROSPERO__ 1
#define JNIEXPORT
#define JNICALL
typedef void JNIEnv;
typedef void *jclass;
typedef intptr_t jlong;
typedef int jint, jboolean;
#define ptr_to_jlong(p) ((jlong)(p))
#define jlong_to_ptr(a) ((void*)(a))
#define jlong_zero 0
static int error, live, budget;
#define JNU_ThrowOutOfMemoryError(e,m) (error=1)
#define JNU_ThrowIllegalArgumentException(e,m) (error=2)
#define JNU_ThrowInternalError(e,m) (error=3)
void *JVM_PS5AllocateNativeScratch(size_t size) {
    if (!budget) return NULL;
    budget--;
    void *p = malloc(size);
    assert(p);
    live++;
    return memset(p, 0xab, size);
}
void JVM_PS5ReleaseNativeScratch(void *p) {
    if (p) { assert(live > 0); live--; free(p); }
}
''' + init + end + r'''
int main(void) {
    unsigned char input[8192], compressed[16384], output[8192];
    for (int i=0; i<sizeof(input); i++) input[i]=(i*31) & 255;
    for (int raw=0; raw<=1; raw++) {
        int ok=0;
        for (int n=0; n<=16; n++) {
            budget=n;
            error=0;
            jlong addr=Java_java_util_zip_Deflater_init(NULL,NULL,-1,0,raw);
            if (!addr) { assert(!live && error==1); continue; }
            assert(!error && live>1);
            z_stream *s=(z_stream*)addr;
            s->next_in=input; s->avail_in=sizeof(input);
            s->next_out=compressed; s->avail_out=sizeof(compressed);
            assert(deflate(s,Z_FINISH)==Z_STREAM_END);
            z_stream d={0};
            assert(inflateInit2(&d,raw?-MAX_WBITS:MAX_WBITS)==Z_OK);
            d.next_in=compressed; d.avail_in=s->total_out;
            d.next_out=output; d.avail_out=sizeof(output);
            assert(inflate(&d,Z_FINISH)==Z_STREAM_END);
            assert(d.total_out==sizeof(input) && !memcmp(input,output,sizeof(input)));
            assert(inflateEnd(&d)==Z_OK);
            Java_java_util_zip_Deflater_end(NULL,NULL,addr);
            assert(!live && !error);
            ok++;
        }
        assert(ok);
    }
    budget=16;
    assert(!Java_java_util_zip_Deflater_init(NULL,NULL,99,0,1));
    assert(!live && error==2);
}
''')
subprocess.run(['clang','-fsanitize=address,undefined',str(test),'-lz','-o',str(work/'test')],check=True)
subprocess.run([work/'test'],check=True)
print('PASS Java 17 Deflater JNI init/end, raw and wrapped round trips, allocation failures and cleanup')
