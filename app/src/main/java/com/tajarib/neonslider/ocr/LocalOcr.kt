package com.tajarib.neonslider.ocr

import android.content.Context
import android.graphics.BitmapFactory
import com.googlecode.tesseract.android.TessBaseAPI
import java.io.File

object LocalOcr {
    fun recognize(context: Context, imageFile: File): Pair<String, Int> {
        require(imageFile.exists() && imageFile.length() > 0L) { "Image file is missing" }
        val root = File(context.filesDir, "tesseract")
        val data = File(root, "tessdata")
        if (!data.exists()) data.mkdirs()
        val languages = listOf("ara", "eng", "fra")
        for (language in languages) {
            val target = File(data, "$language.traineddata")
            if (!target.exists() || target.length() == 0L) {
                context.assets.open("tessdata/$language.traineddata").use { input ->
                    target.outputStream().use { output -> input.copyTo(output) }
                }
            }
        }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(imageFile.absolutePath, bounds)
        var sample = 1
        while (bounds.outWidth / sample > 2800 || bounds.outHeight / sample > 2800) sample *= 2
        val bitmap = BitmapFactory.decodeFile(imageFile.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw IllegalArgumentException("Cannot decode image")
        val engine = TessBaseAPI()
        try {
            check(engine.init(root.absolutePath, "ara+eng+fra")) { "OCR language data could not be loaded" }
            engine.setPageSegMode(TessBaseAPI.PageSegMode.PSM_AUTO)
            engine.setImage(bitmap)
            val text = engine.getUTF8Text().orEmpty().trim()
            return text to engine.meanConfidence().coerceIn(0, 100)
        } finally {
            engine.recycle()
            bitmap.recycle()
        }
    }
}
