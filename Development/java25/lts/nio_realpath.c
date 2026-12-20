/* SPDX-License-Identifier: GPL-2.0-only WITH Classpath-exception-2.0 */
#include <stdlib.h>
#include "ps5Realpath.h"

/* ZipFS keys mounts by canonical path. Only the read-only packaged runtime
 * uses the Java 25 component walk. Preserve native semantics elsewhere. */
char *lts_nio_realpath(const char *path, char *out) {
    static const char root[] = "/app0/assets/java" LTS_MAJOR "/extra/";
    if (path && out && !strncmp(path, root, sizeof(root)-1) &&
        !strstr(path, "/../") && strcmp(strrchr(path, '/'), "/..") != 0) {
        if (ps5_descriptor_realpath(path, out) == 0) return out;
        if (errno != ELOOP) return NULL;
    }
    return realpath(path, out);
}
