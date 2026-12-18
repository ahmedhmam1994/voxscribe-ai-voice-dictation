package com.voxscribe.android

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PathMeasure
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.os.SystemClock
import android.util.AttributeSet
import android.view.View
import android.view.animation.DecelerateInterpolator

/**
 * The floating button, "the cursor" (design/bubble-concept.html): a dark glass
 * squircle with a thin colored edge and the VoxScribe mark, three sound bars
 * and a text cursor. It does not look like a chat app's green mic button.
 *
 *  - Ready ([Mode.ICON], [Glyph.MARK]): the bars rest, the cursor blinks slowly.
 *  - Listening ([Mode.LEVEL]): the bars follow the live mic level ([pushLevel]),
 *    the edge is brighter and a ring pulses out. In the last seconds before a
 *    recording's time limit the edge fills in, so the cut-off is no surprise.
 *  - Writing ([Mode.WORKING], amber): the bars fold into the cursor one by one.
 *  - Done ([Glyph.CHECK]) draws a tick; a failure ([Glyph.ALERT]) shows "!" in red.
 *
 * BubbleService picks the mode, glyph and [accent]. The level is information,
 * so it always moves; the blink, the fold, the ring, the tick drawing and
 * [ping] are decoration and stand still when the system's animations are off
 * (Developer options animator scale 0, or Remove animations in Accessibility).
 */
