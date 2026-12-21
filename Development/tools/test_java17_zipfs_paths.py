#!/usr/bin/env python3
"""Exercise the Java 17 NIO adapter and ZipFS with native realpath denied."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--jar', type=Path, help='Optional local JAR with assets/.mcassetsroot')
args = parser.parse_args()
jdk = next((root / '.tools/java17/boot').glob('*/Contents/Home'))
source = root / '.tools/java17/openjdk/src/java.base/unix/native/libnio/fs/UnixNativeDispatcher.c'
dispatcher = source.read_text()
entry = dispatcher[dispatcher.index('JNIEXPORT jbyteArray JNICALL\nJava_sun_nio_fs_UnixNativeDispatcher_realpath0'):]
entry = entry[:entry.index('JNIEXPORT void JNICALL')]
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp).resolve()
    dirs = [work / 'cache', work / 'instances']
    for directory in dirs:
        directory.mkdir()
    if args.jar:
        shutil.copyfile(args.jar, dirs[0] / 'client.jar')
    (work / 'test.c').write_text(r'''
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <errno.h>
static int deny;
static char *native_path(const char *path, char *out) {
    if (!deny) return realpath(path, out);
    errno = EPERM;
    return NULL;
}
#define realpath native_path
#include "nio_realpath.c"
#undef realpath
#define realpath lts_nio_realpath
#define jlong_to_ptr(n) ((void*)(intptr_t)(n))
static void throwUnixException(JNIEnv *env,int code){
    jclass c=(*env)->FindClass(env,"sun/nio/fs/UnixException");
    jmethodID ctor=(*env)->GetMethodID(env,c,"<init>","(I)V");
    (*env)->Throw(env,(*env)->NewObject(env,c,ctor,code));
}
''' + entry + r'''
JNIEXPORT void JNICALL Java_Check_install(JNIEnv *env,jclass c,jboolean enabled){
    jclass type=(*env)->FindClass(env,"sun/nio/fs/UnixNativeDispatcher");
    JNINativeMethod hook={"realpath0","(J)[B",(void*)Java_sun_nio_fs_UnixNativeDispatcher_realpath0};
    if((*env)->RegisterNatives(env,type,&hook,1))abort();
    deny=enabled;
}
''')
    flags = ['-DLTS_MAJOR="17"', '-DLTS_NIO_ROOTS=' + ','.join(json.dumps(str(d) + '/') for d in dirs)]
    subprocess.run(['clang', '-std=c11', '-dynamiclib', '-I'+str(jdk/'include'),
                    '-I'+str(jdk/'include/darwin'), '-I'+str(root/'java25/lts'), *flags,
                    'test.c', '-o', 'libtest.dylib'], cwd=work, check=True)
    (work/'Check.java').write_text(r'''
import java.nio.file.*;
import java.util.*;
import java.net.URI;
public class Check {
 static native void install(boolean enabled);
 public static void main(String[] args)throws Exception {
  Path root=Path.of(args[0]), jar=root.resolve("cache/client.jar");
  System.load(root.resolve("libtest.dylib").toString());
  if(!Files.exists(jar))try(var fs=FileSystems.newFileSystem(jar,Map.of("create","true"))){
   Files.createDirectories(fs.getPath("/assets"));
   Files.writeString(fs.getPath("/assets/.mcassetsroot"),"fixture");
  }
  Path pack=Files.copy(jar,root.resolve("instances/Resource Pack.zip"));
  Files.createSymbolicLink(root.resolve("cache/link"),jar);
  Files.createFile(root.resolve("cache-other"));
  install(true);
  for(Path file:List.of(jar,pack,jar)){
   if(!file.toRealPath().equals(file))throw new AssertionError("path");
   URI uri=URI.create("jar:"+file.toUri());
   try(var fs=FileSystems.newFileSystem(uri,Map.of())){
    Path marker=Path.of(URI.create(uri+"!/assets/.mcassetsroot"));
    if(marker.getFileSystem()!=fs||!Files.isRegularFile(marker))throw new AssertionError("ZipFS identity");
   }
  }
  for(String bad:List.of("cache/link","cache/missing","cache/../cache-other","cache-other")){
   try{root.resolve(bad).toRealPath();throw new AssertionError(bad);}catch(java.io.IOException expected){}
  }
  install(false);
  if(!root.resolve("cache-other").toRealPath().equals(root.resolve("cache-other")))throw new AssertionError();
  System.out.println("PASS Java 17 ZipFS mount, URI lookup, close and reopen under denied realpath; rejected links, missing and out-of-scope paths");
 }
}
''')
    subprocess.run([jdk/'bin/javac','Check.java'],cwd=work,check=True)
    subprocess.run([jdk/'bin/java','-Xint','Check',work],cwd=work,check=True)
