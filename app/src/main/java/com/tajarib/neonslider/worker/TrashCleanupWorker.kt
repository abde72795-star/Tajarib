package com.tajarib.neonslider.worker

import android.content.Context
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.tajarib.neonslider.data.StudyDatabase
import java.io.File

class TrashCleanupWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result = try {
        val db = StudyDatabase(applicationContext)
        val cutoff = System.currentTimeMillis() - 48L * 60L * 60L * 1000L
        db.expired(cutoff).forEach { (id, path) ->
            runCatching { File(path).delete() }
            db.purge(id)
        }
        db.close()
        Result.success()
    } catch (_: Exception) {
        Result.retry()
    }
    companion object { const val UNIQUE_NAME = "study_assistant_trash_cleanup" }
}
