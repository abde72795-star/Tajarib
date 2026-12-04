package com.tajarib.neonslider

import android.app.Activity
import android.os.Bundle
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.MotionEvent
import android.view.View
import kotlin.math.max
import kotlin.math.min

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.rgb(3, 25, 37)
        window.navigationBarColor = Color.rgb(3, 25, 37)
        window.decorView.systemUiVisibility = 0
        setContentView(NeonSliderView(this))
    }
}

private class NeonSliderView(context: android.content.Context) : View(context) {
    private val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    private var knob = 704f
    private var dragging = false
    private val left = 184f
    private val right = 1224f
    private val top = 0f
    private val designW = 1408f
    private val designH = 1536f
    private var scale = 1f
    private var offsetX = 0f
    private var offsetY = 0f

    init {
        setLayerType(View.LAYER_TYPE_SOFTWARE, null)
        isFocusable = true
        contentDescription = "مقبض تفاعلي مضيء، اسحبه يميناً أو يساراً"
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        canvas.drawColor(Color.rgb(3, 23, 35))
        scale = min(width / designW, height / designH)
        offsetX = (width - designW * scale) / 2f
        offsetY = (height - designH * scale) / 2f
        canvas.save()
        canvas.translate(offsetX, offsetY)
        canvas.scale(scale, scale)
        drawBackground(canvas)
        drawPanel(canvas)
        drawSlider(canvas)
        drawLabels(canvas)
        drawStage(canvas)
        canvas.restore()
    }

    private fun glow(color: Int, radius: Float, stroke: Float = 5f) {
        p.color = color
        p.style = Paint.Style.STROKE
        p.strokeWidth = stroke
        p.setShadowLayer(radius, 0f, 0f, color)
    }

    private fun noGlow() { p.clearShadowLayer() }

    private fun drawBackground(c: Canvas) {
        p.style = Paint.Style.FILL
        p.color = Color.rgb(3, 27, 40)
        c.drawRect(0f, 0f, designW, designH, p)
        // Subtle cyan atmospheric lights and particles.
        for (i in 0 until 46) {
            val x = ((i * 193 + 71) % 1360 + 24).toFloat()
            val y = ((i * 307 + 119) % 1490 + 20).toFloat()
            val r = if (i % 7 == 0) 8f else if (i % 3 == 0) 4.5f else 2.8f
            p.color = if (i % 4 == 0) Color.rgb(45, 196, 218) else Color.rgb(105, 225, 235)
            p.alpha = if (i % 3 == 0) 125 else 75
            p.setShadowLayer(18f, 0f, 0f, Color.CYAN)
            c.drawCircle(x, y, r, p)
        }
        noGlow()
        p.alpha = 255
        p.style = Paint.Style.STROKE
        p.strokeWidth = 2f
        p.color = Color.argb(55, 85, 220, 235)
        for (i in 0..5) {
            val path = Path().apply {
                moveTo(0f, 700f + i * 18f)
                cubicTo(160f, 760f + i * 18f, 250f, 900f + i * 18f, 420f, 900f + i * 18f)
                moveTo(1408f, 640f + i * 18f)
                cubicTo(1240f, 700f + i * 18f, 1170f, 860f + i * 18f, 990f, 880f + i * 18f)
            }
            c.drawPath(path, p)
        }
    }

