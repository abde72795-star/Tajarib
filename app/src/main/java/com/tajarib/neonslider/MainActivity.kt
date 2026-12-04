package com.tajarib.neonslider

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.animation.AccelerateDecelerateInterpolator
import android.view.animation.ScaleAnimation
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.FileProvider
import java.io.File

class MainActivity : Activity() {
    private val pink = Color.rgb(255, 226, 239)
    private val ink = Color.rgb(91, 67, 91)
    private val teal = Color.rgb(111, 207, 201)
    private var photoUri: Uri? = null
    private var documentUri: Uri? = null
    private var providerMenu: LinearLayout? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.rgb(255, 239, 246)
        window.navigationBarColor = Color.rgb(255, 239, 246)
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        showHome()
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun rounded(color: Int, radius: Int = 24, stroke: Int? = null) =
        android.graphics.drawable.GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(radius).toFloat()
            if (stroke != null) setStroke(dp(1), stroke)
        }

    private fun label(text: String, size: Float, color: Int = ink, bold: Boolean = false): TextView =
        TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(color)
            typeface = Typeface.create("sans-serif-rounded", if (bold) Typeface.BOLD else Typeface.NORMAL)
            gravity = Gravity.CENTER_VERTICAL
        }

    private fun card(title: String, subtitle: String, emoji: String, action: () -> Unit): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(Color.WHITE, 25, Color.rgb(249, 211, 229))
            setPadding(dp(16), dp(15), dp(16), dp(15))
            isClickable = true
            isFocusable = true
            setOnClickListener { action() }
        }
        box.addView(label(emoji, 28f))
        box.addView(label(title, 16f, ink, true).apply { setPadding(0, dp(7), 0, 0) })
        box.addView(label(subtitle, 12f, Color.rgb(151, 126, 148)).apply { setPadding(0, dp(3), 0, 0) })
        return box
    }

    private fun showHome() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(pink)
        }
        val scroll = ScrollView(this)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(20), dp(20), dp(28))
        }
        content.addView(label("صباح الورد 🌷", 27f, ink, true))
        content.addView(label("أنا هنا لأرتّب يومك وأساعدك ✨", 15f, Color.rgb(143, 111, 139)).apply {
            setPadding(0, dp(5), 0, dp(18))
        })

        val welcome = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(Color.rgb(255, 248, 251), 28, Color.rgb(244, 190, 218))
            setPadding(dp(18), dp(17), dp(18), dp(17))
        }
        welcome.addView(label("🧸  رفيقتك الدراسية", 19f, ink, true))
        welcome.addView(label("صوّري ورقة أو أخبريني بما تريدين، وسأساعدك في تنظيمها.", 14f, Color.rgb(128, 104, 128)).apply {
            setPadding(0, dp(8), 0, 0)
        })
        content.addView(welcome)

        content.addView(label("ماذا ننجز اليوم؟", 19f, ink, true).apply { setPadding(0, dp(23), 0, dp(12)) })
        val row1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        row1.addView(card("تصوير ورقة", "كتاب أو كراس", "📸") { openCamera() }, LinearLayout.LayoutParams(0, dp(138), 1f))
        row1.addView(View(this), LinearLayout.LayoutParams(dp(10), 1))
        row1.addView(card("اختيار صورة", "من ألبومك", "🖼️") { openGallery() }, LinearLayout.LayoutParams(0, dp(138), 1f))
        content.addView(row1)

        content.addView(label("مساحتي الدراسية", 19f, ink, true).apply { setPadding(0, dp(23), 0, dp(12)) })
        val row2 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        row2.addView(card("جدولي", "حصصي وأيامي", "🗓️") { toast("قسم الجدول الدراسي ضمن مراحل التطوير القادمة 🌸") }, LinearLayout.LayoutParams(0, dp(138), 1f))
        row2.addView(View(this), LinearLayout.LayoutParams(dp(10), 1))
        row2.addView(card("واجباتي", "مهامي ومواعيدي", "📝") { toast("قسم الواجبات والتذكيرات ضمن مراحل التطوير القادمة 💗") }, LinearLayout.LayoutParams(0, dp(138), 1f))
        content.addView(row2)

        val row3 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, dp(10), 0, 0)
        }
        row3.addView(card("دفتر ملاحظاتي", "دروسي وملخصاتي", "📚") { toast("مكتبة الدروس قيد الإضافة 🌷") }, LinearLayout.LayoutParams(0, dp(138), 1f))
        row3.addView(View(this), LinearLayout.LayoutParams(dp(10), 1))
        row3.addView(card("تذكيراتي", "لا أنسى شيئًا", "🔔") { toast("التذكيرات الذكية قيد الإضافة ✨") }, LinearLayout.LayoutParams(0, dp(138), 1f))
        content.addView(row3)

        content.addView(label("كل شيء يبدأ بخطوة صغيرة، وأنا معكِ 💕", 13f, Color.rgb(153, 117, 148)).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(24), 0, 0)
        })
        scroll.addView(content)
        root.addView(scroll)
        setContentView(root)
    }

    private fun openCamera() {
        try {
            val dir = File(cacheDir, "captures").apply { mkdirs() }
            val file = File(dir, "study_${System.currentTimeMillis()}.jpg")
            photoUri = FileProvider.getUriForFile(this, "$packageName.provider", file)
            val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
                putExtra(MediaStore.EXTRA_OUTPUT, photoUri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            }
            startActivityForResult(intent, REQ_CAMERA)
        } catch (e: Exception) {
            toast("تعذّر فتح الكاميرا، جرّبي اختيار صورة من الألبوم 🌸")
        }
    }

    private fun openGallery() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "image/*"
        }
        startActivityForResult(intent, REQ_GALLERY)
    }

    @Deprecated("Legacy activity result API used for broad device compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) return
        val uri = when (requestCode) {
            REQ_CAMERA -> photoUri
            REQ_GALLERY -> data?.data
            else -> null
        }
        if (uri != null) showDocument(uri)
    }

    private fun showDocument(uri: Uri) {
        documentUri = uri
        val root = FrameLayout(this).apply { setBackgroundColor(Color.rgb(255, 239, 246)) }
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(90))
        }
        val top = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val back = label("‹", 34f, ink, true).apply {
            gravity = Gravity.CENTER
            setOnClickListener { showHome() }
        }
        top.addView(back, LinearLayout.LayoutParams(dp(48), dp(48)))
        top.addView(label("صورتك الجميلة 🌸", 19f, ink, true))
        column.addView(top)
        column.addView(label("احتفظنا بالأصل كما هو. يمكنكِ متابعة المعالجة لاحقًا.", 13f, Color.rgb(145, 118, 140)).apply {
            setPadding(dp(4), 0, 0, dp(12))
        })
        val image = ImageView(this).apply {
            setImageURI(uri)
            scaleType = ImageView.ScaleType.FIT_CENTER
            background = rounded(Color.WHITE, 22, Color.rgb(246, 205, 226))
            clipToOutline = true
            adjustViewBounds = true
        }
        column.addView(image, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        root.addView(column, FrameLayout.LayoutParams(-1, -1))

        val translate = TextView(this).apply {
            text = "🌷  ترجمة"
            textSize = 16f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            background = rounded(Color.rgb(225, 133, 180), 28)
            elevation = dp(8).toFloat()
            setPadding(dp(18), dp(13), dp(18), dp(13))
            setOnClickListener { toggleProviderMenu(root, this) }
        }
        root.addView(translate, FrameLayout.LayoutParams(-2, dp(52), Gravity.BOTTOM or Gravity.END).apply {
            setMargins(0, 0, dp(18), dp(20))
        })
        setContentView(root)
    }

    private fun toggleProviderMenu(root: FrameLayout, anchor: View) {
        providerMenu?.let {
            root.removeView(it)
            providerMenu = null
            return
        }
        val menu = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = rounded(Color.rgb(255, 250, 253), 25, Color.rgb(242, 190, 218))
            elevation = dp(10).toFloat()
            setPadding(dp(7), dp(7), dp(7), dp(7))
        }
        listOf("🌐 Google", "💠 DeepL", "🪟 Microsoft").forEach { provider ->
            val item = TextView(this).apply {
                text = provider
                textSize = 12f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(ink)
                gravity = Gravity.CENTER
                background = rounded(Color.rgb(255, 232, 243), 18)
                setPadding(dp(10), dp(12), dp(10), dp(12))
                setOnClickListener {
                    providerMenu?.let { root.removeView(it) }
                    providerMenu = null
                    toast("تم اختيار $provider. ربط خدمة الترجمة ومعالجة OCR يأتي في المرحلة التالية.")
                }
            }
            menu.addView(item, LinearLayout.LayoutParams(0, dp(46), 1f).apply {
                setMargins(dp(3), 0, dp(3), 0)
            })
        }
        val lp = FrameLayout.LayoutParams(dp(300), dp(60), Gravity.BOTTOM or Gravity.END).apply {
            setMargins(0, 0, dp(14), dp(82))
        }
        root.addView(menu, lp)
        providerMenu = menu
        menu.startAnimation(ScaleAnimation(0.72f, 1f, 0.72f, 1f, dp(280).toFloat(), dp(60).toFloat()).apply {
            duration = 220
            interpolator = AccelerateDecelerateInterpolator()
        })
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_LONG).show()

    companion object {
        private const val REQ_CAMERA = 41
        private const val REQ_GALLERY = 42
    }
}
