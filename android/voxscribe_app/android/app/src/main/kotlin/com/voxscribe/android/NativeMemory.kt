package com.voxscribe.android

import android.util.Log

/**
 * Gives freed native memory back to the system. After the speech model is
 * unloaded the allocator keeps its pages (about 840 MB on the Xiaomi test
 * phone, 6 Dec 2026) and Android still counts them against the app; [purge]
 * returns them, so an idle app is small to the memory killer.
 */
object NativeMemory {
    private const val TAG = "NativeMemory"

    private val loaded: Boolean = try {
        System.loadLibrary("voxmem")
        true
    } catch (e: Throwable) {
        // Missing library (unit tests on the JVM, or an odd device): purging is only a saving.
        Log.w(TAG, "voxmem not available: ${e.message}")
        false
    }

    @JvmStatic
    private external fun purge(): Int

    /** True when the allocator agreed to release its free memory. */
    fun release(): Boolean {
        if (!loaded) return false
        return try {
            purge() != 0
        } catch (e: Throwable) {
            Log.w(TAG, "purge failed", e)
            false
        }
    }
}
