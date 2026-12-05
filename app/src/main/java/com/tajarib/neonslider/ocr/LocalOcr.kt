package com.tajarib.neonslider.ocr

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import com.googlecode.tesseract.android.TessBaseAPI
import java.io.File
import kotlin.math.min

object LocalOcr {
    private fun prepareData(context: Context): File {
        val root = File(context.filesDir, "tesseract")
        val data = File(root, "tessdata")
        if (!data.exists()) data.mkdirs()
        for (language in listOf("ara", "eng", "fra")) {
            val target = File(data, "$language.traineddata")
            if (!target.exists() || target.length() < 100_000L) {
                try {
                    context.assets.open("tessdata/$language.traineddata").use { input ->
                        target.outputStream().use { output -> input.copyTo(output) }
                    }
                } catch (error: Exception) {
                    throw IllegalStateException("ملف اللغة $language غير مضمّن في نسخة التطبيق. أعيدي تثبيت آخر APK مبني.", error)
                }
            }
        }
        return root
    }

    private fun newEngine(context: Context): TessBaseAPI {
        val engine = TessBaseAPI()
        if (!engine.init(prepareData(context).absolutePath, "ara+eng+fra")) {
            engine.recycle()
            throw IllegalStateException("OCR language data could not be loaded")
        }
        engine.setPageSegMode(TessBaseAPI.PageSegMode.PSM_AUTO)
        return engine
    }

    fun recognize(context: Context, imageFile: File): Pair<String, Int> {
        require(imageFile.exists() && imageFile.length() > 0L) { "Image file is missing" }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(imageFile.absolutePath, bounds)
        var sample = 1
        while (bounds.outWidth / sample > 2800 || bounds.outHeight / sample > 2800) sample *= 2
        val bitmap = BitmapFactory.decodeFile(imageFile.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw IllegalArgumentException("Cannot decode image")
        return try { recognizeBitmap(context, bitmap) } finally { bitmap.recycle() }
    }

    private fun recognizeBitmap(context: Context, bitmap: Bitmap): Pair<String, Int> {
        val engine = newEngine(context)
        try {
            engine.setImage(bitmap)
            return engine.getUTF8Text().orEmpty().trim() to engine.meanConfidence().coerceIn(0, 100)
        } finally { engine.recycle() }
    }

    fun recognizePdf(context: Context, pdfFile: File): Pair<String, Int> {
        require(pdfFile.exists() && pdfFile.length() > 0L) { "PDF file is missing" }
        val descriptor = ParcelFileDescriptor.open(pdfFile, ParcelFileDescriptor.MODE_READ_ONLY)
        val renderer = PdfRenderer(descriptor)
        val engine = newEngine(context)
        val pageTexts = mutableListOf<String>()
        val confidences = mutableListOf<Int>()
        try {
            for (index in 0 until renderer.pageCount) {
                val page = renderer.openPage(index)
                val scale = min(2200f / page.width, 2200f / page.height).coerceAtMost(2f)
                val bitmap = Bitmap.createBitmap((page.width * scale).toInt().coerceAtLeast(1), (page.height * scale).toInt().coerceAtLeast(1), Bitmap.Config.ARGB_8888)
                try {
                    page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    engine.setImage(bitmap)
                    val text = engine.getUTF8Text().orEmpty().trim()
                    if (text.isNotBlank()) pageTexts += "— الصفحة " + (index + 1) + " —\n" + text
                    confidences += engine.meanConfidence().coerceIn(0, 100)
                } finally {
                    bitmap.recycle()
                    page.close()
                }
            }
            return pageTexts.joinToString("\n\n") to if (confidences.isEmpty()) 0 else confidences.average().toInt()
        } finally {
            engine.recycle()
            renderer.close()
            descriptor.close()
        }
    }
}
