/* SPDX-License-Identifier: GPL-2.0-only WITH Classpath-exception-2.0 */
#include <stdlib.h>
#include "ps5Realpath.h"

/* ZipFS resolves the same path on mount, resource lookup and close. Use
 * descriptor checks for the packaged image and explicit consumer roots. */
char *lts_nio_realpath(const char *path, char *out) {
    static const char *const roots[] = {
        "/app0/assets/java" LTS_MAJOR "/extra/",
#ifdef LTS_NIO_ROOTS
        LTS_NIO_ROOTS,
#endif
    };
    if (path && out && path[0] == '/' && !strstr(path, "/../") &&
        strcmp(strrchr(path, '/'), "/..") != 0) {
        for (size_t i = 0; i < sizeof(roots) / sizeof(roots[0]); ++i) {
            if (strncmp(path, roots[i], strlen(roots[i])) != 0) continue;
            if (ps5_descriptor_realpath(path, out) == 0) return out;
            // Keep the existing packaged-image link behavior. A writable
            // consumer path must pass the no-follow walk on every lookup.
            if (i != 0 || errno != ELOOP) return NULL;
            break;
        }
    }
    return realpath(path, out);
}

#if defined(LTS_JAVA17_FILE_ROOTS) && defined(LTS_NIO_ROOTS)
/* File.mkdirs canonicalizes a missing descendant, then retries each parent.
 * Expose ENOENT on a verified missing component so that walk can proceed.
 * Leave ordinary realpath results and unregistered paths alone. */
char *lts_file_realpath(const char *path, char *out) {
    char *result = realpath(path, out);
    if (result || errno != EPERM || !path || !out) return result;
    static const char *const roots[] = { LTS_NIO_ROOTS };
    for (size_t i = 0; i < sizeof(roots) / sizeof(roots[0]); ++i) {
        if (strncmp(path, roots[i], strlen(roots[i])) != 0) continue;
        if (strstr(path, "/../") || strcmp(strrchr(path, '/'), "/..") == 0)
            return NULL;
        if (strlen(path) >= PATH_MAX) {
            errno = ENAMETOOLONG;
            return NULL;
        }
        if (ps5_descriptor_realpath(path, out) == 0) return out;
        if (errno == ENOTDIR) errno = ELOOP;
        return NULL;
    }
    return NULL;
}
#endif
