package com.tajarib.neonslider

import android.app.Activity
import android.os.Bundle
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView
import android.view.Gravity
import android.graphics.Color
import java.net.URLEncoder

class TranslationActivity : Activity() {
    companion object {
        const val EXTRA_TEXT = "translation_text"
        const val EXTRA_PROVIDER = "translation_provider"
    }
    private lateinit var web: WebView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val source = intent.getStringExtra(EXTRA_TEXT).orEmpty()
        val provider = intent.getIntExtra(EXTRA_PROVIDER, 0)
        val encoded = URLEncoder.encode(source, "UTF-8")
        val url = when (provider) {
            1 -> "https://www.deepl.com/translator#auto/ar/" + encoded
            2 -> "https://www.bing.com/translator?from=auto&to=ar&text=" + encoded
            else -> "https://translate.google.com/?sl=auto&tl=ar&text=" + encoded + "&op=translate"
        }
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Color.rgb(255, 232, 242)) }
        val header = TextView(this).apply {
            text = "الترجمة · اضغطي رجوع للعودة إلى الورقة"
            textSize = 15f
            setTextColor(Color.rgb(91, 67, 91))
            gravity = Gravity.CENTER
            setPadding(12, 16, 12, 16)
        }
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            webViewClient = WebViewClient()
            webChromeClient = WebChromeClient()
        }
        root.addView(header, LinearLayout.LayoutParams(-1, -2))
        root.addView(web, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(root)
        if (source.isNotBlank()) web.loadUrl(url)
    }

    override fun onBackPressed() {
        if (::web.isInitialized && web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }
}
