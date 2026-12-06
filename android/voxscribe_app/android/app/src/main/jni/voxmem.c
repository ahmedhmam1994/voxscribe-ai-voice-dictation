// Hands memory the allocator is holding on to back to the system.
// Used after the speech model is unloaded (see NativeMemory.kt): without it the
// freed model (hundreds of MB) stays counted against the app.
#include <jni.h>
#include <malloc.h>

#ifndef M_PURGE
#define M_PURGE -101
#endif
#ifndef M_PURGE_ALL
#define M_PURGE_ALL -104
#endif

JNIEXPORT jint JNICALL
Java_com_voxscribe_android_NativeMemory_purge(JNIEnv *env, jclass cls) {
    (void) env;
    (void) cls;
    // M_PURGE_ALL (Android 14+) also empties the allocator's caches; older
    // versions answer 0 and fall back to M_PURGE (Android 9+). Before that,
    // mallopt ignores both and nothing happens.
    int done = mallopt(M_PURGE_ALL, 0);
    if (done == 0) done = mallopt(M_PURGE, 0);
    return done;
}
