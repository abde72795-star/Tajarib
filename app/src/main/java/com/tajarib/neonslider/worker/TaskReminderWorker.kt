package com.tajarib.neonslider.worker

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Worker
import androidx.work.WorkerParameters

class TaskReminderWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        val title = inputData.getString("title") ?: return Result.failure()
        val subject = inputData.getString("subject").orEmpty()
        val message = inputData.getString("message") ?: "تذكير بموعدك الدراسي"
        val id = inputData.getInt("notification_id", title.hashCode())
        return try {
            val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= 26) manager.createNotificationChannel(NotificationChannel("study_reminders", "تذكيرات الدراسة", NotificationManager.IMPORTANCE_DEFAULT))
            if (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(applicationContext, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) {
                val body = if (subject.isBlank()) message else "$message · $subject"
                val notification = NotificationCompat.Builder(applicationContext, "study_reminders")
                    .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(title).setContentText(body)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(body)).setAutoCancel(true)
                    .setPriority(NotificationCompat.PRIORITY_DEFAULT).build()
                NotificationManagerCompat.from(applicationContext).notify(id, notification)
            }
            Result.success()
        } catch (_: SecurityException) { Result.success() }
        catch (_: Exception) { Result.retry() }
    }
}
