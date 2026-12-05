package com.tajarib.neonslider

import android.app.Activity
import android.app.AlertDialog
import android.app.Dialog
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.media.MediaMetadataRetriever
import android.media.MediaPlayer
import android.net.Uri
import android.os.Bundle
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.util.LruCache
import java.util.concurrent.Executors
import android.widget.*
import android.widget.MediaController
import android.graphics.Matrix
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import kotlin.math.max

class VaultActivity : Activity() {
    private var preview: File? = null
    private var video: VideoView? = null
    private var activeMediaPlayer: MediaPlayer? = null
    private var exportFile: File? = null
    private var reauthenticateOnReturn = false
    private var externalPickerInProgress = false
    private var showingPreview = false
    private val thumbnailExecutor=Executors.newSingleThreadExecutor()
    private val thumbnailCache=object:LruCache<String,Bitmap>(8*1024){ override fun sizeOf(key:String,value:Bitmap)=value.byteCount/1024 }
    private val entryDigest = byteArrayOf(0x11, 0x2d, 0x30, 0x7f, 0xe3.toByte(), 0xd6.toByte(), 0x2b, 0xb2.toByte(), 0x0a, 0x8a.toByte(), 0xd0.toByte(), 0xd8.toByte(), 0x61, 0x4f, 0x29, 0xb5.toByte(), 0x60, 0x67, 0xda.toByte(), 0x2e, 0x05, 0x29, 0xa8.toByte(), 0xc5.toByte(), 0xb5.toByte(), 0x0c, 0x41, 0xda.toByte(), 0x29, 0x8b.toByte(), 0xbf.toByte(), 0x01)
    private val questions = arrayOf("كم ناتج 7 × 8؟", "ما نصف العدد 90؟", "كم ضلعًا للمثلث؟", "ما ناتج 12 + 15؟", "كم يساوي 9 × 6؟", "ما العدد الذي يلي 99؟")
    private val answers = arrayOf("56", "45", "3", "27", "54", "100")
    private val dark get() = getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)
    private val page get() = if (dark) Color.BLACK else Color.rgb(255, 239, 247)
    private val card get() = if (dark) Color.rgb(17, 17, 21) else Color.WHITE
    private val ink get() = if (dark) Color.WHITE else Color.rgb(83, 55, 78)
    private val muted get() = if (dark) Color.rgb(190, 180, 194) else Color.rgb(145, 112, 137)
    private val pink get() = Color.rgb(255, 105, 177)

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) R.style.AppTheme_Dark else R.style.AppTheme_Light)
        super.onCreate(savedInstanceState)
        window.statusBarColor = page
        window.navigationBarColor = page
        window.decorView.systemUiVisibility = if (dark) 0 else View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        puzzle()
    }

    private fun rounded(color: Int, radius: Float = 24f, stroke: Int = 0) = GradientDrawable().apply {
        setColor(color); cornerRadius = radius * resources.displayMetrics.density
        if (stroke != 0) setStroke(dp(1), stroke)
    }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun text(value: String, size: Float, color: Int = ink, bold: Boolean = false) = TextView(this).apply {
        text = value; textSize = size; setTextColor(color); gravity = Gravity.CENTER
        typeface = android.graphics.Typeface.create("sans-serif-rounded", if (bold) 1 else 0)
    }
    private fun styledButton(value: String, action: () -> Unit): Button = Button(this).apply {
        text = value; isAllCaps = false; textSize = 13f; setTextColor(ink)
        background = rounded(if (dark) Color.rgb(35, 27, 37) else Color.rgb(255, 244, 249), 18f, if (dark) Color.rgb(90, 48, 75) else Color.rgb(247, 202, 224))
        setOnClickListener { action() }
    }

    // The visible screen never reveals or hints at the accepted phrase.
    private fun acceptsEntry(value: String): Boolean {
        val candidate = MessageDigest.getInstance("SHA-256").digest(value.trim().toByteArray(Charsets.UTF_8))
        return MessageDigest.isEqual(candidate, entryDigest)
    }

    private fun puzzle() {
        val index = (System.currentTimeMillis() % questions.size).toInt()
        val dialog = Dialog(this)
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER
            setPadding(dp(22), dp(20), dp(22), dp(18))
            background = rounded(card, 30f, if (dark) Color.rgb(100, 54, 83) else Color.rgb(246, 190, 220))
        }
        panel.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_fluffy_bunny)
            contentDescription="أرنب وردي لطيف"
            scaleType=ImageView.ScaleType.FIT_CENTER
        },LinearLayout.LayoutParams(dp(76),dp(76)))
        panel.addView(text("سؤال الأرنب", 21f, pink, true))
        panel.addView(text(questions[index], 18f, ink, true).apply { setPadding(0, dp(12), 0, dp(14)) })
        val input = EditText(this).apply {
            hint = "اكتبي الإجابة"; textSize = 16f; gravity = Gravity.CENTER
            setSingleLine(true); setTextColor(ink); setHintTextColor(muted)
            background = rounded(if (dark) Color.rgb(28, 25, 31) else Color.rgb(255, 249, 252), 17f, if (dark) Color.rgb(90, 55, 80) else Color.rgb(240, 195, 217))
            setPadding(dp(12), dp(11), dp(12), dp(11))
        }
        panel.addView(input, LinearLayout.LayoutParams(-1, dp(52)))
        val actions = LinearLayout(this).apply { gravity = Gravity.CENTER; orientation = LinearLayout.HORIZONTAL }
        val cancel = styledButton("إغلاق") { dialog.dismiss(); finish() }
        val send = styledButton("متابعة") {
            if (acceptsEntry(input.text.toString())) {
                dialog.dismiss(); screen()
            } else {
                Toast.makeText(this@VaultActivity, "إجابة المسألة: ${answers[index]} ✨", Toast.LENGTH_LONG).show()
                dialog.dismiss(); finish()
            }
        }
        actions.addView(cancel, LinearLayout.LayoutParams(0, dp(48), 1f).apply { marginEnd = dp(6) })
        actions.addView(send, LinearLayout.LayoutParams(0, dp(48), 1f).apply { marginStart = dp(6) })
        panel.addView(actions, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(16) })
        dialog.setContentView(panel)
        dialog.window?.apply {
            setBackgroundDrawableResource(android.R.color.transparent)
            setLayout((resources.displayMetrics.widthPixels * .88f).toInt(), WindowManager.LayoutParams.WRAP_CONTENT)
            addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            attributes = attributes.apply { dimAmount = .72f }
        }
        dialog.setCancelable(true)
        dialog.setOnCancelListener { finish() }
        dialog.show()
        dialog.window?.setLayout((resources.displayMetrics.widthPixels * .88f).toInt(), WindowManager.LayoutParams.WRAP_CONTENT)
    }

    private fun screen() {
        showingPreview = false
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(14), dp(12), dp(14), dp(14))
            setBackgroundColor(page)
        }
        root.addView(text("🐰  ملفاتي", 23f, ink, true).apply { setPadding(0, dp(5), 0, dp(14)) })
        root.addView(styledButton("＋  إضافة صورة أو فيديو") { chooseMedia() })
        val files = PrivateVault.directory(this).listFiles()?.filter { it.isFile && it.extension == "locked" }.orEmpty().sortedByDescending { it.name }
        if (files.isEmpty()) {
            root.addView(text("لا توجد عناصر هنا بعد 💗", 15f, muted).apply { setPadding(0, dp(35), 0, 0) })
        } else {
            val scroll = ScrollView(this)
            val grid = android.widget.GridLayout(this).apply { columnCount = 2; useDefaultMargins = false }
            files.forEach { file -> grid.addView(mediaCard(file)) }
            scroll.addView(grid)
            root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f).apply { topMargin = dp(12) })
        }
        root.addView(styledButton("قفل") { lock(); finish() }.apply { setTextColor(pink) }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(10) })
        setContentView(root)
    }

    private fun mediaCard(file: File): View {
        val name = file.name.substringAfter("_").removeSuffix(".locked")
        val tile = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER
            background = rounded(card, 22f, if (dark) Color.rgb(55, 39, 54) else Color.rgb(244, 207, 225))
            setPadding(dp(8), dp(8), dp(8), dp(8))
            isClickable = true; isFocusable = true
            setOnClickListener { showFile(file) }
        }
        val thumb = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            background = rounded(if (dark) Color.rgb(28, 25, 31) else Color.rgb(255, 245, 250), 17f)
            setBackgroundColor(if (dark) Color.rgb(28,25,31) else Color.rgb(255,245,250))
            tag = file.absolutePath
        }
        val cached=thumbnailCache.get(file.absolutePath)
        if(cached!=null) thumb.setImageBitmap(cached) else thumbnailExecutor.execute {
            val bitmap=makeThumbnail(file,name)
            if(bitmap!=null) thumbnailCache.put(file.absolutePath,bitmap)
            runOnUiThread { if(thumb.tag==file.absolutePath && bitmap!=null) thumb.setImageBitmap(bitmap) }
        }
        tile.addView(thumb, LinearLayout.LayoutParams(-1, dp(118)))
        val isVideo = name.substringAfterLast('.', "").lowercase() in listOf("mp4", "mkv", "webm", "3gp", "mov")
        tile.addView(text((if (isVideo) "▶  " else "♡  ") + name.take(22), 12f, ink, true).apply {
            maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END
            setPadding(0, dp(7), 0, dp(4))
        })
        val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        actions.addView(styledButton("إخراج") { requestExport(file, name) }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(4) })
        actions.addView(styledButton("حذف") {
            AlertDialog.Builder(this@VaultActivity, if(dark) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف هذا العنصر نهائيًا؟")
                .setNegativeButton("إلغاء", null).setPositiveButton("حذف") { _, _ ->
                    PrivateVault.remove(file); screen()
                }.show()
        }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginStart = dp(4) })
        tile.addView(actions)
        return tile.apply {
            layoutParams = android.widget.GridLayout.LayoutParams().apply {
                width = 0; height = dp(210)
                columnSpec = android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f)
                setMargins(dp(4), dp(4), dp(4), dp(7))
            }
        }
    }

    private fun makeThumbnail(file: File, name: String): Bitmap? {
        val temp = File(cacheDir, "vault_thumb_${System.nanoTime()}")
        return try {
            PrivateVault.decrypt(file, temp)
            val ext = name.substringAfterLast('.', "").lowercase()
            if (ext in listOf("mp4", "mkv", "webm", "3gp", "mov")) {
                val retriever = MediaMetadataRetriever()
                try { retriever.setDataSource(temp.absolutePath); retriever.getFrameAtTime(1_000_000) }
                finally { retriever.release() }
            } else {
                val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                BitmapFactory.decodeFile(temp.absolutePath,bounds)
                var sample=1
                while (bounds.outWidth/sample>480 || bounds.outHeight/sample>480) sample*=2
                BitmapFactory.decodeFile(temp.absolutePath,BitmapFactory.Options().apply { inSampleSize=sample })
            }
        } catch (_: Exception) { null }
        finally { temp.delete() }
    }

    private fun chooseMedia() {
        externalPickerInProgress = true
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE); type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("image/*", "video/*"))
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
        startActivityForResult(intent, 70)
    }

    private fun showFile(file: File) {
        val name = file.name.substringAfter("_").removeSuffix(".locked")
        showingPreview = true
        val loading = LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER; setBackgroundColor(Color.BLACK)
            addView(ProgressBar(this@VaultActivity))
            addView(TextView(this@VaultActivity).apply { text="جارٍ فتح الملف…"; setTextColor(Color.WHITE); setPadding(dp(8),dp(12),dp(8),0) })
        }
        setContentView(loading)
        Thread {
            val temp=File(cacheDir,"vault_preview_"+System.currentTimeMillis()+"_"+name)
            val result=runCatching { PrivateVault.decrypt(file,temp); temp }
            runOnUiThread {
                result.onSuccess { ready -> renderFilePreview(file,name,ready) }
                    .onFailure { showingPreview=false; Toast.makeText(this,"تعذّر فتح الملف",Toast.LENGTH_LONG).show(); screen() }
            }
        }.start()
    }

    private fun renderFilePreview(file: File, name: String, temp: File) {
        runCatching {
            preview?.delete(); preview = temp
            val mime = contentMime(name)
            val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Color.BLACK) }
            val previewActions=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
            previewActions.addView(Button(this).apply {
                text = "‹ رجوع"; isAllCaps = false
                setOnClickListener { returnToGrid() }
            },LinearLayout.LayoutParams(0,dp(46),1f))
            previewActions.addView(Button(this).apply {
                text = "⤢ تدوير الشاشة"; isAllCaps = false
                setOnClickListener {
                    requestedOrientation = if(resources.configuration.orientation==Configuration.ORIENTATION_LANDSCAPE)
                        ActivityInfo.SCREEN_ORIENTATION_PORTRAIT else ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
                }
            },LinearLayout.LayoutParams(0,dp(46),1f))
            root.addView(previewActions)
            if (mime.startsWith("video/")) {
                val player=VideoView(this); video=player
                root.addView(player,LinearLayout.LayoutParams(-1,0,1f))
                val controller=MediaController(this).apply { setAnchorView(player) }
                player.setMediaController(controller)
                val speed=Button(this).apply {
                    text="السرعة 1.0×"; isAllCaps=false
                    setOnClickListener {
                        val values=floatArrayOf(.5f,.75f,1f,1.25f,1.5f,2f)
                        val labels=arrayOf("0.5×","0.75×","1.0×","1.25×","1.5×","2.0×")
                        AlertDialog.Builder(this@VaultActivity, if(dark) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("سرعة التشغيل").setItems(labels){_,which->
                            if(android.os.Build.VERSION.SDK_INT>=23) runCatching { activeMediaPlayer?.let { media -> media.setPlaybackParams(media.playbackParams.setSpeed(values[which])) } }
                            text="السرعة "+labels[which]
                        }.show()
                    }
                }
                root.addView(speed,LinearLayout.LayoutParams(-1,dp(46)))
                player.setOnPreparedListener { media ->
                    activeMediaPlayer=media
                    media.isLooping=false
                    player.start()
                    controller.show(3500)
                }
                player.setVideoPath(temp.absolutePath)
            } else {
                val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                BitmapFactory.decodeFile(temp.absolutePath,bounds)
                var sample=1
                while(bounds.outWidth/sample>3200 || bounds.outHeight/sample>3200) sample*=2
                val bitmap = BitmapFactory.decodeFile(temp.absolutePath,BitmapFactory.Options().apply { inSampleSize=sample }) ?: error("Image decode failed")
                var shown = bitmap
                val image = ImageView(this).apply {
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    setImageBitmap(shown)
                    isClickable = true
                }
                val matrix=Matrix()
                var baseScale=1f
                var previousX=0f;var previousY=0f;var previousSpan=0f
                image.scaleType=ImageView.ScaleType.MATRIX
                image.post {
                    baseScale=minOf(image.width.toFloat()/shown.width,image.height.toFloat()/shown.height)
                    matrix.setScale(baseScale,baseScale)
                    matrix.postTranslate((image.width-shown.width*baseScale)/2f,(image.height-shown.height*baseScale)/2f)
                    image.imageMatrix=matrix
                }
                val detector=android.view.ScaleGestureDetector(this,object:android.view.ScaleGestureDetector.SimpleOnScaleGestureListener(){
                    override fun onScale(d:android.view.ScaleGestureDetector):Boolean{
                        val values=FloatArray(9);matrix.getValues(values)
                        val current=values[Matrix.MSCALE_X].coerceAtLeast(baseScale)
                        val factor=(current*d.scaleFactor).coerceIn(baseScale,baseScale*8f)/current
                        matrix.postScale(factor,factor,d.focusX,d.focusY)
                        image.imageMatrix=matrix;return true
                    }
                })
                image.setOnTouchListener { v,event ->
                    detector.onTouchEvent(event)
                    when(event.actionMasked){
                        android.view.MotionEvent.ACTION_DOWN->{previousX=event.x;previousY=event.y;previousSpan=0f}
                        android.view.MotionEvent.ACTION_POINTER_DOWN->{previousX=(event.getX(0)+event.getX(1))/2f;previousY=(event.getY(0)+event.getY(1))/2f}
                        android.view.MotionEvent.ACTION_MOVE->{
                            if(event.pointerCount>=2){
                                val cx=(event.getX(0)+event.getX(1))/2f;val cy=(event.getY(0)+event.getY(1))/2f
                                val span=kotlin.math.hypot(event.getX(0)-event.getX(1),event.getY(0)-event.getY(1))
                                if(previousSpan>0f){matrix.postTranslate(cx-previousX,cy-previousY);image.imageMatrix=matrix}
                                previousX=cx;previousY=cy;previousSpan=span
                            }else if(event.pointerCount==1){
                                val values=FloatArray(9);matrix.getValues(values)
                                if(values[Matrix.MSCALE_X]>baseScale*1.01f){matrix.postTranslate(event.x-previousX,event.y-previousY);image.imageMatrix=matrix}
                                previousX=event.x;previousY=event.y
                            }
                        }
                        android.view.MotionEvent.ACTION_POINTER_UP->{previousSpan=0f}
                        android.view.MotionEvent.ACTION_UP->{v.performClick()}
                    };true
                }
                root.addView(image, LinearLayout.LayoutParams(-1, 0, 1f))
                fun resetGalleryMatrix() {
                    image.scaleType=ImageView.ScaleType.MATRIX
                    image.post {
                        baseScale=minOf(image.width.toFloat()/shown.width,image.height.toFloat()/shown.height)
                        matrix.setScale(baseScale,baseScale)
                        matrix.postTranslate((image.width-shown.width*baseScale)/2f,(image.height-shown.height*baseScale)/2f)
                        image.imageMatrix=matrix
                    }
                }
                val tools = LinearLayout(this).apply { gravity=Gravity.CENTER; orientation=LinearLayout.HORIZONTAL }
                tools.addView(Button(this).apply { text="تدوير ↻"; setOnClickListener {
                    val transformed=Bitmap.createBitmap(shown,0,0,shown.width,shown.height,Matrix().apply { postRotate(90f) },true)
                    if(shown!==bitmap) shown.recycle()
                    shown=transformed;image.setImageBitmap(shown);resetGalleryMatrix()
                } })
                tools.addView(Button(this).apply { text="قص"; setOnClickListener { showCropEditor(shown) { cropped ->
                    if(shown!==bitmap) shown.recycle()
                    shown=cropped;image.setImageBitmap(shown);resetGalleryMatrix()
                } } })
                tools.addView(Button(this).apply { text="حفظ التعديل"; setOnClickListener {
                    runCatching {
                        val transformed=if (image.rotation % 360f != 0f) Bitmap.createBitmap(shown,0,0,shown.width,shown.height,android.graphics.Matrix().apply { postRotate(image.rotation) },true) else shown
                        val out=File(cacheDir,"vault_edited_"+System.currentTimeMillis()+".jpg")
                        FileOutputStream(out).use { transformed.compress(Bitmap.CompressFormat.JPEG,94,it) }
                        PrivateVault.encrypt(this@VaultActivity,out.inputStream(),name.substringBeforeLast('.', "image")+"_edited.jpg")
                        out.delete()
                        if (transformed !== shown) transformed.recycle()
                        Toast.makeText(this@VaultActivity,"حُفظت نسخة معدلة داخل الخزنة.",Toast.LENGTH_SHORT).show()
                    }.onFailure { Toast.makeText(this@VaultActivity,"تعذّر حفظ التعديل.",Toast.LENGTH_SHORT).show() }
                } })
                root.addView(tools)
            }
            showingPreview = true
            setContentView(root)
        }.onFailure { Toast.makeText(this, "تعذّر فتح الملف", Toast.LENGTH_LONG).show(); returnToGrid() }
    }

    private fun showCropEditor(source: Bitmap, onApply: (Bitmap) -> Unit) {
        val dialog=Dialog(this)
        val root=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL
            setPadding(dp(12),dp(12),dp(12),dp(12))
            setBackgroundColor(if(dark) Color.rgb(15,14,18) else Color.rgb(255,245,250))
        }
        root.addView(text("قص الصورة",19f,ink,true))
        val stage=FrameLayout(this)
        val image=ImageView(this).apply { setImageBitmap(source);scaleType=ImageView.ScaleType.FIT_CENTER }
        stage.addView(image,FrameLayout.LayoutParams(-1,-1))
        val crop=CropOverlayView(this,source.width,source.height)
        stage.addView(crop,FrameLayout.LayoutParams(-1,-1))
        root.addView(stage,LinearLayout.LayoutParams(-1,0,1f).apply { topMargin=dp(10);bottomMargin=dp(10) })
        val ratios=LinearLayout(this).apply { gravity=Gravity.CENTER;orientation=LinearLayout.HORIZONTAL }
        listOf("حر","1:1","4:3","16:9").forEachIndexed { index,label ->
            ratios.addView(styledButton(label) { crop.setRatio(when(index){1->1f;2->4f/3f;3->16f/9f;else->0f}) },
                LinearLayout.LayoutParams(0,dp(42),1f).apply { setMargins(dp(2),0,dp(2),0) })
        }
        root.addView(ratios)
        val actions=LinearLayout(this).apply { gravity=Gravity.CENTER;orientation=LinearLayout.HORIZONTAL }
        actions.addView(styledButton("إلغاء") { dialog.dismiss() },LinearLayout.LayoutParams(0,dp(48),1f))
        actions.addView(styledButton("اعتماد القص") {
            runCatching {
                val rect=crop.pixelCrop()
                val result=Bitmap.createBitmap(source,rect.left,rect.top,rect.width(),rect.height())
                onApply(result);dialog.dismiss()
            }.onFailure { Toast.makeText(this,"تعذّر قص الصورة.",Toast.LENGTH_SHORT).show() }
        },LinearLayout.LayoutParams(0,dp(48),1f))
        root.addView(actions)
        dialog.setContentView(root)
        dialog.setCancelable(true)
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dialog.show()
        dialog.window?.setLayout((resources.displayMetrics.widthPixels*.96f).toInt(),(resources.displayMetrics.heightPixels*.88f).toInt())
    }

    private fun formatTime(ms: Int): String {
        val total=(ms/1000).coerceAtLeast(0)
        return "%02d:%02d".format(total/60,total%60)
    }

    private fun returnToGrid() {
        stopPreview()
        screen()
    }

    private fun stopPreview() {
        runCatching { video?.stopPlayback() }; video = null; activeMediaPlayer=null
        preview?.delete(); preview = null
        showingPreview = false
    }

    private fun contentMime(name: String): String =
        android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase()) ?: ""

    private fun requestExport(file: File, name: String) {
        exportFile = file
        externalPickerInProgress = true
        startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE); type = contentMime(name).ifBlank { "*/*" }
            putExtra(Intent.EXTRA_TITLE, name)
        }, 71)
    }

    @Deprecated("Legacy result API retained for compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        externalPickerInProgress = false
        if (resultCode != RESULT_OK) { if (!isFinishing) screen(); return }
        val uri = data?.data ?: return
        if (requestCode != 70 && requestCode != 71) return
        val progress = Dialog(this)
        val panel = LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER; setPadding(dp(24),dp(20),dp(24),dp(20))
            background=rounded(card,24f)
            addView(ProgressBar(this@VaultActivity))
            addView(text(if(requestCode==70) "جارٍ تشفير الملف ونقله…" else "جارٍ تجهيز النسخة…",14f).apply { setPadding(0,dp(12),0,0) })
        }
        progress.setContentView(panel)
        progress.setCancelable(false)
        progress.show()
        progress.window?.setBackgroundDrawableResource(android.R.color.transparent)
        progress.window?.setLayout((resources.displayMetrics.widthPixels*.82f).toInt(),WindowManager.LayoutParams.WRAP_CONTENT)
        Thread {
            val result = runCatching {
                if (requestCode == 70) {
                    val name = displayName(uri) ?: ("media_" + System.currentTimeMillis())
                    val input = contentResolver.openInputStream(uri) ?: error("Cannot read selected item")
                    PrivateVault.encrypt(this, input, name)
                    removeOriginal(uri)
                } else {
                    val file = exportFile ?: error("No export file selected")
                    val name = file.name.substringAfter("_").removeSuffix(".locked")
                    val temp = File(cacheDir, "vault_export_" + System.currentTimeMillis())
                    PrivateVault.decrypt(file, temp)
                    contentResolver.openOutputStream(uri)?.use { out -> temp.inputStream().use { it.copyTo(out) } } ?: error("Cannot export")
                    temp.delete()
                    exportFile = null
                    true
                }
            }
            runOnUiThread {
                progress.dismiss()
                result.onSuccess { removed ->
                    val message = if(requestCode==70) {
                        if(removed) "تم تشفير الملف ونقله، وحُذف الأصل." else "حُفظت نسخة مشفّرة، لكن تعذّر حذف الأصل من موقعه."
                    } else "تم إخراج نسخة إلى المكان المحدد."
                    Toast.makeText(this,message,Toast.LENGTH_LONG).show()
                    screen()
                }.onFailure {
                    Toast.makeText(this,"تعذّر إكمال العملية.",Toast.LENGTH_LONG).show()
                    screen()
                }
            }
        }.start()
    }

    private fun removeOriginal(uri: Uri): Boolean {
        return try {
            if (DocumentsContract.isDocumentUri(this, uri)) DocumentsContract.deleteDocument(contentResolver, uri)
            else contentResolver.delete(uri, null, null) > 0
        } catch (_: SecurityException) { false }
        catch (_: Exception) { false }
    }

    private fun displayName(uri: Uri): String? {
        var name: String? = null
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) name = c.getString(0)
        }
        return name
    }

    private fun lock() { stopPreview() }

    override fun onBackPressed() {
        if (showingPreview) returnToGrid() else { lock(); finish() }
    }

    override fun onStop() {
        // Rotation is a configuration change, not leaving the authenticated vault.
        if (!externalPickerInProgress && !isChangingConfigurations) {
            lock()
            reauthenticateOnReturn = !isFinishing
        }
        super.onStop()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        video?.post { video?.requestLayout(); video?.invalidate() }
    }

    override fun onRestart() {
        super.onRestart()
        if (reauthenticateOnReturn) { reauthenticateOnReturn = false; puzzle() }
    }

    override fun onDestroy() { lock(); thumbnailExecutor.shutdownNow(); thumbnailCache.evictAll(); super.onDestroy() }
}
