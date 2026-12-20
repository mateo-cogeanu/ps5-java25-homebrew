#!/usr/bin/env python3
"""Exercise Java 17 File checks against injected PS5 pathname failures in a disposable JVM."""
from pathlib import Path
import argparse, subprocess, tempfile
parser = argparse.ArgumentParser()
parser.add_argument('--java-home', required=True, type=Path)
parser.add_argument('--commons-io', required=True, type=Path)
args = parser.parse_args()
jdk = args.java_home.resolve()
root = Path(__file__).resolve().parents[1]
src = root / '.tools/java17/openjdk/src/java.base/unix/native/libjava'
fs = (src/'UnixFileSystem_md.c').read_text()
a = fs.index('JNIEXPORT jboolean JNICALL\nJava_java_io_UnixFileSystem_checkAccess')
access = fs[a:fs.index('JNIEXPORT jboolean JNICALL',a+1)]
canon = (src/'canonicalize_md.c').read_text().split('#include "jdk_util.h"')[1]
with tempfile.TemporaryDirectory() as tmp:
    w = Path(tmp).resolve()
    # Map the save mount prefix to a disposable, real host directory.
    save = w/'download0'
    save.mkdir()
    canon = canon.replace('"/download0/", 11', '"'+str(save)+'/", '+str(len(str(save))+1))
    (w/'native.c').write_text(r'''
#include <jni.h>
#include <stdio.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <fcntl.h>
#include <assert.h>
#define __PROSPERO__ 1
#define stat64 stat
#define java_io_FileSystem_ACCESS_READ 4
#define java_io_FileSystem_ACCESS_WRITE 2
#define java_io_FileSystem_ACCESS_EXECUTE 1
#define RESTARTABLE(op,rc) do {rc=(op);}while(rc==-1 && errno==EINTR)
static jfieldID pathID;
#define WITH_FIELD_PLATFORM_STRING(e,f,k,p) jstring name=(*e)->GetObjectField(e,f,pathID); const char *p=(*e)->GetStringUTFChars(e,name,NULL);
#define END_PLATFORM_STRING(e,p) (*e)->ReleaseStringUTFChars(e,name,p)
static int refused(const char*p,int mode){
 if(!strstr(p,"/download0/"))return access(p,mode);
 errno=strstr(p,"denied")?EACCES:EPERM;
 return -1;
}
#define access refused
''' + access + r'''
#undef access
static char* refused_realpath(const char*path,char*out){
 if(strstr(path,"/download0/")){errno=EPERM;return NULL;}
 return realpath(path,out);
}
''' + canon.replace('= realpath(path, out);','= refused_realpath(path, out);',1) + r'''
static jstring canonical(JNIEnv*e,jobject self,jstring name){
 const char*path=(*e)->GetStringUTFChars(e,name,NULL);
 char out[PATH_MAX];
 int rc=JDK_Canonicalize(path,out,sizeof(out));
 (*e)->ReleaseStringUTFChars(e,name,path);
 if(rc<0){(*e)->ThrowNew(e,(*e)->FindClass(e,"java/io/IOException"),"canonicalization refused");return NULL;}
 return (*e)->NewStringUTF(e,out);
}
JNIEXPORT void JNICALL Java_Test_install(JNIEnv*e,jclass c){
 pathID=(*e)->GetFieldID(e,(*e)->FindClass(e,"java/io/File"),"path","Ljava/lang/String;");
 JNINativeMethod methods[]={
 {"checkAccess","(Ljava/io/File;I)Z",(void*)Java_java_io_UnixFileSystem_checkAccess},
 {"canonicalize0","(Ljava/lang/String;)Ljava/lang/String;",(void*)canonical}};
 assert((*e)->RegisterNatives(e,(*e)->FindClass(e,"java/io/UnixFileSystem"),methods,2)==0);
}
''')
    (w/'Test.java').write_text('''
import java.io.*;
import java.nio.file.*;
import org.apache.commons.io.FileUtils;
import static java.nio.charset.StandardCharsets.UTF_8;
class Test {
 static native void install();
 public static void main(String[] args) throws Exception {
  System.load(args[0]);
  Path root=Path.of(args[1]);
  install();
  for(String name:new String[]{"DIM1/data","DIM-1/data","stats"}) {
   File dir=root.resolve(name).toFile();
   if(!dir.mkdirs()||!dir.isDirectory()||dir.mkdirs())throw new AssertionError(dir);
  }
  File f=root.resolve("stats/player.json").toFile();
  if(f.canWrite()||f.exists())throw new AssertionError();
  FileUtils.writeStringToFile(f,"first",UTF_8);
  if(!f.canWrite()||!Files.readString(f.toPath()).equals("first")||f.canExecute())throw new AssertionError();
  FileUtils.writeStringToFile(f,"second",UTF_8);
  if(!Files.readString(f.toPath()).equals("second"))throw new AssertionError();
  Path link=Files.createSymbolicLink(root.resolve("link"),f.toPath());
  if(link.toFile().canWrite())throw new AssertionError();
  Path alias=Files.createSymbolicLink(root.resolve("alias"),root.resolve("stats"));
  if(alias.resolve("missing/child").toFile().mkdirs())throw new AssertionError();
  if(Files.createFile(root.resolve("denied")).toFile().canWrite())throw new AssertionError();
  System.out.println("PASS existing stats preserved, repeated Commons IO save, dimension parents, denial and link checks");
 }
}
''')
    cp=str(w)+':'+str(args.commons_io.resolve())
    subprocess.run(['clang','-dynamiclib','-I'+str(jdk/'include'),'-I'+str(jdk/'include/darwin'),w/'native.c','-o',w/'native.dylib'],check=True)
    subprocess.run([jdk/'bin/javac','-cp',cp,w/'Test.java'],check=True)
    subprocess.run([jdk/'bin/java','-ea','-cp',cp,'Test',w/'native.dylib',save],check=True)