    private fun drawPanel(c: Canvas) {
        val r = RectF(122f, 404f, 1286f, 1185f)
        p.style = Paint.Style.FILL
        p.color = Color.argb(218, 3, 35, 51)
        p.setShadowLayer(34f, 0f, 0f, Color.rgb(0, 205, 239))
        c.drawRoundRect(r, 58f, 58f, p)
        noGlow()
        glow(Color.rgb(31, 218, 245), 28f, 5f)
        c.drawRoundRect(r, 58f, 58f, p)
        noGlow()
        drawTranslationIcon(c, 185f, 475f, 1f)
        p.style = Paint.Style.FILL
        p.color = Color.rgb(240, 251, 252)
        p.textSize = 59f
        p.textAlign = Paint.Align.RIGHT
        p.typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.BOLD)
        c.drawText("قوة السماح بالترجمة", 1225f, 548f, p)
        p.typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
        p.color = Color.rgb(100, 202, 215)
        p.textSize = 43f
        c.drawText("لغة مختارة", 1225f, 715f, p)
        p.textAlign = Paint.Align.LEFT
        c.drawText("موسّع", 184f, 715f, p)
    }

    private fun drawSlider(c: Canvas) {
        val cy = 796f
        p.style = Paint.Style.FILL
        p.color = Color.argb(110, 0, 19, 31)
        c.drawRoundRect(RectF(left, cy - 58f, right, cy + 58f), 58f, 58f, p)
        glow(Color.rgb(65, 173, 191), 8f, 7f)
        c.drawRoundRect(RectF(left, cy - 58f, right, cy + 58f), 58f, 58f, p)
        noGlow()
        p.color = Color.rgb(44, 196, 215)
        p.strokeWidth = 5f
        c.drawLine(542f, cy - 55f, 542f, cy + 55f, p)
        c.drawLine(896f, cy - 55f, 896f, cy + 55f, p)
        // Chevron markers.
        p.style = Paint.Style.STROKE
        p.strokeWidth = 7f
        p.color = Color.rgb(79, 224, 235)
        for (j in 0..1) {
            val x = 565f + j * 30f
            c.drawLine(x + 12f, cy - 29f, x - 8f, cy, p)
            c.drawLine(x - 8f, cy, x + 12f, cy + 29f, p)
            val xr = 871f - j * 30f
            c.drawLine(xr - 12f, cy - 29f, xr + 8f, cy, p)
            c.drawLine(xr + 8f, cy, xr - 12f, cy + 29f, p)
        }
        // Movable luminous thumb.
        p.style = Paint.Style.FILL
        p.color = Color.rgb(0, 191, 215)
        p.setShadowLayer(38f, 0f, 0f, Color.rgb(0, 239, 255))
        c.drawRoundRect(RectF(knob - 108f, cy - 69f, knob + 108f, cy + 69f), 68f, 68f, p)
        p.color = Color.rgb(0, 215, 232)
        p.setShadowLayer(19f, 0f, 0f, Color.CYAN)
        c.drawRoundRect(RectF(knob - 103f, cy - 64f, knob + 103f, cy + 64f), 64f, 64f, p)
        noGlow()
        p.style = Paint.Style.STROKE
        p.strokeWidth = 4f
        p.color = Color.argb(180, 128, 255, 255)
        c.drawRoundRect(RectF(knob - 101f, cy - 62f, knob + 101f, cy + 62f), 62f, 62f, p)
        drawTranslationIcon(c, knob - 40f, cy - 27f, .72f)
        p.style = Paint.Style.FILL
    }

    private fun drawLabels(c: Canvas) {
        p.style = Paint.Style.FILL
        p.color = Color.rgb(185, 201, 211)
        p.textSize = 47f
        p.typeface = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
        p.textAlign = Paint.Align.RIGHT
        c.drawText("لغة مختارة فقط", 1210f, 968f, p)
        p.textAlign = Paint.Align.LEFT
        c.drawText("موسّع", 342f, 968f, p)
        p.textSize = 54f
        p.color = Color.rgb(220, 229, 234)
        c.drawText("3", 180f, 976f, p)
        p.textAlign = Paint.Align.RIGHT
        c.drawText("1", 1280f, 976f, p)
        p.textAlign = Paint.Align.CENTER
        c.drawText("2", 720f, 1032f, p)
        p.color = Color.rgb(90, 202, 218)
        p.textSize = 43f
        c.drawRoundRect(RectF(624f, 1045f, 815f, 1120f), 38f, 38f, p)
        p.color = Color.rgb(110, 220, 230)
        c.drawText("معتدل", 720f, 1097f, p)
        p.color = Color.rgb(5, 43, 58)
        c.drawRoundRect(RectF(895f, 1045f, 1230f, 1120f), 38f, 38f, p)
        p.color = Color.rgb(111, 204, 218)
        c.drawText("لغة مختارة فقط", 1062f, 1097f, p)
    }

    private fun drawStage(c: Canvas) {
        val r = RectF(336f, 1290f, 1105f, 1427f)
        p.style = Paint.Style.FILL
        p.color = Color.argb(60, 0, 70, 83)
        p.setShadowLayer(35f, 0f, 0f, Color.CYAN)
        c.drawRoundRect(r, 75f, 75f, p)
        noGlow()
        glow(Color.rgb(28, 229, 237), 25f, 5f)
        c.drawRoundRect(r, 75f, 75f, p)
        noGlow()
        p.style = Paint.Style.FILL
        p.textAlign = Paint.Align.CENTER
        p.textSize = 43f
        p.color = Color.rgb(204, 242, 244)
        c.drawText("المرحلة 2: اللغة المختارة + لغة ثانية", 720f, 1372f, p)
    }

    private fun drawTranslationIcon(c: Canvas, x: Float, y: Float, s: Float) {
        c.save()
        c.translate(x, y)
        c.scale(s, s)
        p.style = Paint.Style.STROKE
        p.strokeWidth = 5f
        p.color = Color.rgb(92, 228, 238)
        c.drawRoundRect(RectF(0f, 0f, 62f, 58f), 10f, 10f, p)
        c.drawLine(13f, 17f, 48f, 17f, p)
        c.drawLine(13f, 30f, 42f, 30f, p)
        c.drawLine(13f, 43f, 34f, 43f, p)
        c.drawRoundRect(RectF(48f, 53f, 106f, 105f), 10f, 10f, p)
        p.style = Paint.Style.FILL
        p.textSize = 35f
        p.textAlign = Paint.Align.CENTER
        p.typeface = android.graphics.Typeface.DEFAULT_BOLD
        c.drawText("文", 77f, 91f, p)
        p.style = Paint.Style.STROKE
        val path = Path().apply { moveTo(76f, 20f); cubicTo(101f, 17f, 104f, 33f, 105f, 42f); lineTo(96f, 35f); moveTo(105f, 42f); lineTo(112f, 32f) }
        c.drawPath(path, p)
        c.restore()
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        val x = (event.x - offsetX) / scale
        val y = (event.y - offsetY) / scale
        val inSlider = y in 700f..890f && x in (left - 30f)..(right + 30f)
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                if (inSlider) {
                    dragging = true
                    knob = x.coerceIn(542f, 896f)
                    invalidate()
                    parent?.requestDisallowInterceptTouchEvent(true)
                    return true
                }
            }
            MotionEvent.ACTION_MOVE -> if (dragging) {
                knob = x.coerceIn(542f, 896f)
                invalidate()
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> if (dragging) {
                dragging = false
                performClick()
                return true
            }
        }
        return true
    }

    override fun performClick(): Boolean {
        super.performClick()
        return true
    }
}
