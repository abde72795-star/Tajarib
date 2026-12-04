package com.tajarib.neonslider.worker

import android.content.Context
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.tajarib.neonslider.data.StudyDatabase
import java.io.File

class TrashCleanupWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        val db = StudyDatabase(applicationContext)
        return try {
            val cutoff = System.currentTimeMillis() - 48L * 60L * 60L * 1000L
            var failed = false
            db.expired(cutoff).forEach { (id, path) ->
                val file = File(path)
                val removed = !file.exists() || runCatching { file.delete() }.getOrDefault(false)
                if (removed && !file.exists()) db.purge(id) else failed = true
            }
            if (failed) Result.retry() else Result.success()
        } catch (_: Exception) { Result.retry() }
        finally { db.close() }
    }
    companion object { const val UNIQUE_NAME = "study_assistant_trash_cleanup" }
}
