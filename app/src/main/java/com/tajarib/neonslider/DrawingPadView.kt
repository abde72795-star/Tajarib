package com.tajarib.neonslider

import android.content.Context
import android.graphics.*
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import kotlin.math.abs

class DrawingPadView(context: Context) : View(context) {
    enum class Brush { PEN, PENCIL, MARKER, SOFT, ERASER, ERASER_SOFT, ERASER_BLOCK }
    enum class Paper { BLANK, GRID, DOTS, LINES }
    private data class Stroke(val path: Path, val color: Int, val width: Float, val brush: Brush)
    private data class NoteText(val value: String, var x: Float, var y: Float, val color: Int, var size: Float, val fontStyle: Int)
    private val strokes = mutableListOf<Stroke>()
    private val texts = mutableListOf<NoteText>()
    private val undoHistory = mutableListOf<Pair<String,Int>>()
    private var activePath: Path? = null
    private var activeBrush = Brush.PEN
    private var activeColor = Color.rgb(91, 67, 91)
    private var brushWidth = 7f
    private var paper = Paper.BLANK
    private var lastX = 0f
    private var lastY = 0f
    private var smoothX = 0f
    private var smoothY = 0f
    private var scale = 1f
    private var panX = 0f
    private var panY = 0f
    private var twoFingerMoved = false
    private var lastCentroidX = 0f
    private var lastCentroidY = 0f
    private var twoFingerStartDistance = 0f
    private var pendingTwoFingerUndo = false
    private var twoFingerStart = 0L
    private var twoFingerX = 0f
    private var twoFingerY = 0f
    private var movedDuringGesture = false
    private var scaling = false
    private var selectedTextIndex = -1
    private var lastTextX = 0f
    private var lastTextY = 0f
    private val scaleDetector = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScaleBegin(detector: ScaleGestureDetector): Boolean { scaling = true; pendingTwoFingerUndo = false; return true }
        override fun onScale(detector: ScaleGestureDetector): Boolean {
            if(selectedTextIndex in texts.indices) {
                texts[selectedTextIndex].size=(texts[selectedTextIndex].size*detector.scaleFactor).coerceIn(10f,120f)
                invalidate();return true
            }
            val old = scale
            scale = (scale * detector.scaleFactor).coerceIn(0.35f, 8f)
            val ratio = scale / old
            panX = detector.focusX - width / 2f - (detector.focusX - panX - width / 2f) * ratio
            panY = detector.focusY - height / 2f - (detector.focusY - panY - height / 2f) * ratio
            invalidate(); return true
        }
        override fun onScaleEnd(detector: ScaleGestureDetector) { post { scaling = false } }
    })
    private val colors = intArrayOf(
        Color.rgb(91,67,91), Color.BLACK, Color.WHITE, Color.rgb(236,116,166),
        Color.rgb(55,174,169), Color.rgb(105,132,220), Color.rgb(255,174,91),
        Color.rgb(150,190,125), Color.rgb(170,130,210), Color.RED
    )
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND; isDither = true
    }

    init { setLayerType(LAYER_TYPE_SOFTWARE, null); setBackgroundColor(Color.rgb(218,216,222)); isFocusable = true }
    fun undo() {
        val action=undoHistory.removeLastOrNull() ?: return
        if(action.first=="stroke" && action.second in strokes.indices) strokes.removeAt(action.second)
        if(action.first=="text" && action.second in texts.indices) texts.removeAt(action.second)
        selectedTextIndex=-1
        invalidate()
    }
    fun clear() { strokes.clear(); texts.clear(); undoHistory.clear(); selectedTextIndex=-1; activePath = null; invalidate() }
    fun setColor(color: Int) { activeColor = color; if (activeBrush == Brush.ERASER || activeBrush == Brush.ERASER_SOFT || activeBrush == Brush.ERASER_BLOCK) activeBrush = Brush.PEN; invalidate() }
    fun availableColors() = colors.copyOf()
    fun setBrush(brush: Brush) { activeBrush = brush }
    fun setWidth(width: Float) { brushWidth = width.coerceIn(1.5f, 42f) }
    fun setPaper(value: Paper) { paper = value; invalidate() }
    fun zoomBy(factor: Float) { scale = (scale * factor).coerceIn(.5f, 4f); invalidate() }
    fun addText(value: String, size: Float = 26f, fontStyle: Int = 0) {
        if (value.isNotBlank()) { texts.add(NoteText(value, width / (2f * scale), height / (2f * scale), activeColor, size, fontStyle.coerceIn(0, 3))); undoHistory.add("text" to texts.lastIndex); invalidate() }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val save = canvas.save()
        canvas.translate(panX, panY)
        canvas.scale(scale, scale, width / 2f, height / 2f)
        drawPaper(canvas)
        // CLEAR erases only the drawing layer, revealing the selected page beneath it.
        val layer = canvas.saveLayer(0f, 0f, width.toFloat(), height.toFloat(), null)
        strokes.forEach { drawStroke(canvas, it) }
        activePath?.let { drawStroke(canvas, Stroke(it, activeColor, brushWidth, activeBrush)) }
        canvas.restoreToCount(layer)
        val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL; typeface = Typeface.create("sans-serif", Typeface.NORMAL) }
        texts.forEachIndexed { index,item ->
            textPaint.color = item.color; textPaint.textSize = item.size; textPaint.typeface = Typeface.create("sans-serif", item.fontStyle)
            canvas.drawText(item.value, item.x, item.y, textPaint)
            if(index==selectedTextIndex) {
                val bounds=android.graphics.Rect();textPaint.getTextBounds(item.value,0,item.value.length,bounds)
                val outline=Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.rgb(75,180,174);style=Paint.Style.STROKE;strokeWidth=2f }
                canvas.drawRoundRect(item.x-6,item.y-bounds.height()-6,item.x+textPaint.measureText(item.value)+6,item.y+7,8f,8f,outline)
            }
        }
        canvas.restoreToCount(save)
    }

    private fun drawPaper(canvas: Canvas) {
        val pagePaint=Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.WHITE }
        canvas.drawRect(0f,0f,width.toFloat(),height.toFloat(),pagePaint)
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
        paint.xfermode = if (stroke.brush in listOf(Brush.ERASER, Brush.ERASER_SOFT, Brush.ERASER_BLOCK)) PorterDuffXfermode(PorterDuff.Mode.CLEAR) else null
        if (stroke.brush == Brush.ERASER_SOFT) paint.maskFilter = BlurMaskFilter(stroke.width, BlurMaskFilter.Blur.NORMAL)
        if (stroke.brush == Brush.ERASER_BLOCK) { paint.strokeCap = Paint.Cap.SQUARE; paint.strokeJoin = Paint.Join.BEVEL }
        canvas.drawPath(stroke.path, paint)
        paint.xfermode = null; paint.maskFilter = null; paint.strokeCap = Paint.Cap.ROUND; paint.strokeJoin = Paint.Join.ROUND; paint.alpha = 255
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        scaleDetector.onTouchEvent(event)
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                pendingTwoFingerUndo = false; movedDuringGesture = false; scaling = false
                smoothX = event.x; smoothY = event.y
                val point = toDocument(event.x, event.y)
                selectedTextIndex = hitText(point.first,point.second)
                lastTextX=point.first;lastTextY=point.second
                lastX = point.first; lastY = point.second
                activePath = if(selectedTextIndex<0) Path().apply { moveTo(lastX, lastY) } else null
                invalidate(); return true
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                if (event.pointerCount == 2) {
                    pendingTwoFingerUndo = true
                    twoFingerMoved = false
                    twoFingerStart = event.eventTime
                    twoFingerX = (event.getX(0) + event.getX(1)) / 2f
                    twoFingerY = (event.getY(0) + event.getY(1)) / 2f
                    lastCentroidX = twoFingerX
                    lastCentroidY = twoFingerY
                    twoFingerStartDistance = kotlin.math.hypot(event.getX(0)-event.getX(1),event.getY(0)-event.getY(1))
                    activePath = null
                }
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                if (event.pointerCount >= 2) {
                    val cx = (event.getX(0) + event.getX(1)) / 2f
                    val cy = (event.getY(0) + event.getY(1)) / 2f
                    val span=kotlin.math.hypot(event.getX(0)-event.getX(1),event.getY(0)-event.getY(1))
                    val threshold=dp(28f)
                    if (abs(cx-twoFingerX) + abs(cy-twoFingerY) > threshold ||
                        abs(span-twoFingerStartDistance) > threshold || scaleDetector.isInProgress) {
                        twoFingerMoved = true
                        pendingTwoFingerUndo = false
                    }
                    if (selectedTextIndex<0) {
                        panX += cx - lastCentroidX
                        panY += cy - lastCentroidY
                    }
                    lastCentroidX = cx; lastCentroidY = cy
                    invalidate()
                    return true
                }
                if (selectedTextIndex in texts.indices) {
                    val point=toDocument(event.x,event.y)
                    val item=texts[selectedTextIndex]
                    item.x+=point.first-lastTextX;item.y+=point.second-lastTextY
                    lastTextX=point.first;lastTextY=point.second
                    invalidate();return true
                }
                if (activePath == null) return true
                smoothX += (event.x - smoothX) * .72f
                smoothY += (event.y - smoothY) * .72f
                val point = toDocument(smoothX, smoothY)
                val midX = (lastX + point.first) / 2f
                val midY = (lastY + point.second) / 2f
                activePath?.quadTo(lastX, lastY, midX, midY)
                lastX = point.first; lastY = point.second
                invalidate(); return true
            }
            MotionEvent.ACTION_POINTER_UP -> {
                // Decide only after the final finger is lifted.
                return true
            }
            MotionEvent.ACTION_UP -> {
                val wasTwoFingerTap = pendingTwoFingerUndo && !twoFingerMoved &&
                    event.eventTime - twoFingerStart < 500 && !scaleDetector.isInProgress && !scaling
                if (wasTwoFingerTap) {
                    undo()
                } else if (!pendingTwoFingerUndo && !scaling) {
                    activePath?.let { strokes += Stroke(it, activeColor, brushWidth, activeBrush); undoHistory.add("stroke" to strokes.lastIndex) }
                }
                activePath = null; pendingTwoFingerUndo = false; twoFingerMoved = false
                invalidate(); performClick(); return true
            }
            MotionEvent.ACTION_CANCEL -> { activePath = null; pendingTwoFingerUndo = false; invalidate(); return true }
        }
        return true
    }

    private fun dp(value:Float)=value*resources.displayMetrics.density

    private fun hitText(x:Float,y:Float):Int {
        val p=Paint(Paint.ANTI_ALIAS_FLAG)
        for(i in texts.indices.reversed()) {
            val item=texts[i];p.textSize=item.size;p.typeface=Typeface.create("sans-serif",item.fontStyle)
            val bounds=android.graphics.Rect();p.getTextBounds(item.value,0,item.value.length,bounds)
            if(x in (item.x-12f)..(item.x+p.measureText(item.value)+12f) && y in (item.y-bounds.height()-12f)..(item.y+12f)) return i
        }
        return -1
    }

    private fun toDocument(x: Float, y: Float): Pair<Float, Float> =
        Pair((x - panX - width / 2f) / scale + width / 2f,
             (y - panY - height / 2f) / scale + height / 2f)

    override fun performClick(): Boolean { super.performClick(); return true }

    fun exportBitmap(): Bitmap {
        check(width > 0 && height > 0) { "Drawing area is not ready" }
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        draw(Canvas(bitmap)); return bitmap
    }
}