class BubbleView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
) : View(context, attrs) {

    enum class Mode { ICON, LEVEL, WORKING }

    /** What the button shows while in [Mode.ICON]. */
    enum class Glyph { MARK, CHECK, ALERT }

    var mode = Mode.ICON
        set(value) {
            if (field == value) return
            field = value
            if (value == Mode.LEVEL) {
                history.fill(0f)
                smoothed = 0f
                pending = 0f
            }
            phase = 0f
            restartFrames()
            invalidate()
        }

    var glyph = Glyph.MARK
        set(value) {
            if (field == value) return
            field = value
            tickProgress = if (value == Glyph.CHECK && ValueAnimator.areAnimatorsEnabled()) 0f else 1f
            restartFrames()
            invalidate()
        }

    /** The edge, bars and cursor color for the current state. */
    var accent: Int = Color.parseColor("#3ECF8E")
        set(value) {
            if (field == value) return
            field = value
            invalidate()
        }

    /** When the recording will be stopped (elapsedRealtime), or 0 for no limit. */
    var recordingDeadline = 0L

    private val density = resources.displayMetrics.density
    private val bodyPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val shinePaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val edgePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val markPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val squircle = Path()
    private val squircleBox = RectF()
    private val edgeMeasure = PathMeasure()
    private val segment = Path()
    private val tick = Path()
    private val rect = RectF()

    // Newest level first. The middle bar shows history[0], the outer bars an
    // older value, so a word "ripples" out from the middle.
    private val history = FloatArray(3)
    private var smoothed = 0f
    private var pending = 0f
    private var phase = 0f
    private var tickProgress = 1f
    private var pingAnimator: ValueAnimator? = null
    private var pingProgress = -1f

    /** A new 0 to 1 level from the microphone (main thread). */
    fun pushLevel(level: Float) {
        if (level > pending) pending = level
    }

    private val frame = object : Runnable {
        override fun run() {
            if (!isAttachedToWindow) return
            val animate = ValueAnimator.areAnimatorsEnabled()
            when {
                mode == Mode.LEVEL -> {
                    val target = pending
                    pending = 0f
                    smoothed = if (target > smoothed) {
                        smoothed + (target - smoothed) * 0.6f
                    } else {
                        smoothed * 0.8f + target * 0.2f
                    }
                    System.arraycopy(history, 0, history, 1, history.size - 1)
                    history[0] = smoothed
                    if (animate) phase += FRAME_STEP
                }
                mode == Mode.WORKING && animate -> phase += FRAME_STEP
                glyph == Glyph.CHECK && tickProgress < 1f ->
                    tickProgress = (tickProgress + TICK_STEP).coerceAtMost(1f)
                glyph == Glyph.MARK && animate -> phase += FRAME_STEP
                else -> {
                    invalidate()
                    return
                }
            }
            invalidate()
            postOnAnimation(this)
        }
    }

    private fun restartFrames() {
        removeCallbacks(frame)
        if (isAttachedToWindow) postOnAnimation(frame)
    }

    /** One ring that grows out from the middle and fades. Skipped when animations are off. */
    fun ping() {
        if (!ValueAnimator.areAnimatorsEnabled()) return
        pingAnimator?.cancel()
        pingAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = PING_MS
            interpolator = DecelerateInterpolator(1.6f)
            addUpdateListener {
                pingProgress = it.animatedValue as Float
                invalidate()
            }
            addListener(object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(animation: Animator) {
                    pingProgress = -1f
                    invalidate()
                }
            })
            start()
        }
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        restartFrames()
    }

    override fun onDetachedFromWindow() {
        removeCallbacks(frame)
        pingAnimator?.cancel()
        super.onDetachedFromWindow()
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        // A margin around the squircle leaves room for the pulse ring.
        val inset = MARGIN_DP * density
        squircleBox.set(inset, inset, w - inset, h - inset)
        val radius = squircleBox.width() * CORNER
        squircle.reset()
        squircle.addRoundRect(squircleBox, radius, radius, Path.Direction.CW)
        edgeMeasure.setPath(squircle, true)
        bodyPaint.shader = LinearGradient(
            squircleBox.left, squircleBox.top, squircleBox.right * 0.7f, squircleBox.bottom,
            BODY_TOP, BODY_BOTTOM, Shader.TileMode.CLAMP,
        )
        shinePaint.shader = RadialGradient(
            squircleBox.left + squircleBox.width() * 0.3f,
            squircleBox.top + squircleBox.height() * 0.15f,
            squircleBox.width() * 0.75f,
            Color.argb(20, 255, 255, 255), Color.TRANSPARENT, Shader.TileMode.CLAMP,
        )
    }

    override fun onDraw(canvas: Canvas) {
        if (squircleBox.isEmpty) return
        drawPulse(canvas)
        canvas.drawPath(squircle, bodyPaint)
        canvas.drawPath(squircle, shinePaint)
        drawEdge(canvas)
        when {
            mode == Mode.ICON && glyph == Glyph.CHECK -> drawTick(canvas)
            mode == Mode.ICON && glyph == Glyph.ALERT -> drawAlert(canvas)
            else -> drawMark(canvas)
        }
        drawPing(canvas)
    }

    private fun drawEdge(canvas: Canvas) {
        val listening = mode == Mode.LEVEL
        edgePaint.strokeWidth = (if (listening) 2f else 1.5f) * density
        edgePaint.color = accent
        edgePaint.alpha = if (listening) 255 else 180
        canvas.drawPath(squircle, edgePaint)
        if (!listening || recordingDeadline == 0L) return
        val remaining = recordingDeadline - SystemClock.elapsedRealtime()
        if (remaining >= LIMIT_WARNING_MS) return
        // The time limit: a thicker edge fills in from the top.
        val filled = (1f - remaining.toFloat() / LIMIT_WARNING_MS).coerceIn(0f, 1f)
        segment.reset()
        edgeMeasure.getSegment(0f, edgeMeasure.length * filled, segment, true)
        edgePaint.strokeWidth = 3.5f * density
        edgePaint.alpha = 255
        canvas.drawPath(segment, edgePaint)
    }

    /** While listening, a ring grows from the edge and fades, about once a second. */
    private fun drawPulse(canvas: Canvas) {
        if (mode != Mode.LEVEL || !ValueAnimator.areAnimatorsEnabled()) return
        val t = (phase / PULSE_PERIOD) % 1f
        val grow = MARGIN_DP * density * t
        rect.set(squircleBox)
        rect.inset(-grow, -grow)
        val radius = rect.width() * CORNER
        edgePaint.strokeWidth = 1.5f * density
        edgePaint.color = accent
        edgePaint.alpha = (170 * (1f - t)).toInt()
        canvas.drawRoundRect(rect, radius, radius, edgePaint)
    }

    /**
     * The mark, in its 60 by 56 box (x 24 to 84, y 26 to 82, the same shapes as
     * ic_launcher_foreground.xml), scaled to just over half the squircle.
     */
    private fun drawMark(canvas: Canvas) {
        val scale = squircleBox.width() * MARK_SHARE / MARK_W
        canvas.save()
        canvas.translate(
            squircleBox.centerX() - (MARK_X + MARK_W / 2f) * scale,
            squircleBox.centerY() - (MARK_Y + MARK_H / 2f) * scale,
        )
        canvas.scale(scale, scale)
        markPaint.color = accent
        val animate = ValueAnimator.areAnimatorsEnabled()
        for (i in 0 until 3) {
            val x = BAR_X[i]
            val restHalf = BAR_HALF[i]
            var half = restHalf
            var shift = 0f
            var alpha = 255
            when (mode) {
                Mode.LEVEL -> {
                    val value = history[if (i == 1) 0 else 2].coerceIn(0f, 1f)
                    half = BAR_MIN_HALF + value * (BAR_MAX_HALF[i] - BAR_MIN_HALF)
                }
                Mode.WORKING -> if (animate) {
                    // Each bar slides into the cursor, flattening and fading, then comes back.
                    val local = ((phase - i * FOLD_STAGGER) / FOLD_PERIOD).mod(1f)
                    val k = if (local < 0.45f) local / 0.45f else (1f - local) / 0.55f
                    val eased = k * k * (3 - 2 * k)
                    shift = 10f * eased
                    half = restHalf * (1f - 0.8f * eased)
                    alpha = (255 * (1f - eased)).toInt()
                }
                Mode.ICON -> Unit
            }
            markPaint.alpha = alpha
            rect.set(x + shift, BAR_CY - half, x + shift + BAR_W, BAR_CY + half)
            canvas.drawRoundRect(rect, BAR_W / 2, BAR_W / 2, markPaint)
        }
        // The cursor: blinks slowly while ready, steady otherwise.
        val blinkDim = mode == Mode.ICON && animate && (phase / BLINK_PERIOD) % 1f >= 0.5f
        markPaint.alpha = if (blinkDim) 64 else 255
        canvas.drawPath(CURSOR, markPaint)
        canvas.restore()
    }

    /** A tick that draws itself, in the mark's box. */
    private fun drawTick(canvas: Canvas) {
        val scale = squircleBox.width() * MARK_SHARE / MARK_W
        canvas.save()
        canvas.translate(
            squircleBox.centerX() - (MARK_X + MARK_W / 2f) * scale,
            squircleBox.centerY() - (MARK_Y + MARK_H / 2f) * scale,
        )
        canvas.scale(scale, scale)
        tick.reset()
        tick.moveTo(36f, 55f)
        tick.lineTo(49f, 68f)
        tick.lineTo(74f, 41f)
        strokePaint.color = accent
        strokePaint.strokeWidth = 7f
        if (tickProgress >= 1f) {
            canvas.drawPath(tick, strokePaint)
        } else {
            val measure = PathMeasure(tick, false)
            segment.reset()
            measure.getSegment(0f, measure.length * tickProgress, segment, true)
            canvas.drawPath(segment, strokePaint)
        }
        canvas.restore()
    }

    /** "!" in the accent color, for a dictation that did not land. */
    private fun drawAlert(canvas: Canvas) {
        val unit = squircleBox.width() / 100f
        val cx = squircleBox.centerX()
        val cy = squircleBox.centerY()
        markPaint.color = accent
        markPaint.alpha = 255
        rect.set(cx - 4.5f * unit, cy - 26f * unit, cx + 4.5f * unit, cy + 8f * unit)
        canvas.drawRoundRect(rect, 4.5f * unit, 4.5f * unit, markPaint)
        canvas.drawCircle(cx, cy + 20f * unit, 5.5f * unit, markPaint)
    }

    private fun drawPing(canvas: Canvas) {
        if (pingProgress < 0f) return
        val grow = MARGIN_DP * density * pingProgress
        rect.set(squircleBox)
        rect.inset(-grow, -grow)
        val radius = rect.width() * CORNER
        edgePaint.strokeWidth = 2.5f * density
        edgePaint.color = accent
        edgePaint.alpha = (220 * (1f - pingProgress)).toInt()
        canvas.drawRoundRect(rect, radius, radius, edgePaint)
    }

    companion object {
        /** How long before the time limit the edge starts filling. */
        const val LIMIT_WARNING_MS = 15_000L

        private const val PING_MS = 900L
        private const val MARGIN_DP = 3f
        private const val CORNER = 24f / 68f
        private const val MARK_SHARE = 0.56f
        private const val MARK_X = 24f
        private const val MARK_Y = 26f
        private const val MARK_W = 60f
        private const val MARK_H = 56f
        private const val BAR_W = 8f
        private const val BAR_CY = 54f
        private val BAR_X = floatArrayOf(24f, 38f, 52f)
        private val BAR_HALF = floatArrayOf(10f, 18f, 10f)
        private const val BAR_MIN_HALF = 4f
        private val BAR_MAX_HALF = floatArrayOf(20f, 26f, 20f)

        // Animation timing in frames of about 16 ms.
        private const val FRAME_STEP = 1f
        private const val BLINK_PERIOD = 96f
        private const val PULSE_PERIOD = 84f
        private const val FOLD_PERIOD = 72f
        private const val FOLD_STAGGER = 9f
        private const val TICK_STEP = 1f / 22f

        /** The cursor as one shape, so a dimmed cursor has no brighter overlaps. */
        private val CURSOR = Path().apply {
            addRect(70f, 29f, 77f, 79f, Path.Direction.CW)
            val caps = Path().apply {
                addRoundRect(RectF(63f, 26f, 84f, 32f), 3f, 3f, Path.Direction.CW)
                addRoundRect(RectF(63f, 76f, 84f, 82f), 3f, 3f, Path.Direction.CW)
            }
            op(caps, Path.Op.UNION)
        }

        private val BODY_TOP = Color.parseColor("#1A1C25")
        private val BODY_BOTTOM = Color.parseColor("#0E0F14")

    }
}
