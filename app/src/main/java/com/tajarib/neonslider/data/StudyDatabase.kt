package com.tajarib.neonslider.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class StudyDocument(val id: Long, val title: String, val path: String, val mimeType: String, val createdAt: Long)
data class StudyTask(val id: Long, val title: String, val subject: String, val dueAt: Long, val isDone: Boolean)
data class StudyNote(val id: Long, val title: String, val body: String, val updatedAt: Long)
data class StudyFlashcard(val id: Long, val front: String, val back: String, val updatedAt: Long)
data class TimetableEntry(val id: Long, val dayOfWeek: Int, val subject: String, val startMinute: Int, val endMinute: Int)

class StudyDatabase(context: Context) : SQLiteOpenHelper(context.applicationContext, "study_assistant.db", null, 5) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE documents (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, path TEXT NOT NULL UNIQUE, mime_type TEXT NOT NULL, created_at INTEGER NOT NULL, deleted_at INTEGER)")
        db.execSQL("CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', due_at INTEGER NOT NULL, is_done INTEGER NOT NULL DEFAULT 0)")
        db.execSQL("CREATE INDEX idx_documents_deleted ON documents(deleted_at)")
        db.execSQL("CREATE INDEX idx_tasks_due ON tasks(due_at)")
        db.execSQL("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, updated_at INTEGER NOT NULL)")
        db.execSQL("CREATE INDEX idx_notes_updated ON notes(updated_at)")
        db.execSQL("CREATE TABLE document_results (document_id INTEGER PRIMARY KEY, ocr_text TEXT NOT NULL, confidence INTEGER NOT NULL, created_at INTEGER NOT NULL)")
        db.execSQL("CREATE TABLE flashcards (id INTEGER PRIMARY KEY AUTOINCREMENT, front TEXT NOT NULL, back TEXT NOT NULL, updated_at INTEGER NOT NULL)")
        db.execSQL("CREATE TABLE timetable (id INTEGER PRIMARY KEY AUTOINCREMENT, day_of_week INTEGER NOT NULL, subject TEXT NOT NULL, start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL)")
    }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, updated_at INTEGER NOT NULL)")
            db.execSQL("CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at)")
        }
        if (oldVersion < 3) {
            db.execSQL("CREATE TABLE IF NOT EXISTS document_results (document_id INTEGER PRIMARY KEY, ocr_text TEXT NOT NULL, confidence INTEGER NOT NULL, created_at INTEGER NOT NULL)")
        }
        if (oldVersion < 4) {
            db.execSQL("CREATE TABLE IF NOT EXISTS flashcards (id INTEGER PRIMARY KEY AUTOINCREMENT, front TEXT NOT NULL, back TEXT NOT NULL, updated_at INTEGER NOT NULL)")
        }
        if (oldVersion < 5) {
            db.execSQL("CREATE TABLE IF NOT EXISTS timetable (id INTEGER PRIMARY KEY AUTOINCREMENT, day_of_week INTEGER NOT NULL, subject TEXT NOT NULL, start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL)")
        }
    }

    fun addDocument(title: String, path: String, mime: String, created: Long): Long {
        val values = ContentValues().apply {
            put("title", title); put("path", path); put("mime_type", mime); put("created_at", created)
        }
        return writableDatabase.insertOrThrow("documents", null, values)
    }

    fun documents(trash: Boolean = false): List<StudyDocument> {
        val result = mutableListOf<StudyDocument>()
        val condition = if (trash) "deleted_at IS NOT NULL" else "deleted_at IS NULL"
        readableDatabase.query("documents", null, condition, null, null, null, "created_at DESC").use { c ->
            while (c.moveToNext()) result += StudyDocument(
                c.getLong(c.getColumnIndexOrThrow("id")),
                c.getString(c.getColumnIndexOrThrow("title")),
                c.getString(c.getColumnIndexOrThrow("path")),
                c.getString(c.getColumnIndexOrThrow("mime_type")),
                c.getLong(c.getColumnIndexOrThrow("created_at"))
            )
        }
        return result
    }

    fun trash(id: Long) {
        writableDatabase.update("documents", ContentValues().apply { put("deleted_at", System.currentTimeMillis()) },
            "id=? AND deleted_at IS NULL", arrayOf(id.toString()))
    }
    fun restore(id: Long) {
        writableDatabase.update("documents", ContentValues().apply { putNull("deleted_at") }, "id=?", arrayOf(id.toString()))
    }
    fun expired(cutoff: Long): List<Pair<Long, String>> {
        val result = mutableListOf<Pair<Long, String>>()
        readableDatabase.query("documents", arrayOf("id", "path"), "deleted_at IS NOT NULL AND deleted_at<=?",
            arrayOf(cutoff.toString()), null, null, null).use { c ->
            while (c.moveToNext()) result += c.getLong(0) to c.getString(1)
        }
        return result
    }
    fun purge(id: Long) {
        writableDatabase.beginTransaction()
        try {
            writableDatabase.delete("document_results", "document_id=?", arrayOf(id.toString()))
            writableDatabase.delete("documents", "id=? AND deleted_at IS NOT NULL", arrayOf(id.toString()))
            writableDatabase.setTransactionSuccessful()
        } finally { writableDatabase.endTransaction() }
    }

    fun addTask(title: String, subject: String, due: Long): Long {
        val v = ContentValues().apply { put("title", title); put("subject", subject); put("due_at", due); put("is_done", 0) }
        return writableDatabase.insertOrThrow("tasks", null, v)
    }
    fun tasks(): List<StudyTask> {
        val result = mutableListOf<StudyTask>()
        readableDatabase.query("tasks", null, null, null, null, null, "is_done ASC, due_at ASC").use { c ->
            while (c.moveToNext()) result += StudyTask(
                c.getLong(c.getColumnIndexOrThrow("id")),
                c.getString(c.getColumnIndexOrThrow("title")),
                c.getString(c.getColumnIndexOrThrow("subject")),
                c.getLong(c.getColumnIndexOrThrow("due_at")),
                c.getInt(c.getColumnIndexOrThrow("is_done")) == 1
            )
        }
        return result
    }
    fun setDone(id: Long, done: Boolean) {
        writableDatabase.update("tasks", ContentValues().apply { put("is_done", if (done) 1 else 0) }, "id=?", arrayOf(id.toString()))
    }
    fun deleteTask(id: Long) { writableDatabase.delete("tasks", "id=?", arrayOf(id.toString())) }

    fun saveNote(id: Long?, title: String, body: String): Long {
        val values = ContentValues().apply { put("title", title); put("body", body); put("updated_at", System.currentTimeMillis()) }
        return if (id == null) writableDatabase.insertOrThrow("notes", null, values) else {
            writableDatabase.update("notes", values, "id=?", arrayOf(id.toString())); id
        }
    }
    fun notes(): List<StudyNote> {
        val result = mutableListOf<StudyNote>()
        readableDatabase.query("notes", null, null, null, null, null, "updated_at DESC").use { c ->
            while (c.moveToNext()) result += StudyNote(c.getLong(c.getColumnIndexOrThrow("id")), c.getString(c.getColumnIndexOrThrow("title")), c.getString(c.getColumnIndexOrThrow("body")), c.getLong(c.getColumnIndexOrThrow("updated_at")))
        }
        return result
    }
    fun deleteNote(id: Long) { writableDatabase.delete("notes", "id=?", arrayOf(id.toString())) }

    fun saveOcr(documentId: Long, text: String, confidence: Int) {
        val values = ContentValues().apply {
            put("document_id", documentId); put("ocr_text", text); put("confidence", confidence); put("created_at", System.currentTimeMillis())
        }
        writableDatabase.insertWithOnConflict("document_results", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }
    fun addSchedule(day: Int, subject: String, startMinute: Int, endMinute: Int): Long {
        val values = ContentValues().apply { put("day_of_week", day); put("subject", subject); put("start_minute", startMinute); put("end_minute", endMinute) }
        return writableDatabase.insertOrThrow("timetable", null, values)
    }
    fun timetable(): List<TimetableEntry> {
        val result = mutableListOf<TimetableEntry>()
        readableDatabase.query("timetable", null, null, null, null, null, "day_of_week ASC, start_minute ASC").use { c ->
            while (c.moveToNext()) result += TimetableEntry(c.getLong(c.getColumnIndexOrThrow("id")), c.getInt(c.getColumnIndexOrThrow("day_of_week")), c.getString(c.getColumnIndexOrThrow("subject")), c.getInt(c.getColumnIndexOrThrow("start_minute")), c.getInt(c.getColumnIndexOrThrow("end_minute")))
        }
        return result
    }
    fun deleteSchedule(id: Long) { writableDatabase.delete("timetable", "id=?", arrayOf(id.toString())) }

    fun saveFlashcard(id: Long?, front: String, back: String): Long {
        val values = ContentValues().apply { put("front", front); put("back", back); put("updated_at", System.currentTimeMillis()) }
        return if (id == null) writableDatabase.insertOrThrow("flashcards", null, values) else {
            writableDatabase.update("flashcards", values, "id=?", arrayOf(id.toString())); id
        }
    }
    fun flashcards(): List<StudyFlashcard> {
        val result = mutableListOf<StudyFlashcard>()
        readableDatabase.query("flashcards", null, null, null, null, null, "updated_at DESC").use { c ->
            while (c.moveToNext()) result += StudyFlashcard(c.getLong(c.getColumnIndexOrThrow("id")), c.getString(c.getColumnIndexOrThrow("front")), c.getString(c.getColumnIndexOrThrow("back")), c.getLong(c.getColumnIndexOrThrow("updated_at")))
        }
        return result
    }
    fun deleteFlashcard(id: Long) { writableDatabase.delete("flashcards", "id=?", arrayOf(id.toString())) }

    fun updateOcrText(documentId: Long, text: String) {
        val values = ContentValues().apply { put("ocr_text", text); put("created_at", System.currentTimeMillis()) }
        writableDatabase.update("document_results", values, "document_id=?", arrayOf(documentId.toString()))
    }

    fun ocrText(documentId: Long): String? {
        readableDatabase.query("document_results", arrayOf("ocr_text"), "document_id=?", arrayOf(documentId.toString()), null, null, null).use { c ->
            return if (c.moveToFirst()) c.getString(0) else null
        }
    }
}
