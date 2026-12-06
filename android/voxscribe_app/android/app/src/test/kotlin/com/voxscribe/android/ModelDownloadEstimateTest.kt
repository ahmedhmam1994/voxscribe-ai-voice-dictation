package com.voxscribe.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ModelDownloadEstimateTest {
    @Test
    fun waitsForEnoughDataBeforeGuessing() {
        assertNull(ModelDownload.estimateSecondsLeft(10_000_000, 4_000, 500_000_000))
        assertNull(ModelDownload.estimateSecondsLeft(1_000_000, 10_000, 500_000_000))
    }

    @Test
    fun usesTheAverageSpeedSoFar() {
        // 0.6 MB/s, 530 MB to go: about 14.7 minutes, as on the 6 Dec test line.
        assertEquals(883, ModelDownload.estimateSecondsLeft(6_000_000, 10_000, 530_000_000))
    }

    @Test
    fun neverNegative() {
        assertEquals(0, ModelDownload.estimateSecondsLeft(6_000_000, 10_000, -5))
    }
}
