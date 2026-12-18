package com.voxscribe.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class NemotronInputTest {
    private val rate = NemotronInput.SAMPLE_RATE

    /** [pause] seconds of near silence, then [speech] seconds of a loud tone. */
    private fun clip(pause: Double, speech: Double = 1.0): FloatArray {
        val quiet = (pause * rate).toInt()
        val total = quiet + (speech * rate).toInt()
        return FloatArray(total) { i ->
            if (i < quiet) 0.0005f * sin(i * 0.7).toFloat()
            else 0.3f * sin(2 * PI * 220 * i / rate).toFloat()
        }
    }

    @Test
    fun `finds where speech starts`() {
        assertEquals(0, NemotronInput.startOfSpeech(clip(0.0)))
        val start = NemotronInput.startOfSpeech(clip(0.6))
        assertTrue("start was $start", start in (0.5 * rate).toInt()..(0.6 * rate).toInt())
    }

    @Test
    fun `adds half a second only when speech starts right away`() {
        val now = clip(0.0)
        val padded = NemotronInput.withLeadingSilence(now, "ar")
        assertEquals(now.size + rate / 2, padded.size)
        assertTrue((0 until rate / 2).all { padded[it] == 0f })
        assertEquals(now[100], padded[rate / 2 + 100])

        val paused = clip(0.6)
        assertSame(paused, NemotronInput.withLeadingSilence(paused, "ar"))
    }

    @Test
    fun `never adds silence for Chinese`() {
        val now = clip(0.0)
        assertSame(now, NemotronInput.withLeadingSilence(now, "zh"))
    }

    @Test
    fun `a recording too short to judge is left alone or padded safely`() {
        assertEquals(rate / 2, NemotronInput.withLeadingSilence(FloatArray(0), "ru").size)
        assertEquals(0, NemotronInput.startOfSpeech(FloatArray(10)))
    }

    @Test
    fun `removes Thai letters from Chinese only`() {
        assertEquals("你好 世界", NemotronInput.cleanText("你好 ฮฮฮ 世界", "zh"))
        assertEquals("你好世界", NemotronInput.cleanText("你好ฮฮ世界", "zh"))
        assertEquals("สวัสดี", NemotronInput.cleanText("สวัสดี", "ja"))
        assertEquals("plain", NemotronInput.cleanText("plain", "zh"))
    }
}
