package com.voxscribe.android

import kotlin.math.sqrt

/**
 * Two fixes for Nemotron found on Kaggle (December 2026, FLEURS, 80 clips per
 * language, numbers in benchmark/train/PLAN_accents_public.md):
 *
 *  - It drops the first words when speech starts right at the beginning of the
 *    recording. Half a second of silence in front fixed that in every language
 *    tested except Chinese. When the recording already starts with a pause,
 *    more silence did not help, and made Polish worse, so it is added only
 *    when speech starts right away.
 *  - In Chinese it sometimes writes runs of Thai letters inside the text.
 */
object NemotronInput {
    const val SAMPLE_RATE = 16_000

    /** The silence added in front, half a second. */
    const val LEAD_SAMPLES = SAMPLE_RATE / 2

    /** A recording whose speech starts sooner than this counts as starting right away. */
    private const val RIGHT_AWAY_SAMPLES = SAMPLE_RATE / 5

    /** 20 ms frames, as in the Kaggle test. */
    private const val FRAME = SAMPLE_RATE / 50

    /** [samples] with half a second of silence in front when it helps, otherwise [samples] itself. */
    fun withLeadingSilence(samples: FloatArray, language: String): FloatArray {
        if (language == "zh" || startOfSpeech(samples) >= RIGHT_AWAY_SAMPLES) return samples
        return FloatArray(LEAD_SAMPLES + samples.size).also { samples.copyInto(it, LEAD_SAMPLES) }
    }

    /**
     * Where speech starts, in samples: the first three 20 ms frames in a row
     * clearly louder than the quietest part of the recording, minus 50 ms.
     * The same rule the Kaggle test used to find recordings that start with
     * speech. 0 for a recording too short to tell.
     */
    fun startOfSpeech(samples: FloatArray): Int {
        val frames = samples.size / FRAME
        if (frames < 3) return 0
        val rms = DoubleArray(frames) { f ->
            var sum = 0.0
            for (i in f * FRAME until (f + 1) * FRAME) sum += samples[i].toDouble() * samples[i]
            sqrt(sum / FRAME + 1e-12)
        }
        val sorted = rms.sortedArray()
        val level = maxOf(percentile(sorted, 95.0) * 0.05, percentile(sorted, 5.0) * 3)
        for (k in 0 until frames - 2) {
            if (rms[k] > level && rms[k + 1] > level && rms[k + 2] > level) {
                return maxOf(0, k * FRAME - SAMPLE_RATE / 20)
            }
        }
        return 0
    }

    /** Linear percentile of an already sorted array, as numpy's default. */
    private fun percentile(sorted: DoubleArray, p: Double): Double {
        val at = (sorted.size - 1) * p / 100
        val low = at.toInt()
        val high = minOf(low + 1, sorted.size - 1)
        return sorted[low] + (sorted[high] - sorted[low]) * (at - low)
    }

    /** Removes Thai letters from Nemotron's Chinese text; other languages are returned as they are. */
    fun cleanText(text: String, language: String): String {
        if (language != "zh" || THAI.find(text) == null) return text
        return THAI.replace(text, "").replace(Regex("\\s{2,}"), " ").trim()
    }

    private val THAI = Regex("[\\u0E00-\\u0E7F]+")
}
