package com.tajarib.neonslider

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.view.MotionEvent
import android.view.View

class DrawingPadView(context: Context) : View(context) {
    private data class Stroke(val path: Path, val color: Int)
    private val strokes = mutableListOf<Stroke>()
    private val palette = intArrayOf(Color.rgb(91, 67, 91), Color.rgb(236, 116, 166), Color.rgb(55, 174, 169), Color.rgb(105, 132, 220))
    private var colorIndex = 0
    private var activePath: Path? = null
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 7f
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }

    init { setBackgroundColor(Color.WHITE); isFocusable = true }

    fun clear() { strokes.clear(); activePath = null; invalidate() }
    fun nextColor() { colorIndex = (colorIndex + 1) % palette.size }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        paint.color = Color.rgb(245, 222, 234)
        paint.strokeWidth = 1f
        for (x in 0..width step 36) canvas.drawLine(x.toFloat(), 0f, x.toFloat(), height.toFloat(), paint)
        for (y in 0..height step 36) canvas.drawLine(0f, y.toFloat(), width.toFloat(), y.toFloat(), paint)
        paint.strokeWidth = 7f
        strokes.forEach { stroke -> paint.color = stroke.color; canvas.drawPath(stroke.path, paint) }
        activePath?.let { paint.color = palette[colorIndex]; canvas.drawPath(it, paint) }
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                activePath = Path().apply { moveTo(event.x, event.y) }
                invalidate()
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                activePath?.lineTo(event.x, event.y)
                invalidate()
                return true
            }
            MotionEvent.ACTION_UP -> {
                activePath?.let { strokes += Stroke(it, palette[colorIndex]) }
                activePath = null
                invalidate()
                performClick()
                return true
            }
            MotionEvent.ACTION_CANCEL -> { activePath = null; invalidate(); return true }
        }
        return true
    }

    override fun performClick(): Boolean { super.performClick(); return true }

    fun exportBitmap(): Bitmap {
        check(width > 0 && height > 0) { "Drawing area is not ready" }
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        draw(Canvas(bitmap))
        return bitmap
    }
}
