package com.tajarib.neonslider

import android.app.Activity
import android.app.AlertDialog
import android.app.DatePickerDialog
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Bitmap
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import android.graphics.Color
import android.graphics.Path
import android.graphics.Paint
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.widget.Spinner
import android.widget.ArrayAdapter
import android.widget.TimePicker
import androidx.core.content.FileProvider
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.workDataOf
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import com.tajarib.neonslider.data.StudyDatabase
import com.tajarib.neonslider.data.StudyDocument
import com.tajarib.neonslider.worker.TrashCleanupWorker
import com.tajarib.neonslider.worker.TaskReminderWorker
import com.tajarib.neonslider.data.StudyNote
import com.tajarib.neonslider.data.StudyFlashcard
import com.tajarib.neonslider.data.TimetableEntry
import com.tajarib.neonslider.ocr.LocalOcr
import java.io.File
import java.io.FileOutputStream
import java.text.DateFormat
import java.util.Calendar
import java.util.concurrent.TimeUnit

class MainActivity : Activity() {
    private var bg = Color.rgb(255, 232, 242)
    private var ink = Color.rgb(91, 67, 91)
    private var muted = Color.rgb(145, 119, 143)
    private var atHome = false
    private var currentScreenTitle = "home"
    private var activeImageFrame: FrameLayout? = null
    private var translationRequest = 0
    private val cardColor get() = if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) Color.rgb(15, 15, 18) else Color.WHITE
    private fun applyPalette() {
        val dark = getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)
        bg = if (dark) Color.BLACK else Color.rgb(255, 232, 242)
        ink = if (dark) Color.WHITE else Color.rgb(91, 67, 91)
        muted = if (dark) Color.rgb(178, 168, 180) else Color.rgb(145, 119, 143)
    }
    private lateinit var db: StudyDatabase
    private var cameraFile: File? = null
    private var pdfDescriptor: ParcelFileDescriptor? = null
    private var pdfRenderer: PdfRenderer? = null
    private var pdfPageImage: ImageView? = null
    private var pdfPageCounter: TextView? = null
    private var pdfPageBitmap: Bitmap? = null
    private var pdfPageIndex = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) R.style.AppTheme_Dark else R.style.AppTheme_Light)
        super.onCreate(savedInstanceState)
        applyPalette()
        db = StudyDatabase(this)
        val cleanup = PeriodicWorkRequestBuilder<TrashCleanupWorker>(1, TimeUnit.HOURS).build()
        WorkManager.getInstance(this).enqueueUniquePeriodicWork(
            TrashCleanupWorker.UNIQUE_NAME, ExistingPeriodicWorkPolicy.KEEP, cleanup
        )
        window.statusBarColor = bg
        window.navigationBarColor = bg
        window.decorView.systemUiVisibility = if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) 0 else View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        createReminderChannel()
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 71)
        }
        home()
    }

    override fun onDestroy() { closePdf(); if (::db.isInitialized) db.close(); super.onDestroy() }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun shape(color: Int, radius: Int = 22) = android.graphics.drawable.GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
        setStroke(dp(1), if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) Color.rgb(75, 42, 65) else Color.rgb(245, 202, 223))
    }
    private fun label(value: String, size: Float, color: Int = ink, bold: Boolean = false) = TextView(this).apply {
        text = value; textSize = size; setTextColor(color)
        typeface = Typeface.create("sans-serif-rounded", if (bold) Typeface.BOLD else Typeface.NORMAL)
        gravity = Gravity.CENTER_VERTICAL
    }
    private fun button(value: String, action: () -> Unit): View {
        val icon = when {
            value.contains("تصوير") -> R.drawable.ic_fluffy_camera
            value.contains("صورة") -> R.drawable.ic_fluffy_gallery
            value.contains("مكتبتي") || value.contains("مكتبة") -> R.drawable.ic_fluffy_book
            value.contains("واجباتي") || value.contains("التقويم") || value.contains("مواعيدي") || value.contains("جدولي") || value.contains("حصة") -> R.drawable.ic_fluffy_calendar
            value.contains("ملاحظاتي") || value.contains("ملاحظة") -> R.drawable.ic_fluffy_note
            value.contains("بطاقات") || value.contains("بطاقة") -> R.drawable.ic_fluffy_cards
            value.contains("سلة") || value.contains("حذف") -> R.drawable.ic_fluffy_trash
            value.contains("ترجمة") -> R.drawable.ic_fluffy_translate
            value.contains("الرسم") -> R.drawable.ic_fluffy_draw
            else -> 0
        }
        val caption = if (value.contains("  ")) value.substringAfter("  ") else value
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            background = shape(cardColor, 20)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            elevation = dp(3).toFloat()
            if (icon != 0) {
                addView(ImageView(this@MainActivity).apply {
                    setImageResource(icon)
                    scaleType = ImageView.ScaleType.FIT_CENTER
                }, LinearLayout.LayoutParams(dp(34), dp(34)).apply { marginEnd = dp(9) })
            }
            addView(label(caption, 14f, ink, true))
            isClickable = true
            isFocusable = true
            setOnClickListener { action() }
            setOnTouchListener { view, event ->
                when (event.actionMasked) {
                    android.view.MotionEvent.ACTION_DOWN -> view.animate().scaleX(.97f).scaleY(.97f).setDuration(65).start()
                    android.view.MotionEvent.ACTION_UP, android.view.MotionEvent.ACTION_CANCEL -> view.animate().scaleX(1f).scaleY(1f).setDuration(90).start()
                }
                false
            }
        }
    }
    private fun spaced(view: View, top: Int): View {
        view.layoutParams = LinearLayout.LayoutParams(-1, -2).apply { setMargins(0, dp(top), 0, 0) }
        return view
    }
    private fun screen(title: String): Pair<LinearLayout, LinearLayout> {
        atHome = false
        currentScreenTitle = title
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(bg) }
        val scroll = ScrollView(this)
        val content = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(18), dp(17), dp(18), dp(28)) }
        val headerIcon=when {
            title.contains("مكتبتي") -> R.drawable.ic_fluffy_gallery
            title.contains("واجباتي") -> R.drawable.ic_fluffy_calendar
            title.contains("ملاحظاتي") -> R.drawable.ic_fluffy_note
            title.contains("بطاقات") -> R.drawable.ic_fluffy_cards
            title.contains("التقويم") -> R.drawable.ic_fluffy_calendar
            title.contains("جدولي") -> R.drawable.ic_fluffy_book
            title.contains("الرسم") -> R.drawable.ic_fluffy_draw
            title.contains("سلة") -> R.drawable.ic_fluffy_trash
            else -> 0
        }
        if(headerIcon!=0) {
            val header=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER_VERTICAL;setPadding(0,0,0,dp(12)) }
            header.addView(ImageView(this).apply { setImageResource(headerIcon);scaleType=ImageView.ScaleType.FIT_CENTER },LinearLayout.LayoutParams(dp(48),dp(48)))
            header.addView(label(title,22f,ink,true).apply { setPadding(dp(10),0,0,0) })
            content.addView(header)
        } else content.addView(label(title, 24f, ink, true).apply { setPadding(0, 0, 0, dp(12)) })
        scroll.addView(content); root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        val recycleRow = LinearLayout(this).apply { gravity = Gravity.END; setPadding(dp(10), dp(3), dp(14), dp(5)) }
        val recycle = TextView(this).apply {
            text = "♻"; textSize = 21f; gravity=Gravity.CENTER; setTextColor(ink)
            background=shape(cardColor,22); contentDescription = "سلة المحذوفات · اضغطي مطولًا ثلاث ثوانٍ"
            val open = Runnable { trash() }
            setOnTouchListener { v, event ->
                when (event.action) {
                    android.view.MotionEvent.ACTION_DOWN -> { v.postDelayed(open, 3000); true }
                    android.view.MotionEvent.ACTION_UP, android.view.MotionEvent.ACTION_CANCEL -> { v.removeCallbacks(open); true }
                    else -> true
                }
            }
        }
        recycleRow.addView(recycle, LinearLayout.LayoutParams(dp(48), dp(42)))
        root.addView(recycleRow)
        return root to content
    }

    private fun darkMode() = getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)

    private fun home() {
        val (root, c) = screen("صباح الورد 🌷")
        val appearance = getSharedPreferences("appearance", MODE_PRIVATE)
        val themeButton = TextView(this).apply {
            text=if(appearance.getBoolean("dark",false)) "☀" else "☾"
            textSize=22f; gravity=Gravity.CENTER; setTextColor(if(appearance.getBoolean("dark",false)) ink else Color.rgb(75,180,174))
            background=shape(cardColor,22); contentDescription="تبديل الوضع النهاري والليلي"
            setOnClickListener {
                appearance.edit().putBoolean("dark",!appearance.getBoolean("dark",false)).apply()
                recreate()
            }
        }
        val themeRow=LinearLayout(this).apply { gravity=Gravity.END }
        themeRow.addView(themeButton,LinearLayout.LayoutParams(dp(52),dp(44)))
        c.addView(themeRow,0)
        c.addView(label("أنا هنا لأرتّب يومك وأساعدك ✨", 15f, muted))
        val welcome = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; background = shape(cardColor, 25)
            setPadding(dp(16), dp(15), dp(16), dp(15))
        }
        val mascotRow=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER_VERTICAL }
        mascotRow.addView(label("رفيقتك الدراسية",19f,ink,true),LinearLayout.LayoutParams(0,-2,1f))
        mascotRow.addView(ImageView(this).apply { setImageResource(R.drawable.ic_fluffy_bunny);contentDescription="أرنب وردي كيوت" },LinearLayout.LayoutParams(dp(48),dp(48)))
        mascotRow.addView(ImageView(this).apply { setImageResource(R.drawable.ic_fluffy_cat);contentDescription="قطة كيوت" },LinearLayout.LayoutParams(dp(48),dp(48)))
        welcome.addView(mascotRow)
        welcome.addView(label("صورك وواجباتك محفوظة على هذا الهاتف.", 13f, muted).apply { setPadding(0, dp(7), 0, 0) })
        val bunny = label("🐰", 24f, ink, true).apply {
            gravity = Gravity.CENTER
            background = shape(cardColor, 28)
            setPadding(dp(8), dp(4), dp(8), dp(4))
            contentDescription = "الأرنب"
            setOnLongClickListener {
                startActivity(Intent(this@MainActivity, VaultActivity::class.java))
                true
            }
        }
        welcome.addView(bunny, LinearLayout.LayoutParams(dp(52), dp(46)).apply { gravity = Gravity.END; topMargin = dp(8) })
        c.addView(spaced(welcome, 14))
        c.addView(spaced(button("📸  تصوير ورقة") { camera() }, 18))
        c.addView(spaced(button("🖼️  اختيار صورة من الهاتف") { gallery() }, 9))
        c.addView(spaced(button("📄  اختيار ملف PDF") { pickPdf() }, 9))
        c.addView(spaced(label("مساحتي الدراسية", 20f, ink, true), 22))
        val menu=android.widget.GridLayout(this).apply { columnCount=2; useDefaultMargins=true }
        val destinations=listOf(
            Triple(R.drawable.ic_fluffy_gallery,"مكتبتي · الصور المحفوظة") { library() },
            Triple(R.drawable.ic_fluffy_calendar,"واجباتي ومواعيدي") { tasks() },
            Triple(R.drawable.ic_fluffy_note,"ملاحظاتي") { notes() },
            Triple(R.drawable.ic_fluffy_cards,"بطاقات المراجعة") { flashcards() },
            Triple(R.drawable.ic_fluffy_calendar,"التقويم والاختبارات") { calendar() },
            Triple(R.drawable.ic_fluffy_book,"جدولي الدراسي") { timetable() },
            Triple(R.drawable.ic_fluffy_draw,"مساحة الرسم") { drawing() },
            Triple(R.drawable.ic_fluffy_gallery,"ذكريات") { memories() }
        )
        val homePrefs=getSharedPreferences("home_tiles",MODE_PRIVATE)
        val hidden=homePrefs.getStringSet("hidden",emptySet()).orEmpty()
        destinations.filter { it.second !in hidden }.forEach { (icon,title,action) ->
            val tile=LinearLayout(this).apply {
                tag=title
                orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER
                background=android.graphics.drawable.GradientDrawable().apply {
                    setColor(cardColor); cornerRadius=dp(25).toFloat()
                    setStroke(dp(1),if(darkMode()) Color.rgb(84,65,90) else Color.rgb(123,210,202))
                }
                elevation=dp(4).toFloat(); setPadding(dp(10),dp(12),dp(10),dp(10))
                isClickable=true; isFocusable=true; setOnClickListener { action() }
                setOnLongClickListener {
                    homePrefs.edit().putStringSet("hidden",homePrefs.getStringSet("hidden",emptySet()).orEmpty()+title).apply()
                    home(); true
                }
                setOnTouchListener { v,e ->
                    if(e.actionMasked==android.view.MotionEvent.ACTION_DOWN) v.animate().scaleX(.96f).scaleY(.96f).setDuration(75).start()
                    if(e.actionMasked==android.view.MotionEvent.ACTION_UP || e.actionMasked==android.view.MotionEvent.ACTION_CANCEL) v.animate().scaleX(1f).scaleY(1f).setDuration(110).start()
                    false
                }
            }
            val iconFrame=FrameLayout(this).apply {
                background=android.graphics.drawable.GradientDrawable().apply {
                    setColor(if(darkMode()) Color.rgb(36,27,39) else Color.rgb(231,249,247))
                    cornerRadius=dp(22).toFloat()
                }
                elevation=dp(2).toFloat()
                addView(ImageView(this@MainActivity).apply {
                    setImageResource(icon); scaleType=ImageView.ScaleType.FIT_CENTER
                    setPadding(dp(9),dp(9),dp(9),dp(9))
                },FrameLayout.LayoutParams(dp(62),dp(62),Gravity.CENTER))
            }
            tile.addView(iconFrame,LinearLayout.LayoutParams(dp(78),dp(78)).apply { gravity=Gravity.CENTER })
            tile.addView(label(title,13f,ink,true).apply { gravity=Gravity.CENTER; setPadding(0,dp(10),0,0); maxLines=2; textAlignment=View.TEXT_ALIGNMENT_CENTER })
            menu.addView(tile,android.widget.GridLayout.LayoutParams().apply {
                width=0; height=dp(132); columnSpec=android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED,1f)
                setMargins(dp(5),dp(5),dp(5),dp(5))
            })
        }
        val search=EditText(this).apply {
            hint="ابحثي في هذه الشبكة…"; setSingleLine(true); textSize=14f
            setPadding(dp(16),dp(10),dp(16),dp(10)); background=shape(cardColor,22)
            addTextChangedListener(object:android.text.TextWatcher {
                override fun beforeTextChanged(s:CharSequence?,start:Int,count:Int,after:Int) {}
                override fun onTextChanged(s:CharSequence?,start:Int,before:Int,count:Int) {
                    val query=s?.toString()?.trim().orEmpty()
                    for(i in 0 until menu.childCount) {
                        val tile=menu.getChildAt(i)
                        val title=(tile.tag as? String).orEmpty()
                        tile.visibility=if(title.contains(query,ignoreCase=true)) View.VISIBLE else View.GONE
                    }
                }
                override fun afterTextChanged(s:android.text.Editable?) {}
            })
        }
        c.addView(spaced(search,10))
        c.addView(menu)
        val manage=button("＋  إضافة أو استعادة أيقونة") {
            val hiddenNow=homePrefs.getStringSet("hidden",emptySet()).orEmpty().toList()
            val options=hiddenNow+listOf("إنشاء أيقونة جديدة")
            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("ترتيب الواجهة").setItems(options.toTypedArray()) { _,which ->
                if(which<hiddenNow.size) {
                    homePrefs.edit().putStringSet("hidden",hiddenNow.toSet()-hiddenNow[which]).apply();home()
                } else {
                    val name=EditText(this).apply { hint="اسم الأيقونة";setSingleLine(true) }
                    AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("أيقونة جديدة").setView(name)
                        .setNegativeButton("إلغاء",null).setPositiveButton("إضافة") { _,_ ->
                            val value=name.text.toString().trim()
                            if(value.isNotEmpty()) { homePrefs.edit().putString("custom_name",value).putBoolean("custom_visible",true).apply();home() }
                        }.show()
                }
            }.show()
        }
        c.addView(spaced(manage,10))
        val customName=homePrefs.getString("custom_name",null)
        if(homePrefs.getBoolean("custom_visible",false) && !customName.isNullOrBlank()) {
            val customTile=button("✿  $customName") { notes() }
            customTile.setOnLongClickListener {
                homePrefs.edit().putBoolean("custom_visible",false).apply();home();true
            }
            c.addView(spaced(customTile,8))
        }
        setContentView(root)
        atHome = true
    }

    override fun onBackPressed() {
        when {
            currentScreenTitle == "document_viewer" -> library()
            currentScreenTitle == "note_editor" -> notes()
            !atHome -> home()
            else -> super.onBackPressed()
        }
    }

    private fun camera() {
        try {
            val dir = File(filesDir, "camera_pending").apply { mkdirs() }
            val file = File(dir, "capture_" + System.currentTimeMillis() + ".jpg")
            cameraFile = file
            val uri = FileProvider.getUriForFile(this, "$packageName.provider", file)
            val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
                putExtra(MediaStore.EXTRA_OUTPUT, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            }
            startActivityForResult(intent, 51)
        } catch (_: Exception) { toast("تعذّر فتح الكاميرا. اختاري صورة من الهاتف.") }
    }
    private fun gallery() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply { addCategory(Intent.CATEGORY_OPENABLE); type = "image/*" }
        startActivityForResult(intent, 52)
    }
    private fun pickPdf() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply { addCategory(Intent.CATEGORY_OPENABLE); type = "application/pdf" }
        startActivityForResult(intent, 53)
    }

    @Deprecated("Legacy activity result API retained for broad device compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) { if (requestCode == 51) cameraFile?.delete(); return }
        try {
            if(requestCode==54) {
                val uri=data?.data ?: return
                val mime=contentResolver.getType(uri) ?: "image/jpeg"
                if(!mime.startsWith("image/")) { toast("اختاري صورة للذكريات."); return }
                val dir=File(filesDir,"memories").apply { mkdirs() }
                val ext=when(mime.lowercase()) { "image/png"->"png";"image/webp"->"webp";else->"jpg" }
                val dest=File(dir,"memory_"+System.currentTimeMillis()+"."+ext)
                (contentResolver.openInputStream(uri) ?: error("Cannot read image")).use { input -> FileOutputStream(dest).use { input.copyTo(it) } }
                memories();return
            }
            val doc = when (requestCode) {
                51 -> {
                    val file = cameraFile
                    if (file == null || !file.exists() || file.length() == 0L) null
                    else {
                        val dest = File(filesDir, "library").apply { mkdirs() }
                            .resolve("image_" + System.currentTimeMillis() + ".jpg")
                        if (!file.renameTo(dest)) {
                            file.inputStream().use { input -> FileOutputStream(dest).use { input.copyTo(it) } }
                            file.delete()
                        }
                        register(dest, "image/jpeg")
                    }
                }
                53 -> {
                    val uri = data?.data ?: return
                    val dest = File(filesDir, "library").apply { mkdirs() }
                        .resolve("document_" + System.currentTimeMillis() + ".pdf")
                    val input = contentResolver.openInputStream(uri) ?: throw IllegalStateException("Cannot read PDF")
                    input.use { stream -> FileOutputStream(dest).use { stream.copyTo(it) } }
                    register(dest, "application/pdf")
                }
                52 -> {
                    val uri = data?.data ?: return
                    val mime = contentResolver.getType(uri) ?: "image/jpeg"
                    if (!mime.startsWith("image/")) throw IllegalArgumentException("Not an image")
                    val ext = when (mime.lowercase()) { "image/png" -> "png"; "image/webp" -> "webp"; else -> "img" }
                    val dest = File(filesDir, "library").apply { mkdirs() }
                        .resolve("image_" + System.currentTimeMillis() + "." + ext)
                    val input = contentResolver.openInputStream(uri) ?: throw IllegalStateException("Cannot read image")
                    input.use { stream -> FileOutputStream(dest).use { stream.copyTo(it) } }
                    register(dest, mime)
                }
                else -> null
            }
            if (doc != null) viewer(doc) else toast("لم تصل صورة صالحة من الكاميرا.")
        } catch (_: Exception) { toast("تعذّر حفظ الصورة. تأكدي من وجود مساحة كافية.") }
    }

    private fun register(file: File, mime: String): StudyDocument {
        val now = System.currentTimeMillis()
        val title = "ورقة " + DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(now)
        val id = db.addDocument(title, file.absolutePath, mime, now)
        return StudyDocument(id, title, file.absolutePath, mime, now)
    }

    private fun memories() {
        val (root,c)=screen("ذكريات 💗")
        c.addView(button("‹ الرئيسية") { home() })
        c.addView(spaced(button("＋ إضافة صورة من الطفولة") {
            val intent=Intent(Intent.ACTION_OPEN_DOCUMENT).apply { addCategory(Intent.CATEGORY_OPENABLE);type="image/*" }
            startActivityForResult(intent,54)
        },10))
        val dir=File(filesDir,"memories").apply { mkdirs() }
        val files=dir.listFiles()?.filter { it.isFile && it.extension.lowercase() in listOf("jpg","jpeg","png","webp") }.orEmpty().sortedByDescending { it.lastModified() }
        if(files.isEmpty()) c.addView(spaced(label("احتفظي هنا بصور طفولتك واللحظات الجميلة 🌷",14f,muted),18))
        val grid=android.widget.GridLayout(this).apply { columnCount=2;useDefaultMargins=true }
        files.forEach { file ->
            val card=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL;gravity=Gravity.CENTER;background=shape(cardColor,22);setPadding(dp(7),dp(7),dp(7),dp(7)) }
            val image=ImageView(this).apply { scaleType=ImageView.ScaleType.CENTER_CROP;setImageBitmap(BitmapFactory.decodeFile(file.absolutePath));background=shape(cardColor,18) }
            card.addView(image,LinearLayout.LayoutParams(-1,dp(150)))
            card.addView(label("ذكرى جميلة ✨",12f,ink,true).apply { gravity=Gravity.CENTER })
            card.setOnClickListener {
                val previewDialog=android.app.Dialog(this)
                val previewImage=ImageView(this).apply {
                    setImageBitmap(BitmapFactory.decodeFile(file.absolutePath))
                    scaleType=ImageView.ScaleType.FIT_CENTER
                    setBackgroundColor(Color.BLACK)
                    adjustViewBounds=true
                }
                previewDialog.setContentView(previewImage)
                previewDialog.window?.setBackgroundDrawableResource(android.R.color.transparent)
                previewDialog.show()
                previewDialog.window?.setLayout(-1,-1)
            }
            card.setOnLongClickListener {
                AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف هذه الصورة من الذكريات؟").setNegativeButton("إلغاء",null)
                    .setPositiveButton("حذف") { _,_ -> file.delete();memories() }.show();true
            }
            grid.addView(card,android.widget.GridLayout.LayoutParams().apply { width=0;height=dp(190);columnSpec=android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED,1f);setMargins(dp(4),dp(4),dp(4),dp(4)) })
        }
        c.addView(spaced(grid,10));setContentView(root)
    }

    private fun library() {
        closePdf()
        val (root,c)=screen("مكتبتي · الصور المحفوظة")
        c.addView(button("‹ الرئيسية") { home() })
        c.addView(spaced(button("＋ إضافة صورة أو ملف") { gallery() },8))
        val docs=db.documents()
        if(docs.isEmpty()) c.addView(spaced(label("مكتبتك تنتظر أول صورة أو ورقة تحفظينها هنا 🌷",14f,muted),20))
        val grid=android.widget.GridLayout(this).apply { columnCount=2; useDefaultMargins=true }
        docs.forEach { doc ->
            val tile=LinearLayout(this).apply {
                orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER
                background=android.graphics.drawable.GradientDrawable().apply {
                    setColor(cardColor); cornerRadius=dp(22).toFloat()
                    setStroke(dp(1),Color.rgb(120,205,198))
                }
                elevation=dp(3).toFloat(); setPadding(dp(9),dp(12),dp(9),dp(9))
                isClickable=true; isFocusable=true; setOnClickListener { viewer(doc) }
            }
            val preview=ImageView(this).apply {
                scaleType=ImageView.ScaleType.CENTER_CROP
                background=shape(if(darkMode()) Color.rgb(32,29,36) else Color.rgb(235,249,247),18)
                if(doc.mimeType=="application/pdf") setImageResource(R.drawable.ic_fluffy_book)
                else {
                    tag=doc.path
                    Thread {
                        val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                        BitmapFactory.decodeFile(doc.path,bounds)
                        var sample=1
                        while(bounds.outWidth/sample>420 || bounds.outHeight/sample>420) sample*=2
                        val bitmap=BitmapFactory.decodeFile(doc.path,BitmapFactory.Options().apply { inSampleSize=sample })
                        runOnUiThread { if(tag==doc.path && bitmap!=null) setImageBitmap(bitmap) }
                    }.start()
                }
            }
            tile.addView(preview,LinearLayout.LayoutParams(-1,dp(104)))
            tile.addView(label(doc.title,13f,ink,true).apply { maxLines=2; gravity=Gravity.CENTER; setPadding(0,dp(8),0,dp(6)) })
            tile.addView(button("⋯ خيارات") {
                AlertDialog.Builder(this@MainActivity, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setItems(arrayOf("فتح", "🗑 حذف")) { _,which ->
                    if(which==0) viewer(doc) else { db.trash(doc.id); library() }
                }.show()
            })
            grid.addView(tile,android.widget.GridLayout.LayoutParams().apply {
                width=0; height=dp(156); columnSpec=android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED,1f)
                setMargins(dp(4),dp(5),dp(4),dp(5))
            })
        }
        c.addView(spaced(grid,10))
        setContentView(root)
    }

    private fun viewer(doc: StudyDocument) {
        currentScreenTitle = "document_viewer"
        val root = FrameLayout(this).apply { setBackgroundColor(bg) }
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(14), dp(12), dp(14), dp(14)) }
        col.addView(button("‹  رجوع إلى المكتبة") { library() })
        col.addView(label(doc.title, 17f, ink, true).apply { setPadding(dp(4), dp(10), 0, dp(8)) })
        col.addView(label("هذه الصورة الأصلية محفوظة دون تعديل.", 12f, muted).apply { setPadding(dp(4), 0, 0, dp(8)) })
        val isPdf = doc.mimeType == "application/pdf"
        if (isPdf) openPdf(File(doc.path))
        val image = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER; background = shape(Color.WHITE, 18); clipToOutline = true
            val file = File(doc.path)
            if (!isPdf && file.exists()) {
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeFile(file.absolutePath, bounds)
                val sample = sampleSize(bounds.outWidth, bounds.outHeight, 1800)
                setImageBitmap(BitmapFactory.decodeFile(file.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample }))
            }
        }
        var ocrStatusForZoom: TextView? = null
        val imageFrame = FrameLayout(this)
        activeImageFrame = imageFrame
        imageFrame.addView(image, FrameLayout.LayoutParams(-1, -1))
        val scanEffect = ScanEffectView(this)
        imageFrame.addView(scanEffect, FrameLayout.LayoutParams(-1, -1))
        val zoomScan = button("⌕  إعادة فحص بعد تقريب الصورة") { ocrStatusForZoom?.let { scanZoomRegion(image, it) } ?: toast("انتظري تجهيز الصفحة.") }.apply {
            visibility = View.GONE
            elevation = dp(14).toFloat()
        }
        imageFrame.addView(zoomScan, FrameLayout.LayoutParams(-2, dp(44), Gravity.TOP or Gravity.END).apply { setMargins(dp(8),dp(8),dp(8),dp(8)) })
        val zoomDetector = android.view.ScaleGestureDetector(this, object : android.view.ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(detector: android.view.ScaleGestureDetector): Boolean {
                val next=(image.scaleX*detector.scaleFactor).coerceIn(1f,5f)
                image.scaleX=next; image.scaleY=next
                zoomScan.visibility=if(next>1.05f) View.VISIBLE else View.GONE
                return true
            }
        })
        var lastTouchX=0f; var lastTouchY=0f
        image.setOnTouchListener { v,event ->
            zoomDetector.onTouchEvent(event)
            when(event.actionMasked) {
                android.view.MotionEvent.ACTION_DOWN -> { lastTouchX=event.x; lastTouchY=event.y }
                android.view.MotionEvent.ACTION_MOVE -> if(event.pointerCount==1 && image.scaleX>1f) {
                    image.translationX += event.x-lastTouchX; image.translationY += event.y-lastTouchY
                    lastTouchX=event.x; lastTouchY=event.y
                }
                android.view.MotionEvent.ACTION_UP -> v.performClick()
            }
            true
        }
        col.addView(imageFrame, LinearLayout.LayoutParams(-1, 0, 1f))
        val ocrStatus = label("يجري فحص النصوص تلقائيًا…", 12f, muted).apply {
            gravity = Gravity.CENTER
            setPadding(dp(6), dp(8), dp(6), dp(4))
            isClickable = true
        }
        ocrStatusForZoom = ocrStatus
        col.addView(ocrStatus)
        if (isPdf) {
            pdfPageImage = image
            val nav = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
            val counter = label("", 12f, muted).apply { gravity = Gravity.CENTER }
            pdfPageCounter = counter
            nav.addView(button("السابق") { showPdfPage(pdfPageIndex - 1) }, LinearLayout.LayoutParams(0, -2, 1f))
            nav.addView(counter, LinearLayout.LayoutParams(0, -2, 1f))
            nav.addView(button("التالي") { showPdfPage(pdfPageIndex + 1) }, LinearLayout.LayoutParams(0, -2, 1f))
            col.addView(nav)
        }
        col.addView(spaced(button("🌐  ترجمة النص") { chooseTranslation(doc) }, 7))
        col.addView(spaced(button("🗑  حذف") { db.trash(doc.id); library() }, 10))
        root.addView(col, FrameLayout.LayoutParams(-1, -1))
        setContentView(root)
        if (isPdf) showPdfPage(0)
        startOcr(doc, ocrStatus, scanEffect)
    }
    private fun editOcrText(doc: StudyDocument, recognized: String) {
        val editor = EditText(this).apply {
            setText(recognized)
            minLines = 8
            gravity = Gravity.TOP
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("راجعي النص المستخرج")
            .setView(editor)
            .setNegativeButton("إغلاق", null)
            .setPositiveButton("حفظ التعديل") { _, _ ->
                db.updateOcrText(doc.id, editor.text.toString())
                toast("تم حفظ تصحيح النص.")
            }
            .setNeutralButton("ترجمة") { _, _ ->
                db.updateOcrText(doc.id, editor.text.toString())
                chooseTranslation(doc)
            }.show()
    }

    private fun chooseTranslation(doc: StudyDocument) {
        val sourceText = db.ocrText(doc.id)?.trim().orEmpty()
        if (sourceText.isBlank()) {
            toast("انتظري انتهاء فحص النص أولًا.")
            return
        }
        val providers = arrayOf("Google Translate · مجاني", "DeepL · مجاني عبر الويب", "Microsoft Translator · مجاني")
        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight)
            .setTitle("اختاري محرك الترجمة")
            .setItems(providers) { _, which -> translateOverImage(sourceText, which) }
            .setNegativeButton("إلغاء", null)
            .show()
    }

    private fun translateOverImage(sourceText: String, engine: Int) {
        val frame = activeImageFrame
        if (frame == null) { toast("افتحي الصورة أولًا."); return }
        translationRequest++
        val requestId = translationRequest
        frame.findViewWithTag<View>("translation_overlay")?.let { frame.removeView(it) }
        val overlay = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = android.graphics.drawable.GradientDrawable().apply {
                val dark = getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)
                setColor(if (dark) Color.argb(242, 18, 17, 22) else Color.argb(242, 255, 247, 251))
                cornerRadius = dp(20).toFloat()
                setStroke(dp(1), Color.rgb(236, 116, 166))
            }
            tag = "translation_overlay"
            elevation = dp(12).toFloat()
        }
        overlay.addView(label("الترجمة · ${arrayOf("Google", "DeepL", "Microsoft")[engine]}", 14f, Color.rgb(236,116,166), true))
        val output = TextView(this).apply {
            text = "جارٍ ترجمة النص المستخرج…"
            textSize = 15f
            setTextColor(if (getSharedPreferences("appearance", MODE_PRIVATE).getBoolean("dark", false)) Color.WHITE else Color.rgb(65,48,65))
            gravity = Gravity.RIGHT
            textDirection = View.TEXT_DIRECTION_FIRST_STRONG
            setPadding(0, dp(8), 0, 0)
        }
        overlay.addView(output)
        overlay.addView(button("إخفاء الترجمة") { frame.removeView(overlay) })
        frame.addView(overlay, FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM).apply {
            setMargins(dp(10), dp(10), dp(10), dp(10))
        })
        Thread {
            val result = runCatching { FreeCloudTranslator.translate(sourceText, engine) }
            runOnUiThread {
                if (requestId != translationRequest || activeImageFrame !== frame || overlay.parent !== frame) return@runOnUiThread
                result.onSuccess { output.text = it }
                    .onFailure { output.text = "تعذّرت الترجمة الآن. تحققي من الإنترنت وحاولي مجددًا." }
            }
        }.start()
    }

    private fun parseScheduleCandidates(text: String): List<Triple<Int, String, Pair<Int, Int>>> {
        val variants = listOf(
            listOf("الأحد", "الاحد"), listOf("الاثنين", "الإثنين"), listOf("الثلاثاء"),
            listOf("الأربعاء", "الاربعاء"), listOf("الخميس"), listOf("الجمعة"), listOf("السبت")
        )
        val timePattern = Regex("[0-9]{1,2}[:.٫][0-9]{2}")
        val found = mutableListOf<Triple<Int, String, Pair<Int, Int>>>()
        text.lines().forEach { original ->
            val normalized = original.map { ch ->
                when (ch) {
                    in '٠'..'٩' -> ('0'.code + (ch.code - '٠'.code)).toChar()
                    in '۰'..'۹' -> ('0'.code + (ch.code - '۰'.code)).toChar()
                    else -> ch
                }
            }.joinToString("")
            val dayIndex = variants.indexOfFirst { names -> names.any { normalized.contains(it) } }
            val times = timePattern.findAll(normalized).mapNotNull { match ->
                val pieces = match.value.split(':', '.')
                val hour = pieces[0].toIntOrNull() ?: return@mapNotNull null
                val minute = pieces[1].toIntOrNull() ?: return@mapNotNull null
                if (hour in 0..23 && minute in 0..59) hour * 60 + minute else null
            }.toList()
            if (dayIndex >= 0 && times.size >= 2 && times[1] > times[0]) {
                var subject = normalized
                variants[dayIndex].forEach { subject = subject.replace(it, "") }
                subject = timePattern.replace(subject, "").replace(Regex("[|،,:;–—-]"), " ").trim()
                if (subject.length >= 2) found += Triple(dayIndex, subject, times[0] to times[1])
            }
        }
        return found.distinctBy { it.first to (it.second.lowercase() + it.third.toString()) }
    }

    private fun openPdf(file: File) {
        closePdf()
        try {
            val descriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            pdfDescriptor = descriptor
            pdfRenderer = PdfRenderer(descriptor)
            pdfPageIndex = 0
        } catch (_: Exception) {
            closePdf()
            toast("تعذّر فتح ملف PDF.")
        }
    }

    private fun showPdfPage(index: Int) {
        val renderer = pdfRenderer ?: return
        if (index !in 0 until renderer.pageCount) return
        val page = renderer.openPage(index)
        val scale = minOf(1800f / page.width, 1800f / page.height)
        val bitmap = Bitmap.createBitmap((page.width * scale).toInt().coerceAtLeast(1), (page.height * scale).toInt().coerceAtLeast(1), Bitmap.Config.ARGB_8888)
        try { page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY) }
        finally { page.close() }
        pdfPageBitmap?.recycle()
        pdfPageBitmap = bitmap
        pdfPageIndex = index
        pdfPageImage?.setImageBitmap(bitmap)
        pdfPageCounter?.text = "صفحة " + (index + 1) + " من " + renderer.pageCount
    }

    private fun closePdf() {
        pdfPageBitmap?.recycle()
        pdfPageBitmap = null
        pdfPageImage = null
        pdfPageCounter = null
        runCatching { pdfRenderer?.close() }
        runCatching { pdfDescriptor?.close() }
        pdfRenderer = null
        pdfDescriptor = null
    }

    private fun startOcr(doc: StudyDocument, status: TextView, scan: ScanEffectView, force: Boolean = false) {
        val saved = db.ocrText(doc.id)
        if (!force && !saved.isNullOrBlank()) {
            scan.stop()
            status.text = "تم استخراج النص · اضغطي لعرضه"
            status.setOnClickListener { editOcrText(doc, saved) }
            attachOcrActions(doc, status, saved, scan)
            return
        }
        if (force) (status.parent as? android.view.ViewGroup)?.findViewWithTag<View>("ocr_actions")?.let { (status.parent as android.view.ViewGroup).removeView(it) }
        status.text = "يجري فحص النصوص تلقائيًا…"
        scan.start()
        Thread {
            val result = runCatching {
                if (doc.mimeType == "application/pdf") LocalOcr.recognizePdf(this, File(doc.path))
                else LocalOcr.recognize(this, File(doc.path))
            }
            runOnUiThread {
                scan.stop()
                val pair = result.getOrNull()
                if (result.isFailure) {
                    status.text = "تعذّر تشغيل الفحص المحلي: " + (result.exceptionOrNull()?.localizedMessage ?: "خطأ في محرك التعرف")
                    status.setOnClickListener { startOcr(doc,status,scan,true) }
                    return@runOnUiThread
                }
                if (pair != null && pair.first.isNotBlank()) {
                    db.saveOcr(doc.id, pair.first, pair.second)
                    status.text = "اكتمل فحص النص · الثقة ${pair.second}% · اضغطي لعرضه"
                    status.setOnClickListener { editOcrText(doc, pair.first) }
                    attachOcrActions(doc, status, pair.first, scan)
                    val candidates = parseScheduleCandidates(pair.first)
                    if (candidates.isNotEmpty()) {
                        val preview = candidates.joinToString("\n") { item ->
                            weekDays[item.first] + " · " + item.second + " · " +
                                "%02d:%02d".format(item.third.first / 60, item.third.first % 60) + "–" +
                                "%02d:%02d".format(item.third.second / 60, item.third.second % 60)
                        }
                        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("وجدت حصصًا محتملة في الصورة")
                            .setMessage(preview + "\n\nهل تريدين إضافتها إلى جدولك؟")
                            .setNegativeButton("ليس الآن", null)
                            .setPositiveButton("إضافة") { _, _ ->
                                candidates.forEach { db.addSchedule(it.first, it.second, it.third.first, it.third.second) }
                                toast("أُضيفت الحصص إلى جدولك.")
                            }.show()
                    }
                } else {
                    status.text = "اكتمل الفحص المحلي، لكن لم يظهر نص واضح. جرّبي صورة أوضح أو قرّبي الجزء المطلوب."
                    status.setOnClickListener { startOcr(doc, status, scan) }
                }
            }
        }.start()
    }
    private fun scanZoomRegion(image: ImageView, status: TextView) {
        val drawable=image.drawable ?: run { toast("الصورة غير جاهزة للفحص."); return }
        val viewW=image.width.toFloat(); val viewH=image.height.toFloat()
        if(viewW<=0f || viewH<=0f) return
        val dw=drawable.intrinsicWidth.toFloat().coerceAtLeast(1f)
        val dh=drawable.intrinsicHeight.toFloat().coerceAtLeast(1f)
        val fit=minOf(viewW/dw,viewH/dh)
        val totalScale=fit*image.scaleX
        val cropW=(viewW/totalScale).toInt().coerceIn(1,dw.toInt())
        val cropH=(viewH/totalScale).toInt().coerceIn(1,dh.toInt())
        val cx=(dw/2f-image.translationX/totalScale).toInt()
        val cy=(dh/2f-image.translationY/totalScale).toInt()
        val left=(cx-cropW/2).coerceIn(0,dw.toInt()-cropW)
        val top=(cy-cropH/2).coerceIn(0,dh.toInt()-cropH)
        val source=(drawable as? android.graphics.drawable.BitmapDrawable)?.bitmap
        if(source==null) { toast("تعذّر تجهيز منطقة الصورة."); return }
        val crop=Bitmap.createBitmap(source,left,top,cropW,cropH)
        val file=File(cacheDir,"ocr_zoom_"+System.currentTimeMillis()+".jpg")
        FileOutputStream(file).use { crop.compress(Bitmap.CompressFormat.JPEG,95,it) }
        crop.recycle()
        status.text="يجري فحص المنطقة المكبّرة فقط…"
        Thread {
            val result=runCatching { LocalOcr.recognize(this,file) }
            file.delete()
            runOnUiThread {
                result.onSuccess { pair ->
                    status.text=if(pair.first.isNotBlank()) "اكتمل فحص المنطقة المكبّرة · "+pair.second+"%" else "لم يُعثر على نص واضح في المنطقة."
                    if(pair.first.isNotBlank()) {
                        val clipboard=getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager
                        status.setOnClickListener {
                            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("نص المنطقة المكبّرة").setMessage(pair.first)
                                .setPositiveButton("نسخ") { _,_ -> clipboard.setPrimaryClip(android.content.ClipData.newPlainText("OCR zoom",pair.first)); toast("تم نسخ النص.") }
                                .setNegativeButton("إغلاق",null).show()
                        }
                    }
                }.onFailure { status.text="تعذّر الفحص المحلي للمنطقة: "+(it.localizedMessage ?: "خطأ في محرك OCR") }
            }
        }.start()
    }

    private fun attachOcrActions(doc: StudyDocument, status: TextView, recognized: String, scan: ScanEffectView) {
        val parent = status.parent as? android.view.ViewGroup ?: return
        parent.findViewWithTag<View>("ocr_actions")?.let { parent.removeView(it) }
        val actions = LinearLayout(this).apply {
            tag = "ocr_actions"; orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER
            setPadding(0, dp(3), 0, dp(3))
        }
        val copy = button("⧉ نسخ النص") {
            val clipboard = getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager
            clipboard.setPrimaryClip(android.content.ClipData.newPlainText("OCR", recognized))
            toast("تم نسخ النص المستخرج.")
        }
        val show = button("▤ عرض النص") { editOcrText(doc, recognized) }
        val retry = button("⟳ إعادة الفحص") { startOcr(doc, status, scan, true) }
        listOf(copy, show, retry).forEach { actions.addView(it, LinearLayout.LayoutParams(0, dp(44), 1f).apply { setMargins(dp(2),0,dp(2),0) }) }
        parent.addView(actions, parent.indexOfChild(status) + 1)
    }

    private fun sampleSize(w: Int, h: Int, max: Int): Int {
        var sample = 1
        while (w / sample > max * 2 && h / sample > max * 2) sample *= 2
        return sample
    }

    private fun trash() {
        val (root, c) = screen("سلة المحذوفات 🗑️")
        c.addView(button("‹  الرئيسية") { home() })
        val docs = db.documents(true)
        if (docs.isEmpty()) c.addView(spaced(label("السلة فارغة حاليًا 🌷", 14f, muted), 20))
        docs.forEach { doc ->
            c.addView(spaced(label("🗂️  " + doc.title, 15f, ink, true), 12))
            val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            actions.addView(button("↶ استعادة") { db.restore(doc.id); trash() }, LinearLayout.LayoutParams(0,dp(44),1f).apply { marginEnd=dp(4) })
            actions.addView(button("× حذف نهائي") {
                AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف هذا الملف نهائيًا الآن؟ لا يمكن استعادته بعد ذلك.")
                    .setNegativeButton("إلغاء",null)
                    .setPositiveButton("حذف نهائي") { _,_ -> File(doc.path).delete(); db.purge(doc.id); trash() }.show()
            }, LinearLayout.LayoutParams(0,dp(44),1f).apply { marginStart=dp(4) })
            c.addView(spaced(actions,5))
            c.addView(spaced(label("يُحذف تلقائيًا بعد 48 ساعة، أو يمكنكِ حذفه الآن.", 11f, muted), 3))
        }
        setContentView(root)
    }

    private fun tasks() {
        val (root, c) = screen("واجباتي ومواعيدي")
        c.addView(button("‹  الرئيسية") { home() })
        c.addView(spaced(button("＋  إضافة واجب") { addTask() }, 10))
        val items = db.tasks()
        if (items.isEmpty()) c.addView(spaced(label("لا توجد واجبات بعد. أضيفي أول مهمة عندما تحتاجين إليها.", 14f, muted), 20))
        val grid = android.widget.GridLayout(this).apply { columnCount = 2; useDefaultMargins = true }
        items.forEach { task ->
            val due = DateFormat.getDateInstance(DateFormat.MEDIUM).format(task.dueAt)
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = shape(cardColor, 22)
                elevation = dp(5).toFloat()
                setPadding(dp(11), dp(12), dp(11), dp(10))
            }
            val statusPill=label(if(task.isDone) "مكتمل" else "قيد الإنجاز",11f,if(task.isDone) Color.rgb(55,155,130) else Color.rgb(225,130,165),true).apply {
                gravity=Gravity.CENTER; setPadding(dp(10),dp(5),dp(10),dp(5))
                background=shape(if(task.isDone) Color.rgb(225,247,239) else Color.rgb(255,235,244),16)
            }
            card.addView(statusPill,LinearLayout.LayoutParams(-2,-2))
            card.addView(label(task.title,15f,ink,true).apply { maxLines = 2; setPadding(0,dp(9),0,0) })
            if (task.subject.isNotBlank()) card.addView(label(task.subject, 12f, muted).apply { setPadding(0, dp(6), 0, 0) })
            card.addView(label("موعد التسليم",10f,muted,true).apply { setPadding(0,dp(9),0,0) })
            card.addView(label(due,13f,Color.rgb(70,166,158),true).apply { setPadding(0,dp(3),0,dp(8)) })
            card.addView(button(if (task.isDone) "إلغاء الإكمال" else "تم الإنجاز") {
                db.setDone(task.id, !task.isDone); tasks()
            })
            card.addView(button("حذف") {
                AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف هذه المهمة؟").setNegativeButton("إلغاء", null)
                    .setPositiveButton("حذف") { _, _ -> db.deleteTask(task.id); tasks() }.show()
            })
            grid.addView(card, android.widget.GridLayout.LayoutParams().apply {
                width = 0; height = dp(190)
                columnSpec = android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f)
                setMargins(dp(4), dp(5), dp(4), dp(5))
            })
        }
        c.addView(spaced(grid, 10))
        setContentView(root)
    }

    private fun addTask() {
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(18), dp(8), dp(18), 0) }
        val title = EditText(this).apply { hint = "اسم الواجب أو المهمة"; setSingleLine(true) }
        val subject = EditText(this).apply { hint = "المادة (اختياري)"; setSingleLine(true) }
        box.addView(title); box.addView(subject)
        var due = Calendar.getInstance().apply { add(Calendar.DAY_OF_YEAR, 1) }.timeInMillis
        val date = android.widget.Button(this).apply {
            text = "موعد التسليم: " + DateFormat.getDateInstance(DateFormat.MEDIUM).format(due)
            setOnClickListener {
                val cal = Calendar.getInstance().apply { timeInMillis = due }
                DatePickerDialog(this@MainActivity, { _, y, m, d ->
                    due = Calendar.getInstance().apply { set(y, m, d, 23, 59, 0) }.timeInMillis
                    text = "موعد التسليم: " + DateFormat.getDateInstance(DateFormat.MEDIUM).format(due)
                }, cal.get(Calendar.YEAR), cal.get(Calendar.MONTH), cal.get(Calendar.DAY_OF_MONTH)).show()
            }
        }
        box.addView(date)
        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("إضافة واجب").setView(box).setNegativeButton("إلغاء", null)
            .setPositiveButton("حفظ") { _, _ ->
                val name = title.text.toString().trim()
                if (name.isNotEmpty()) {
                    val material = subject.text.toString().trim()
                    val id = db.addTask(name, material, due)
                    scheduleTaskReminders(id, name, material, due)
                    tasks()
                }
                else toast("اكتبي اسم الواجب أولًا.")
            }.show()
    }

    private fun createReminderChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel("study_reminders", "تذكيرات الدراسة", NotificationManager.IMPORTANCE_DEFAULT)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun scheduleTaskReminders(id: Long, title: String, subject: String, dueAt: Long) {
        val manager = WorkManager.getInstance(this)
        fun enqueue(suffix: String, triggerAt: Long, message: String) {
            val delay = (triggerAt - System.currentTimeMillis()).coerceAtLeast(0L)
            val request = OneTimeWorkRequestBuilder<TaskReminderWorker>()
                .setInitialDelay(delay, TimeUnit.MILLISECONDS)
                .setInputData(workDataOf("task_id" to id, "title" to title, "subject" to subject, "message" to message, "notification_id" to (id * 10 + if (suffix == "day") 1 else 2).toInt()))
                .build()
            manager.enqueueUniqueWork("study_task_${id}_$suffix", androidx.work.ExistingWorkPolicy.REPLACE, request)
        }
        val dayBefore = dueAt - TimeUnit.DAYS.toMillis(1)
        if (dayBefore > System.currentTimeMillis()) enqueue("day", dayBefore, "موعد التسليم غدًا")
        if (dueAt > System.currentTimeMillis()) enqueue("due", dueAt, "موعد تسليم الواجب الآن")
    }

    private fun notes() {
        val (root, c) = screen("ملاحظاتي")
        c.addView(button("‹  الرئيسية") { home() })
        c.addView(spaced(button("＋  ملاحظة جديدة") { editNote(null) }, 10))
        val items = db.notes()
        if (items.isEmpty()) c.addView(spaced(label("احتفظي بأفكارك وملخصاتك هنا 🌷", 14f, muted), 20))
        val grid = android.widget.GridLayout(this).apply { columnCount = 2; useDefaultMargins = true }
        items.forEach { note ->
            val tint=if(items.indexOf(note)%2==0) Color.rgb(255,239,246) else Color.rgb(231,249,247)
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = android.graphics.drawable.GradientDrawable().apply {
                    setColor(if(darkMode()) Color.rgb(24,22,29) else tint); cornerRadius = dp(23).toFloat()
                    setStroke(dp(1), if(darkMode()) Color.rgb(83,57,78) else Color.rgb(224,207,222))
                }
                elevation=dp(4).toFloat()
                setPadding(dp(13), dp(12), dp(13), dp(12))
                isClickable = true; isFocusable = true
                setOnClickListener { editNote(note) }
            }
            val noteTop=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER_VERTICAL }
            noteTop.addView(ImageView(this).apply { setImageResource(R.drawable.ic_fluffy_note);scaleType=ImageView.ScaleType.FIT_CENTER },LinearLayout.LayoutParams(dp(34),dp(34)))
            noteTop.addView(label("ملاحظة محفوظة",10f,muted,true).apply { setPadding(dp(7),0,0,0) })
            card.addView(noteTop)
            card.addView(label(note.title.ifBlank { note.body.lineSequence().firstOrNull().orEmpty().take(30) }, 15f, ink, true).apply { setPadding(0,dp(9),0,0);maxLines=2 })
            card.addView(label(note.body, 12f, muted).apply { maxLines = 4; setPadding(0, dp(7), 0, dp(3)) })
            card.addView(button("⋯") {
                AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setItems(arrayOf("تعديل", "حذف")) { _, which ->
                    if (which == 0) editNote(note) else {
                        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف هذه الملاحظة؟")
                            .setNegativeButton("إلغاء", null)
                            .setPositiveButton("حذف") { _, _ -> db.deleteNote(note.id); notes() }.show()
                    }
                }.show()
            })
            grid.addView(card, android.widget.GridLayout.LayoutParams().apply {
                width = 0; height = dp(188)
                columnSpec = android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f)
                setMargins(dp(4), dp(5), dp(4), dp(5))
            })
        }
        c.addView(spaced(grid, 10))
        setContentView(root)
    }

    private fun editNote(note: StudyNote?) {
        val (root, c) = screen(if (note == null) "ملاحظة جديدة 🌷" else "تعديل الملاحظة")
        currentScreenTitle = "note_editor"
        c.addView(button("‹  رجوع") { notes() })
        val title = EditText(this).apply {
            hint = "عنوان الملاحظة"; setSingleLine(true); setText(note?.title ?: "")
        }
        val body = EditText(this).apply {
            hint = "اكتبي ملاحظتك هنا"; minLines = 12; gravity = Gravity.TOP
            setText(note?.body ?: ""); textSize = 16f
            setPadding(dp(12), dp(12), dp(12), dp(12))
            background = shape(cardColor, 18)
        }
        val prefix = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item,
                listOf("نص عادي", "• نقطة", "○ دائرة", "□ مربع", "✦ نجمة", "— بداية سطر"))
        }
        c.addView(spaced(label("عنوان الملاحظة", 13f, muted, true), 12))
        c.addView(title)
        c.addView(spaced(label("شكل بداية السطر", 13f, muted, true), 12))
        c.addView(prefix)
        c.addView(spaced(body, 12))
        c.addView(spaced(button("حفظ الملاحظة") {
            val heading = title.text.toString().trim()
            var content = body.text.toString().trim()
            val marker = listOf("", "• ", "○ ", "□ ", "✦ ", "— ")[prefix.selectedItemPosition]
            if (marker.isNotEmpty()) content = content.lines().joinToString("\n") { line ->
                if (line.isBlank() || line.startsWith(marker)) line else marker + line
            }
            if (heading.isNotEmpty() || content.isNotEmpty()) {
                db.saveNote(note?.id, heading.ifBlank { content.lineSequence().firstOrNull()?.take(36) ?: "ملاحظة" }, content)
                notes()
            } else toast("اكتبي شيئًا قبل الحفظ.")
        }, 12))
        setContentView(root)
    }

    private val weekDays = arrayOf("الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت")

    private fun drawing() {
        currentScreenTitle = "drawing"
        atHome = false
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(bg); setPadding(dp(9), dp(9), dp(9), dp(9)) }
        val pad = DrawingPadView(this)
        fun row() = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        fun tool(r: LinearLayout, title: String, action: () -> Unit) {
            r.addView(button(title, action), LinearLayout.LayoutParams(0, dp(45), 1f).apply { setMargins(dp(2), dp(2), dp(2), dp(2)) })
        }
        val top = row()
        tool(top, "‹ رجوع") { home() }
        tool(top, "↶ تراجع") { pad.undo() }
        tool(top, "🖌 الفرش") {
            val names = arrayOf("🖊 قلم","✏️ رصاص","🖍 تمييز","🫧 ضبابي","🩷","🧽","◻")
            val labels = arrayOf("قلم","رصاص","تمييز","ناعم","ممحاة عادية","ممحاة ناعمة","ممحاة مربعة")
            val brushes = arrayOf(DrawingPadView.Brush.PEN,DrawingPadView.Brush.PENCIL,DrawingPadView.Brush.MARKER,
                DrawingPadView.Brush.SOFT,DrawingPadView.Brush.ERASER,DrawingPadView.Brush.ERASER_SOFT,DrawingPadView.Brush.ERASER_BLOCK)
            val popup=android.app.Dialog(this)
            val panel=FrameLayout(this).apply { setBackgroundColor(Color.TRANSPARENT) }
            panel.addView(label("اختاري الفرشاة",14f,ink,true).apply {
                gravity=Gravity.CENTER; setBackground(shape(cardColor,30)); setPadding(dp(12),dp(8),dp(12),dp(8))
            },FrameLayout.LayoutParams(-2,-2,Gravity.CENTER))
            names.forEachIndexed { i,name ->
                val chip=TextView(this).apply {
                    text=name+"\n"+labels[i]; textSize=12f; gravity=Gravity.CENTER; setTextColor(ink)
                    background=shape(cardColor,24); elevation=dp(6).toFloat()
                    setOnClickListener { pad.setBrush(brushes[i]); popup.dismiss() }
                }
                val angle=(-90.0+i*(360.0/names.size))*Math.PI/180.0
                panel.addView(chip,FrameLayout.LayoutParams(dp(76),dp(66),Gravity.CENTER).apply {
                    // translation places the brush choices around the center as a radial Sketchbook-style palette.
                })
                chip.translationX=(kotlin.math.cos(angle)*dp(100)).toFloat()
                chip.translationY=(kotlin.math.sin(angle)*dp(100)).toFloat()
            }
            popup.setContentView(panel)
            popup.window?.setBackgroundDrawableResource(android.R.color.transparent)
            popup.show()
            popup.window?.setLayout(dp(300),dp(300))
        }
        tool(top, "نوع الورقة") {
            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("نوع الصفحة")
                .setItems(arrayOf("بيضاء", "شبكة", "نقاط", "سطور")) { _, i -> pad.setPaper(DrawingPadView.Paper.values()[i]) }.show()
        }
        val second = row()
        tool(second, "♥ اختر اللون") {
            val picker = object : View(this) {
                private val heart = Path()
                private val p = Paint(Paint.ANTI_ALIAS_FLAG)
                private var selected = Color.rgb(236,116,166)
                private var markerX = 0f
                private var markerY = 0f
                init { setLayerType(View.LAYER_TYPE_SOFTWARE, null) }
                override fun onDraw(canvas: android.graphics.Canvas) {
                    val w = width.toFloat(); val h = height.toFloat()
                    heart.reset()
                    heart.moveTo(w*.5f,h*.88f); heart.cubicTo(w*.38f,h*.77f,w*.05f,h*.53f,w*.08f,h*.30f)
                    heart.cubicTo(w*.11f,h*.04f,w*.40f,h*.04f,w*.5f,h*.25f)
                    heart.cubicTo(w*.60f,h*.04f,w*.89f,h*.04f,w*.92f,h*.30f)
                    heart.cubicTo(w*.95f,h*.53f,w*.62f,h*.77f,w*.5f,h*.88f); heart.close()
                    val save=canvas.save(); canvas.clipPath(heart)
                    p.shader=android.graphics.SweepGradient(w*.5f,h*.45f,intArrayOf(Color.RED,Color.YELLOW,Color.GREEN,Color.CYAN,Color.BLUE,Color.MAGENTA,Color.RED),null)
                    canvas.drawRect(0f,0f,w,h,p); p.shader=null
                    p.shader=android.graphics.RadialGradient(w*.5f,h*.45f, w*.55f, intArrayOf(Color.WHITE,Color.TRANSPARENT),null,android.graphics.Shader.TileMode.CLAMP)
                    canvas.drawRect(0f,0f,w,h,p); p.shader=null
                    canvas.restoreToCount(save)
                    p.style=Paint.Style.STROKE; p.strokeWidth=dp(3).toFloat(); p.color=Color.WHITE
                    canvas.drawCircle(if(markerX==0f) w*.5f else markerX,if(markerY==0f) h*.45f else markerY,dp(11).toFloat(),p); p.style=Paint.Style.FILL
                }
                override fun onTouchEvent(e: android.view.MotionEvent): Boolean {
                    if(e.action==android.view.MotionEvent.ACTION_DOWN || e.action==android.view.MotionEvent.ACTION_MOVE) {
                        val hue=((Math.toDegrees(kotlin.math.atan2((e.y-height*.45f).toDouble(),(e.x-width*.5f).toDouble()))+360)%360).toFloat()
                        val sat=(kotlin.math.sqrt(((e.x-width*.5f)*(e.x-width*.5f)+(e.y-height*.45f)*(e.y-height*.45f)).toDouble())/(height*.48)).toFloat().coerceIn(.15f,1f)
                        markerX=e.x; markerY=e.y
                        selected=Color.HSVToColor(floatArrayOf(hue,sat,1f)); pad.setColor(selected); invalidate(); return true
                    }
                    return true
                }
            }
            val box=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER; setPadding(dp(16),dp(8),dp(16),dp(8)) }
            box.addView(label("ملاحظة: اختر اللون",13f,muted,true).apply { gravity=Gravity.CENTER })
            box.addView(picker,LinearLayout.LayoutParams(dp(250),dp(220)).apply { topMargin=dp(8) })
            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("لوحة الألوان").setView(box).setPositiveButton("إغلاق",null).show()
        }
        tool(second, "حجم الفرشاة") {
            val dialog=android.app.Dialog(this)
            val panel=LinearLayout(this).apply {
                orientation=LinearLayout.VERTICAL;gravity=Gravity.CENTER
                setPadding(dp(22),dp(18),dp(22),dp(16));background=shape(cardColor,30)
            }
            panel.addView(label("حجم الفرشاة",18f,ink,true).apply { gravity=Gravity.CENTER })
            val value=label("8 px",14f,Color.rgb(70,166,158),true).apply { gravity=Gravity.CENTER;setPadding(0,dp(8),0,dp(4)) }
            panel.addView(value)
            val seek=android.widget.SeekBar(this).apply {
                max=78;progress=6
                progressTintList=android.content.res.ColorStateList.valueOf(Color.rgb(236,116,166))
                thumbTintList=android.content.res.ColorStateList.valueOf(Color.rgb(55,174,169))
                setOnSeekBarChangeListener(object:android.widget.SeekBar.OnSeekBarChangeListener {
                    override fun onProgressChanged(seekBar:android.widget.SeekBar?,progress:Int,fromUser:Boolean) {
                        val size=progress+2f;pad.setWidth(size);value.text="${size.toInt()} px"
                    }
                    override fun onStartTrackingTouch(seekBar:android.widget.SeekBar?) {}
                    override fun onStopTrackingTouch(seekBar:android.widget.SeekBar?) {}
                })
            }
            panel.addView(seek,LinearLayout.LayoutParams(-1,dp(54)))
            panel.addView(button("تم") { dialog.dismiss() })
            dialog.setContentView(panel);dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)
            dialog.show();dialog.window?.setLayout((resources.displayMetrics.widthPixels*.86f).toInt(),-2)
        }
        tool(second, "كتابة نص") {
            val editor=EditText(this).apply { hint="اكتبي النص هنا"; minLines=2; textSize=17f }
            val size=android.widget.SeekBar(this).apply { max=90;progress=16 }
            val font=Spinner(this).apply {
                adapter=ArrayAdapter(this@MainActivity,android.R.layout.simple_spinner_dropdown_item,listOf("عادي","عريض","مائل","عريض ومائل"))
            }
            val panel=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL;setPadding(dp(16),dp(8),dp(16),0) }
            panel.addView(editor)
            panel.addView(label("حجم الكتابة",12f,muted,true))
            panel.addView(size)
            panel.addView(label("شكل الخط",12f,muted,true))
            panel.addView(font)
            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("إضافة نص قابل للتحريك والتكبير")
                .setView(panel).setNegativeButton("إلغاء",null)
                .setPositiveButton("إضافة") { _,_ -> pad.addText(editor.text.toString(),(14+size.progress).toFloat(),font.selectedItemPosition) }.show()
        }
        val third=row()
        tool(third,"حفظ") {
            runCatching {
                val file=File(filesDir,"library/drawing_"+System.currentTimeMillis()+".png"); file.parentFile?.mkdirs()
                val bitmap=pad.exportBitmap()
                FileOutputStream(file).use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) }; bitmap.recycle()
                viewer(register(file,"image/png"))
            }.onFailure { toast("تعذّر حفظ الرسم.") }
        }
        tool(third,"مسح الكل") {
            AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("مسح كامل الصفحة؟").setNegativeButton("إلغاء",null)
                .setPositiveButton("مسح") { _,_ -> pad.clear() }.show()
        }
        root.addView(top); root.addView(second); root.addView(third)
        root.addView(label("إصبعان للنقر = تراجع · إصبعان للتحريك والتكبير ✨",12f,muted).apply { gravity=Gravity.CENTER; setPadding(0,dp(5),0,dp(5)) })
        root.addView(pad,LinearLayout.LayoutParams(-1,0,1f).apply { setMargins(0,dp(4),0,dp(4)) })
        setContentView(root)
    }

    private fun timetable() {
        val (root, c) = screen("جدولي الدراسي")
        c.addView(button("‹  الرئيسية") { home() })
        c.addView(spaced(button("＋  إضافة حصة") { addScheduleEntry() }, 10))
        val entries = db.timetable()
        if (entries.isEmpty()) c.addView(spaced(label("أضيفي حصصك لتظهر مرتبة حسب أيام الأسبوع.", 14f, muted), 18))
        entries.groupBy { it.dayOfWeek }.forEach { (day, lessons) ->
            c.addView(spaced(label(weekDays.getOrElse(day) { "يوم غير محدد" }, 16f, ink, true), 14))
            lessons.forEach { item ->
                val start = "%02d:%02d".format(item.startMinute / 60, item.startMinute % 60)
                val end = "%02d:%02d".format(item.endMinute / 60, item.endMinute % 60)
                c.addView(spaced(label(start + " – " + end + "   " + item.subject, 14f, muted), 4))
                c.addView(spaced(button("حذف الحصة") { db.deleteSchedule(item.id); timetable() }, 2))
            }
        }
        setContentView(root)
    }

    private fun addScheduleEntry() {
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(8), dp(16), 0) }
        val day = Spinner(this).apply { adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, weekDays.toList()) }
        val subject = EditText(this).apply { hint = "اسم المادة"; setSingleLine(true) }
        val start = TimePicker(this).apply { setIs24HourView(true) }
        val end = TimePicker(this).apply { setIs24HourView(true) }
        box.addView(label("اليوم", 13f, muted)); box.addView(day)
        box.addView(subject)
        box.addView(label("بداية الحصة", 13f, muted)); box.addView(start)
        box.addView(label("نهاية الحصة", 13f, muted)); box.addView(end)
        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle("إضافة حصة").setView(box)
            .setNegativeButton("إلغاء", null).setPositiveButton("حفظ") { _, _ ->
                val name = subject.text.toString().trim()
                val from = start.hour * 60 + start.minute
                val to = end.hour * 60 + end.minute
                if (name.isNotEmpty() && to > from) {
                    db.addSchedule(day.selectedItemPosition, name, from, to)
                    timetable()
                } else toast("تحققي من اسم المادة ووقت النهاية.")
            }.show()
    }

    private fun calendar() {
        val (root,c)=screen("التقويم والاختبارات")
        c.addView(button("‹ الرئيسية") { home() })
        val tasks=db.tasks().sortedBy { it.dueAt }
        val pending=tasks.count { !it.isDone && it.dueAt>=System.currentTimeMillis() }
        val completed=tasks.count { it.isDone }
        val summary=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER;setPadding(0,dp(8),0,dp(12)) }
        listOf(Triple(pending,"موعد قادم",Color.rgb(66,165,157)),Triple(completed,"مكتمل",Color.rgb(148,126,184))).forEach { (count,caption,tint) ->
            val chip=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL;gravity=Gravity.CENTER;background=shape(cardColor,18);setPadding(dp(10),dp(9),dp(10),dp(9)) }
            chip.addView(label(count.toString(),21f,tint,true).apply { gravity=Gravity.CENTER })
            chip.addView(label(caption,10f,muted,true).apply { gravity=Gravity.CENTER })
            summary.addView(chip,LinearLayout.LayoutParams(0,dp(66),1f).apply { setMargins(dp(4),0,dp(4),0) })
        }
        c.addView(summary)
        if(tasks.isEmpty()) c.addView(spaced(label("مواعيدك واختباراتك ستظهر هنا بشكل مرتب",14f,muted),18))
        tasks.groupBy { DateFormat.getDateInstance(DateFormat.FULL).format(it.dueAt) }.forEach { (day,items) ->
            val group=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; background=shape(cardColor,22); setPadding(dp(13),dp(12),dp(13),dp(10)) }
            group.addView(LinearLayout(this@MainActivity).apply {
                orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL
                addView(ImageView(this@MainActivity).apply { setImageResource(R.drawable.ic_fluffy_calendar) },LinearLayout.LayoutParams(dp(34),dp(34)))
                addView(label(day,15f,Color.rgb(65,174,166),true).apply { setPadding(dp(8),0,0,0) })
            })
            items.forEach { task ->
                group.addView(label((if(task.isDone) "✓ " else "♡ ")+task.title+" · "+task.subject,13f,ink).apply { setPadding(0,dp(8),0,dp(3)) })
            }
            c.addView(spaced(group,9))
        }
        setContentView(root)
    }

    private fun flashcards() {
        val (root,c)=screen("بطاقات المراجعة")
        c.addView(button("‹ الرئيسية") { home() })
        c.addView(spaced(button("＋ بطاقة جديدة") { editFlashcard(null) },8))
        val cards=db.flashcards()
        if(cards.isEmpty()) c.addView(spaced(label("اصنعي بطاقات صغيرة للمراجعة السريعة 🩷",14f,muted),18))
        val grid=android.widget.GridLayout(this).apply { columnCount=2; useDefaultMargins=true }
        cards.forEach { item ->
            var flipped=false
            val tile=LinearLayout(this).apply {
                orientation=LinearLayout.VERTICAL
                background=android.graphics.drawable.GradientDrawable().apply {
                    setColor(if(darkMode()) Color.rgb(25,22,31) else Color.rgb(239,250,248))
                    cornerRadius=dp(24).toFloat()
                    setStroke(dp(1),if(darkMode()) Color.rgb(89,62,91) else Color.rgb(173,221,214))
                }
                elevation=dp(4).toFloat();setPadding(dp(12),dp(12),dp(12),dp(11));isClickable=true;isFocusable=true
            }
            tile.addView(ImageView(this).apply { setImageResource(R.drawable.ic_fluffy_cards);scaleType=ImageView.ScaleType.FIT_CENTER },LinearLayout.LayoutParams(dp(46),dp(46)))
            val face=label(item.front,14f,ink,true).apply { maxLines=5;setPadding(0,dp(9),0,dp(7)) }
            tile.addView(face)
            tile.addView(label("اضغطي لقلب البطاقة",10f,Color.rgb(72,174,164),true))
            tile.setOnClickListener {
                flipped=!flipped
                face.text=if(flipped) item.back else item.front
                tile.findViewWithTag<TextView>("flip_hint")?.text=if(flipped) "الإجابة · اضغطي للعودة" else "اضغطي لقلب البطاقة"
            }
            tile.getChildAt(2).tag="flip_hint"
            tile.addView(button("⋯") {
                AlertDialog.Builder(this@MainActivity, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setItems(arrayOf("عرض الإجابة","تعديل","حذف")) { _,which ->
                    when(which) {
                        0 -> AlertDialog.Builder(this@MainActivity, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle(item.front).setMessage(item.back).setPositiveButton("إغلاق",null).show()
                        1 -> editFlashcard(item)
                        2 -> AlertDialog.Builder(this@MainActivity, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setMessage("حذف البطاقة؟").setNegativeButton("إلغاء",null).setPositiveButton("حذف") { _,_ -> db.deleteFlashcard(item.id); flashcards() }.show()
                    }
                }.show()
            })
            grid.addView(tile,android.widget.GridLayout.LayoutParams().apply {
                width=0; height=dp(188); columnSpec=android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED,1f)
                setMargins(dp(4),dp(5),dp(4),dp(5))
            })
        }
        c.addView(spaced(grid,10))
        setContentView(root)
    }

    private fun editFlashcard(card: StudyFlashcard?) {
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(18), dp(8), dp(18), 0) }
        val front = EditText(this).apply { hint = "السؤال أو المصطلح"; setText(card?.front ?: "") }
        val back = EditText(this).apply { hint = "الإجابة أو التعريف"; minLines = 3; setText(card?.back ?: "") }
        box.addView(front); box.addView(back)
        AlertDialog.Builder(this, if(darkMode()) R.style.FluffyDialogDark else R.style.FluffyDialogLight).setTitle(if (card == null) "بطاقة جديدة" else "تعديل البطاقة").setView(box)
            .setNegativeButton("إلغاء", null).setPositiveButton("حفظ") { _, _ ->
                val q = front.text.toString().trim()
                val a = back.text.toString().trim()
                if (q.isNotEmpty() && a.isNotEmpty()) { db.saveFlashcard(card?.id, q, a); flashcards() }
                else toast("اكتبي السؤال والإجابة.")
            }.show()
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_LONG).show()
}
