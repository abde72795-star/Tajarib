package com.tajarib.neonslider

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import android.view.Gravity
import android.widget.*
import java.io.File

class VaultActivity : Activity() {
    private var preview: File? = null
    private var video: VideoView? = null
    private var exportFile: File? = null
    private var reauthenticateOnReturn = false
    private val questions = arrayOf("كم ناتج 7 × 8؟", "ما نصف العدد 90؟", "كم ضلعًا للمثلث؟", "ما ناتج 12 + 15؟")
    private val answers = arrayOf("56", "45", "3", "27")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        puzzle()
    }

    private fun puzzle() {
        val index = (System.currentTimeMillis() % questions.size).toInt()
        val input = EditText(this).apply { hint = "اكتبي جوابك…" }
        AlertDialog.Builder(this).setTitle("🐰 سؤال الأرنب السري")
            .setMessage(questions[index] + "\nللدخول اكتبي العبارة السرية: افتح يا سمسم")
            .setView(input).setNegativeButton("إغلاق") { _, _ -> finish() }
            .setPositiveButton("إرسال") { _, _ ->
                if (input.text.toString().trim() == "افتح يا سمسم") screen()
                else {
                    Toast.makeText(this, "إجابة المسألة: " + answers[index] + " ✨", Toast.LENGTH_LONG).show()
                    finish()
                }
            }.setOnCancelListener { finish() }.show()
    }

    private fun screen() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(16,12,16,16)
            setBackgroundColor(Color.rgb(255,232,242))
        }
        root.addView(TextView(this).apply {
            text = "خزانة الأرنب 🐰"; textSize = 22f; gravity = Gravity.CENTER
            setTextColor(Color.rgb(91,67,91))
        })
        root.addView(Button(this).apply {
            text = "＋ إضافة صورة أو فيديو"; isAllCaps = false
            setOnClickListener {
                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE); type = "*/*"
                    putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("image/*","video/*"))
                }
                startActivityForResult(intent, 70)
            }
        })
        root.addView(TextView(this).apply {
            text = "الملفات محفوظة مشفّرة داخل مساحة التطبيق الخاصة."
            setTextColor(Color.DKGRAY); textSize = 12f
        })
        val scroll = ScrollView(this)
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val files = PrivateVault.directory(this).listFiles()?.filter { it.isFile && it.extension == "locked" }.orEmpty().sortedByDescending { it.name }
        if (files.isEmpty()) list.addView(TextView(this).apply { text = "الخزنة فارغة 💗"; setPadding(8,24,8,8) })
        files.forEach { file ->
            val name = file.name.substringAfter("_").removeSuffix(".locked")
            list.addView(Button(this).apply {
                text = "♡  " + name; isAllCaps = false
                setOnClickListener { showFile(file) }
            })
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            row.addView(Button(this).apply {
                text = "استخراج"; isAllCaps = false
                setOnClickListener {
                    exportFile = file
                    val ext = name.substringAfterLast('.', "")
                    val mime = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: "*/*"
                    startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE); type = mime
                        putExtra(Intent.EXTRA_TITLE, name)
                    }, 71)
                }
            }, LinearLayout.LayoutParams(0,-2,1f))
            row.addView(Button(this).apply {
                text = "حذف"; isAllCaps = false
                setOnClickListener {
                    AlertDialog.Builder(this@VaultActivity).setMessage("حذف الملف المشفّر نهائيًا؟")
                        .setNegativeButton("إلغاء",null).setPositiveButton("حذف") { _,_ ->
                            PrivateVault.remove(file); screen()
                        }.show()
                }
            }, LinearLayout.LayoutParams(0,-2,1f))
            list.addView(row)
        }
        scroll.addView(list)
        root.addView(scroll, LinearLayout.LayoutParams(-1,0,1f))
        root.addView(Button(this).apply {
            text = "قفل الخزنة"; isAllCaps = false
            setOnClickListener { lock(); finish() }
        })
        setContentView(root)
    }

    private fun showFile(file: File) {
        runCatching {
            val name = file.name.substringAfter("_").removeSuffix(".locked")
            val temp = File(cacheDir, "vault_preview_" + System.currentTimeMillis() + "_" + name)
            PrivateVault.decrypt(file,temp)
            preview?.delete(); preview = temp
            val mime = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "")) ?: ""
            val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Color.BLACK) }
            root.addView(Button(this).apply {
                text = "‹ عودة للخزنة"; isAllCaps = false
                setOnClickListener { lock(); screen() }
            })
            if (mime.startsWith("video/")) {
                val player = VideoView(this); video = player
                root.addView(player, LinearLayout.LayoutParams(-1,0,1f))
                player.setVideoPath(temp.absolutePath)
                player.setOnPreparedListener { it.isLooping = true; player.start() }
            } else {
                root.addView(ImageView(this).apply {
                    setImageBitmap(BitmapFactory.decodeFile(temp.absolutePath))
                    scaleType = ImageView.ScaleType.FIT_CENTER
                }, LinearLayout.LayoutParams(-1,0,1f))
            }
            setContentView(root)
        }.onFailure { Toast.makeText(this,"تعذّر فتح الملف المشفّر",Toast.LENGTH_LONG).show() }
    }

    @Deprecated("Legacy result API retained for compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if (resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        try {
            if (requestCode == 70) {
                val name = displayName(uri) ?: ("media_" + System.currentTimeMillis())
                val input = contentResolver.openInputStream(uri) ?: error("Cannot open selected media")
                PrivateVault.encrypt(this,input,name)
                Toast.makeText(this,"تم تشفير الملف وإخفاؤه داخل الخزنة.",Toast.LENGTH_LONG).show()
                screen()
            } else if (requestCode == 71) {
                val file = exportFile ?: return
                val temp = File(cacheDir,"vault_export_" + System.currentTimeMillis())
                PrivateVault.decrypt(file,temp)
                val output = contentResolver.openOutputStream(uri) ?: error("Cannot export")
                output.use { out -> temp.inputStream().use { it.copyTo(out) } }
                temp.delete(); exportFile = null
                Toast.makeText(this,"تم استخراج النسخة إلى المكان المحدد.",Toast.LENGTH_LONG).show()
                screen()
            }
        } catch (_: Exception) {
            Toast.makeText(this,"تعذّر إكمال العملية.",Toast.LENGTH_LONG).show()
            screen()
        }
    }

    private fun displayName(uri: Uri): String? {
        var name: String? = null
        contentResolver.query(uri,arrayOf(OpenableColumns.DISPLAY_NAME),null,null,null)?.use { c ->
            if (c.moveToFirst()) name = c.getString(0)
        }
        return name
    }

    private fun lock() {
        runCatching { video?.stopPlayback() }; video = null
        preview?.delete(); preview = null
    }
    override fun onStop() {
        lock()
        reauthenticateOnReturn = !isFinishing
        super.onStop()
    }
    override fun onRestart() {
        super.onRestart()
        if (reauthenticateOnReturn) { reauthenticateOnReturn = false; puzzle() }
    }
    override fun onDestroy() { lock(); super.onDestroy() }
}
