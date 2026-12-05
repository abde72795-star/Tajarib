package com.tajarib.neonslider

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * Uses public, no-key cloud translation endpoints. These are free web-facing
 * endpoints, not paid vendor API subscriptions; providers may change limits.
 */
object FreeCloudTranslator {
    fun translate(text: String, engine: Int): String {
        require(text.isNotBlank()) { "Empty text" }
        require(text.length <= 12000) { "Text is too long for one free request" }
        return when (engine) {
            0 -> googleWeb(text)
            1 -> deepLWeb(text)
            else -> microsoftWeb(text)
        }.trim().also { require(it.isNotBlank()) { "Empty translation" } }
    }

    private fun get(url: String): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        connection.requestMethod = "GET"
        connection.connectTimeout = 15000
        connection.readTimeout = 25000
        connection.setRequestProperty("User-Agent", "TajaribStudyAssistant/1.0")
        return try {
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val body = stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            body
        } finally { connection.disconnect() }
    }

    private fun googleWeb(text: String): String {
        val query = URLEncoder.encode(text, "UTF-8")
        val json = JSONArray(get("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=ar&dt=t&q=$query"))
        val chunks = json.getJSONArray(0)
        return buildString {
            for (i in 0 until chunks.length()) {
                val chunk = chunks.optJSONArray(i) ?: continue
                append(chunk.optString(0))
            }
        }
    }


    // Unofficial public DeepL web endpoint; no API key. Availability and limits are controlled by DeepL.
    private fun deepLWeb(text: String): String {
        val connection = URL("https://oneshot-free.www.deepl.com/v1/translate").openConnection() as HttpURLConnection
        connection.requestMethod = "POST"
        connection.connectTimeout = 18000
        connection.readTimeout = 30000
        connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36")
        connection.setRequestProperty("Accept", "application/json")
        connection.setRequestProperty("Content-Type", "application/json; charset=UTF-8")
        connection.doOutput = true
        val pieces = text.chunked(4500)
        val textArray = JSONArray().apply { pieces.forEach { put(it) } }
        val payload = JSONObject().put("text", textArray).put("target_lang", "AR").toString()
        return try {
            connection.outputStream.use { it.write(payload.toByteArray(Charsets.UTF_8)) }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val response = stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            if (code !in 200..299) throw IllegalStateException("DeepL غير متاح حاليًا (HTTP $code). قد يكون هناك حظر مؤقت أو حد للطلبات.")
            val translated = JSONObject(response).getJSONArray("translations")
            (0 until translated.length()).joinToString("") { translated.getJSONObject(it).getString("text") }
        } finally { connection.disconnect() }
    }

    private fun microsoftWeb(text: String): String {
        val connection = URL("https://www.bing.com/ttranslatev3?isVertical=1&IG=0&IID=translator.5028.1").openConnection() as HttpURLConnection
        connection.requestMethod = "POST"
        connection.connectTimeout = 15000
        connection.readTimeout = 25000
        connection.setRequestProperty("User-Agent", "Mozilla/5.0")
        connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        connection.setRequestProperty("Origin", "https://www.bing.com")
        connection.setRequestProperty("Referer", "https://www.bing.com/translator")
        connection.doOutput = true
        val body = "fromLang=auto&to=ar&text=" + URLEncoder.encode(text, "UTF-8")
        return try {
            connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val response = stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            if (code !in 200..299) throw IllegalStateException("Bing HTTP $code")
            JSONArray(response).getJSONObject(0).getJSONArray("translations").getJSONObject(0).getString("text")
        } finally { connection.disconnect() }
    }

    private fun myMemory(text: String): String {
        val query = URLEncoder.encode(text, "UTF-8")
        val json = JSONObject(get("https://api.mymemory.translated.net/get?q=$query&langpair=aut%7Car"))
        val response = json.getJSONObject("responseData")
        val translated = response.optString("translatedText")
        if (json.optInt("responseStatus", 200) !in 200..299) throw IllegalStateException("MyMemory limit or error")
        return translated
    }

    private fun lingva(text: String): String {
        val query = URLEncoder.encode(text, "UTF-8")
        val hosts = listOf("https://lingva.ml", "https://lingva.thedaviddelta.com")
        var last: Exception? = null
        for (host in hosts) {
            try {
                val json = JSONObject(get("$host/api/v1/auto/ar/$query"))
                return json.getString("translation")
            } catch (error: Exception) { last = error }
        }
        throw last ?: IllegalStateException("Lingva unavailable")
    }
}
