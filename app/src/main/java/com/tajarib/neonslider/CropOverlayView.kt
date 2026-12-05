package com.tajarib.neonslider

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.view.MotionEvent
import android.view.View
import kotlin.math.abs
import kotlin.math.min

class CropOverlayView(context: Context, private val imageWidth: Int, private val imageHeight: Int) : View(context) {
    private val crop = RectF(.08f,.08f,.92f,.92f)
    private val shade = Paint(Paint.ANTI_ALIAS_FLAG).apply { color=0x99000000.toInt() }
    private val border = Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.WHITE; style=Paint.Style.STROKE; strokeWidth=dp(2f) }
    private val handle = Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.WHITE; style=Paint.Style.FILL }
    private var mode=0
    private var downX=0f
    private var downY=0f
    private var start=RectF(crop)
    private var ratio=0f
    private fun dp(v:Float)=v*resources.displayMetrics.density

    private fun contentRect():RectF {
        val w=width.toFloat(); val h=height.toFloat()
        val fit=min(w/imageWidth.toFloat(),h/imageHeight.toFloat())
        val dw=imageWidth*fit; val dh=imageHeight*fit
        return RectF((w-dw)/2f,(h-dh)/2f,(w+dw)/2f,(h+dh)/2f)
    }

    fun setRatio(value:Float) {
        ratio=value
        val r=contentRect()
        if(value>0f) {
            var w=.82f; var h=w*r.width()/r.height()/value
            if(h>.82f){h=.82f;w=h*r.height()/r.width()*value}
            crop.set((1-w)/2,(1-h)/2,(1+w)/2,(1+h)/2)
        } else crop.set(.08f,.08f,.92f,.92f)
        invalidate()
    }

    fun pixelCrop():android.graphics.Rect {
        val r=contentRect()
        return android.graphics.Rect(
            ((crop.left*r.width()+r.left-r.left)/r.width()*imageWidth).toInt().coerceIn(0,imageWidth-1),
            ((crop.top*r.height()+r.top-r.top)/r.height()*imageHeight).toInt().coerceIn(0,imageHeight-1),
            ((crop.right*r.width())/r.width()*imageWidth).toInt().coerceIn(1,imageWidth),
            ((crop.bottom*r.height())/r.height()*imageHeight).toInt().coerceIn(1,imageHeight)
        ).let { it.right=it.right.coerceAtLeast(it.left+1); it.bottom=it.bottom.coerceAtLeast(it.top+1); it }
    }

    override fun onDraw(c:Canvas) {
        super.onDraw(c)
        val r=contentRect()
        val f=RectF(r.left+crop.left*r.width(),r.top+crop.top*r.height(),r.left+crop.right*r.width(),r.top+crop.bottom*r.height())
        c.drawRect(r.left,r.top,r.right,f.top,shade)
        c.drawRect(r.left,f.bottom,r.right,r.bottom,shade)
        c.drawRect(r.left,f.top,f.left,f.bottom,shade)
        c.drawRect(f.right,f.top,r.right,f.bottom,shade)
        c.drawRect(f,border)
        val thirdX=f.width()/3f; val thirdY=f.height()/3f
        for(i in 1..2){c.drawLine(f.left+thirdX*i,f.top,f.left+thirdX*i,f.bottom,border);c.drawLine(f.left,f.top+thirdY*i,f.right,f.top+thirdY*i,border)}
        val radius=dp(7f)
        listOf(f.left to f.top,f.right to f.top,f.left to f.bottom,f.right to f.bottom).forEach{c.drawCircle(it.first,it.second,radius,handle)}
    }

    override fun onTouchEvent(e:MotionEvent):Boolean {
        val r=contentRect()
        val x=((e.x-r.left)/r.width()).coerceIn(0f,1f)
        val y=((e.y-r.top)/r.height()).coerceIn(0f,1f)
        when(e.actionMasked){
            MotionEvent.ACTION_DOWN->{
                downX=x;downY=y;start=RectF(crop)
                val edge=.055f
                mode=when{
                    abs(x-crop.left)<edge&&abs(y-crop.top)<edge->1
                    abs(x-crop.right)<edge&&abs(y-crop.top)<edge->2
                    abs(x-crop.left)<edge&&abs(y-crop.bottom)<edge->3
                    abs(x-crop.right)<edge&&abs(y-crop.bottom)<edge->4
                    crop.contains(x,y)->5
                    else->0
                }
                return true
            }
            MotionEvent.ACTION_MOVE->{
                val dx=x-downX;val dy=y-downY
                when(mode){
                    1->{crop.left=(start.left+dx).coerceIn(0f,crop.right-.12f);crop.top=(start.top+dy).coerceIn(0f,crop.bottom-.12f)}
                    2->{crop.right=(start.right+dx).coerceIn(crop.left+.12f,1f);crop.top=(start.top+dy).coerceIn(0f,crop.bottom-.12f)}
                    3->{crop.left=(start.left+dx).coerceIn(0f,crop.right-.12f);crop.bottom=(start.bottom+dy).coerceIn(crop.top+.12f,1f)}
                    4->{crop.right=(start.right+dx).coerceIn(crop.left+.12f,1f);crop.bottom=(start.bottom+dy).coerceIn(crop.top+.12f,1f)}
                    5->{val w=start.width();val h=start.height();val l=(start.left+dx).coerceIn(0f,1f-w);val t=(start.top+dy).coerceIn(0f,1f-h);crop.set(l,t,l+w,t+h)}
                }
                invalidate();return true
            }
            MotionEvent.ACTION_UP,MotionEvent.ACTION_CANCEL->{performClick();return true}
        }
        return true
    }
    override fun performClick():Boolean {super.performClick();return true}
}