package com.tajarib.neonslider

import android.content.Context
import android.graphics.*
import android.view.MotionEvent
import android.view.View
import kotlin.math.hypot

class DrawingPadView(context: Context) : View(context) {
    enum class Brush { PEN, PENCIL, MARKER, SOFT, ERASER }
    enum class Paper { BLANK, GRID, DOTS, LINES }
    private data class Stroke(val path: Path, val color: Int, val width: Float, val brush: Brush)
    private val strokes = mutableListOf<Stroke>()
    private var activePath: Path? = null
    private var activeBrush = Brush.PEN
    private var activeColor = Color.rgb(91, 67, 91)
    private var brushWidth = 7f
    private var paper = Paper.BLANK
    private var lastX = 0f
    private var lastY = 0f
    private var lastMidX = 0f
    private var lastMidY = 0f
    private var pointerCount = 0
    private var undoGesture = false
    private var stabilizedX = 0f
    private var stabilizedY = 0f
    private val colors = intArrayOf(
        Color.rgb(91,67,91), Color.BLACK, Color.WHITE, Color.rgb(236,116,166),
        Color.rgb(55,174,169), Color.rgb(105,132,220), Color.rgb(255,174,91),
        Color.rgb(150,190,125), Color.rgb(170,130,210), Color.RED
    )
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
        isDither = true
    }

    init { setLayerType(LAYER_TYPE_SOFTWARE, null); setBackgroundColor(Color.WHITE); isFocusable = true }
    fun undo() { if (strokes.isNotEmpty()) { strokes.removeAt(strokes.lastIndex); invalidate() } }
    fun clear() { strokes.clear(); activePath = null; invalidate() }
    fun setColor(color: Int) { activeColor = color; if (activeBrush == Brush.ERASER) activeBrush = Brush.PEN }
    fun availableColors() = colors.copyOf()
    fun setBrush(brush: Brush) { activeBrush = brush }
    fun setWidth(width: Float) { brushWidth = width.coerceIn(1.5f, 42f) }
    fun setPaper(value: Paper) { paper = value; invalidate() }
    fun currentPaper() = paper
    fun currentBrush() = activeBrush

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        drawPaper(canvas)
        strokes.forEach { drawStroke(canvas, it) }
        activePath?.let { drawStroke(canvas, Stroke(it, activeColor, brushWidth, activeBrush)) }
    }

    private fun drawPaper(canvas: Canvas) {
        canvas.drawColor(Color.WHITE)
        val gridPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.rgb(237,218,230); strokeWidth = 1f }
        when (paper) {
            Paper.BLANK -> Unit
            Paper.GRID -> {
                for (x in 0..width step 32) canvas.drawLine(x.toFloat(),0f,x.toFloat(),height.toFloat(),gridPaint)
                for (y in 0..height step 32) canvas.drawLine(0f,y.toFloat(),width.toFloat(),y.toFloat(),gridPaint)
            }
            Paper.LINES -> for (y in 0..height step 38) canvas.drawLine(0f,y.toFloat(),width.toFloat(),y.toFloat(),gridPaint)
            Paper.DOTS -> for (x in 12..width step 24) for (y in 12..height step 24) canvas.drawCircle(x.toFloat(),y.toFloat(),1.2f,gridPaint)
        }
    }

    private fun drawStroke(canvas: Canvas, stroke: Stroke) {
        paint.color = stroke.color
        paint.strokeWidth = stroke.width
        paint.alpha = when (stroke.brush) { Brush.MARKER -> 105; Brush.SOFT -> 150; else -> 255 }
        paint.maskFilter = if (stroke.brush == Brush.SOFT) BlurMaskFilter(stroke.width * .65f, BlurMaskFilter.Blur.NORMAL) else null
        paint.xfermode = if (stroke.brush == Brush.ERASER) PorterDuffXfermode(PorterDuff.Mode.CLEAR) else null
        canvas.drawPath(stroke.path, paint)
        paint.xfermode = null; paint.maskFilter = null; paint.alpha = 255
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                pointerCount = 1; undoGesture = false
                stabilizedX = event.x; stabilizedY = event.y
                lastX = stabilizedX; lastY = stabilizedY
                activePath = Path().apply { moveTo(lastX,lastY) }
                invalidate(); return true
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                pointerCount = event.pointerCount
                if (event.pointerCount >= 2 && !undoGesture) { undo(); activePath = null; undoGesture = true }
                invalidate(); return true
            }
            MotionEvent.ACTION_MOVE -> {
                if (event.pointerCount >= 2) return true
                val x = event.x; val y = event.y
                // Gentle real-time stabilization and quadratic interpolation keep finger strokes fluid.
                stabilizedX += (x - stabilizedX) * .72f
                stabilizedY += (y - stabilizedY) * .72f
                val midX = (lastX + stabilizedX) / 2f
                val midY = (lastY + stabilizedY) / 2f
                activePath?.quadTo(lastX,lastY,midX,midY)
                lastX = stabilizedX; lastY = stabilizedY
                invalidate(); return true
            }
            MotionEvent.ACTION_POINTER_UP -> { pointerCount = event.pointerCount - 1; return true }
            MotionEvent.ACTION_UP -> {
                if (!undoGesture) activePath?.let { strokes += Stroke(it, activeColor, brushWidth, activeBrush) }
                activePath = null; pointerCount = 0; invalidate(); performClick(); return true
            }
            MotionEvent.ACTION_CANCEL -> { activePath = null; pointerCount = 0; invalidate(); return true }
        }
        return true
    }
    override fun performClick(): Boolean { super.performClick(); return true }

    fun exportBitmap(): Bitmap {
        check(width > 0 && height > 0) { "Drawing area is not ready" }
        val bitmap = Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888)
        draw(Canvas(bitmap)); return bitmap
    }
}
