package com.tajarib.neonslider

import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Bundle
import android.view.Gravity
import android.widget.*
import android.graphics.Color
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URLEncoder
import java.net.URL
import java.io.OutputStreamWriter

class TranslationActivity : Activity() {
    companion object {
        const val EXTRA_TEXT = "translation_text"
        const val EXTRA_PROVIDER = "translation_provider"
    }
    private lateinit var source: EditText
    private lateinit var result: EditText
    private lateinit var status: TextView
    private var provider = 0
    private val prefs by lazy { getSharedPreferences("translation_keys", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        provider = intent.getIntExtra(EXTRA_PROVIDER, 0)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(18, 14, 18, 14)
            setBackgroundColor(Color.rgb(255,232,242))
        }
        root.addView(TextView(this).apply {
            text = "ترجمة النص كاملًا داخل التطبيق ✨"
            textSize = 20f; setTextColor(Color.rgb(91,67,91)); gravity = Gravity.CENTER
        })
        val providers = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        listOf("Google", "DeepL", "Microsoft").forEachIndexed { index, name ->
            val b = Button(this).apply { text = name; isAllCaps = false }
            b.setOnClickListener { provider = index; translate() }
            providers.addView(b, LinearLayout.LayoutParams(0,-2,1f))
        }
        root.addView(providers)
        root.addView(TextView(this).apply { text = "النص الأصلي · يرسل كسياق كامل"; setTextColor(Color.DKGRAY) })
        source = EditText(this).apply {
            setText(intent.getStringExtra(EXTRA_TEXT).orEmpty())
            minLines = 5; gravity = Gravity.TOP; setTextColor(Color.BLACK); setBackgroundColor(Color.WHITE)
        }
        root.addView(source, LinearLayout.LayoutParams(-1,0,1f))
        val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        actions.addView(Button(this).apply { text = "ترجمة"; isAllCaps = false; setOnClickListener { translate() } }, LinearLayout.LayoutParams(0,-2,1f))
        actions.addView(Button(this).apply { text = "مفاتيح الخدمات"; isAllCaps = false; setOnClickListener { editKeys() } }, LinearLayout.LayoutParams(0,-2,1f))
        root.addView(actions)
        status = TextView(this).apply { text = "اختاري خدمة ثم اضغطي ترجمة"; setTextColor(Color.DKGRAY); gravity = Gravity.CENTER }
        root.addView(status)
        result = EditText(this).apply {
            hint = "ستظهر الترجمة هنا"; minLines = 6; gravity = Gravity.TOP
            setTextColor(Color.BLACK); setBackgroundColor(Color.WHITE)
        }
        root.addView(result, LinearLayout.LayoutParams(-1,0,1f))
        val footer = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        footer.addView(Button(this).apply {
            text = "نسخ الترجمة"; isAllCaps = false
            setOnClickListener {
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("translation", result.text.toString()))
                Toast.makeText(this@TranslationActivity,"تم نسخ الترجمة",Toast.LENGTH_SHORT).show()
            }
        }, LinearLayout.LayoutParams(0,-2,1f))
        footer.addView(Button(this).apply { text = "إعادة من الأصل"; isAllCaps = false; setOnClickListener { translate() } }, LinearLayout.LayoutParams(0,-2,1f))
        root.addView(footer)
        setContentView(root)
    }

    private fun editKeys() {
        val labels = arrayOf("Google Cloud API Key", "DeepL API Key", "Microsoft Translator Key", "Microsoft Region")
        val keys = arrayOf("google", "deepl", "microsoft", "region")
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(16,8,16,0) }
        val fields = keys.mapIndexed { i, key ->
            val edit = EditText(this).apply {
                hint = labels[i]; setText(prefs.getString(key,""))
                if (i != 3) inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
                setSingleLine(true)
            }
            box.addView(edit); edit
        }
        AlertDialog.Builder(this).setTitle("إعداد مفاتيح الترجمة الرسمية")
            .setMessage("أدخلي مفاتيح API الخاصة بك. لا يتم فتح مواقع الترجمة.")
            .setView(box).setNegativeButton("إلغاء",null)
            .setPositiveButton("حفظ") { _, _ ->
                prefs.edit().apply { keys.forEachIndexed { i,k -> putString(k,fields[i].text.toString().trim()) } }.apply()
                Toast.makeText(this,"حُفظت الإعدادات على الهاتف",Toast.LENGTH_SHORT).show()
            }.show()
    }

    private fun translate() {
        val text = source.text.toString().trim()
        if (text.isBlank()) { status.text = "لا يوجد نص لترجمته"; return }
        val key = when(provider) { 1 -> "deepl"; 2 -> "microsoft"; else -> "google" }
        if (prefs.getString(key,"").isNullOrBlank()) {
            status.text = "أضيفي مفتاح الخدمة من «مفاتيح الخدمات» أولًا"; editKeys(); return
        }
        status.text = "جارٍ إرسال النص كاملًا وترجمته…"; result.setText("")
        Thread {
            val outcome = runCatching { when(provider) { 1 -> translateDeepL(text); 2 -> translateMicrosoft(text); else -> translateGoogle(text) } }
            runOnUiThread {
                outcome.onSuccess { result.setText(it); status.text = "اكتملت الترجمة · " + providerName() }
                    .onFailure { status.text = "تعذّرت الترجمة: " + (it.message ?: "تحققي من الاتصال والمفتاح") }
            }
        }.start()
    }

    private fun providerName() = arrayOf("Google Translate","DeepL","Microsoft Translator")[provider.coerceIn(0,2)]
    private fun request(url: String, method: String, headers: Map<String,String>, body: String): String {
        val c = URL(url).openConnection() as HttpURLConnection
        c.requestMethod = method; c.connectTimeout = 20000; c.readTimeout = 30000
        headers.forEach { (k,v) -> c.setRequestProperty(k,v) }
        c.doOutput = true
        OutputStreamWriter(c.outputStream, Charsets.UTF_8).use { it.write(body) }
        val stream = if (c.responseCode in 200..299) c.inputStream else c.errorStream
        val response = stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        if (c.responseCode !in 200..299) throw IllegalStateException("HTTP " + c.responseCode + ": " + response)
        c.disconnect(); return response
    }
    private fun translateGoogle(text: String): String {
        val key = prefs.getString("google","")!!
        val json = JSONObject().put("q",text).put("target","ar").put("format","text")
        val response = JSONObject(request("https://translation.googleapis.com/language/translate/v2?key="+URLEncoder.encode(key,"UTF-8"),
            "POST",mapOf("Content-Type" to "application/json"),json.toString()))
        return response.getJSONObject("data").getJSONArray("translations").getJSONObject(0).getString("translatedText")
    }
    private fun translateDeepL(text: String): String {
        val key = prefs.getString("deepl","")!!
        val host = if (key.endsWith(":fx")) "https://api-free.deepl.com" else "https://api.deepl.com"
        val body = "text="+URLEncoder.encode(text,"UTF-8")+"&target_lang=AR"
        val response = JSONObject(request(host+"/v2/translate","POST",
            mapOf("Authorization" to "DeepL-Auth-Key "+key,"Content-Type" to "application/x-www-form-urlencoded"),body))
        return response.getJSONArray("translations").getJSONObject(0).getString("text")
    }
    private fun translateMicrosoft(text: String): String {
        val key = prefs.getString("microsoft","")!!
        val region = prefs.getString("region","")!!
        val body = JSONArray().put(JSONObject().put("Text",text)).toString()
        val headers = mutableMapOf("Ocp-Apim-Subscription-Key" to key,"Content-Type" to "application/json; charset=UTF-8")
        if (region.isNotBlank()) headers["Ocp-Apim-Subscription-Region"] = region
        return JSONArray(request("https://api.cognitive.microsofttranslator.com/translate?api-version=3.0&to=ar","POST",headers,body))
            .getJSONObject(0).getJSONArray("translations").getJSONObject(0).getString("text")
    }
}
