package com.tajarib.neonslider

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import android.view.View

class ScanEffectView(context: Context) : View(context) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private var progress = 0f
    private var animator: ValueAnimator? = null

    fun start() {
        visibility = VISIBLE
        animator?.cancel()
        animator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 1550L
            repeatCount = ValueAnimator.INFINITE
            addUpdateListener {
                progress = it.animatedValue as Float
                invalidate()
            }
            start()
        }
    }

    fun stop() {
        animator?.cancel()
        animator = null
        visibility = GONE
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (height <= 0 || width <= 0) return
        val y = progress * height
        paint.shader = LinearGradient(
            0f, y - 42f, 0f, y + 42f,
            intArrayOf(0x00F5A9CC, 0x99F5A9CC.toInt(), 0xCC83DED8.toInt(), 0x99F5A9CC.toInt(), 0x00F5A9CC),
            null, Shader.TileMode.CLAMP
        )
        canvas.drawRect(0f, y - 42f, width.toFloat(), y + 42f, paint)
        paint.shader = null
        paint.color = 0xCCFFFFFF.toInt()
        for (i in 0..6) {
            val x = ((i * 137 + 47) % width).toFloat()
            val sparkleY = y + ((i % 3) - 1) * 15f
            canvas.drawCircle(x, sparkleY, if (i % 2 == 0) 2.8f else 1.7f, paint)
        }
    }
}
