#!/usr/bin/env python3
from __future__ import annotations
import shutil, sys
from pathlib import Path
if len(sys.argv) != 3: raise SystemExit("usage: patch_shinpo_local_ai.py <source> <llama.cpp>")
root, llama = (Path(x).resolve() for x in sys.argv[1:])

def read(rel):
    p = root / rel
    if not p.is_file(): raise SystemExit(f"Missing source file: {rel}")
    return p.read_text(encoding="utf-8")

def write(rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf-8")

def replace(rel, old, new):
    data = read(rel)
    if data.count(old) != 1: raise SystemExit(f"Patch anchor mismatch in {rel}: {data.count(old)} matches")
    write(rel, data.replace(old, new, 1))

# Copy the pinned llama.cpp Android JNI bridge and its Kotlin wrapper.
sample = llama / "examples/llama.android/lib/src/main"
for p in (sample / "cpp/ai_chat.cpp", sample / "cpp/logging.h",
          sample / "java/com/arm/aichat/InferenceEngine.kt",
          sample / "java/com/arm/aichat/internal/InferenceEngineImpl.kt", llama / "LICENSE"):
    if not p.is_file(): raise SystemExit(f"Incomplete llama.cpp checkout: {p}")
jni = root / "app/src/main/jni"
if not (jni / "third_party/llama.cpp/CMakeLists.txt").is_file(): raise SystemExit("llama.cpp checkout is missing")
shutil.copy2(sample / "cpp/ai_chat.cpp", jni / "ai_chat.cpp")
shutil.copy2(sample / "cpp/logging.h", jni / "logging.h")
replace("app/src/main/jni/logging.h",
        "    return __android_log_is_loggable(prio, LOG_TAG, LOG_MIN_LEVEL);\n",
        """#if defined(__ANDROID_API__) && __ANDROID_API__ >= 30
    return __android_log_is_loggable(prio, LOG_TAG, LOG_MIN_LEVEL);
#else
    // Android logging predicate was added in API 30. Keep the configured severity threshold
    // on older minSdk builds and let liblog/logd apply the device-side filters.
    return prio >= LOG_MIN_LEVEL;
#endif
""")
java = root / "app/src/main/java"
(java / "com/arm/aichat").mkdir(parents=True, exist_ok=True)
(java / "com/arm/aichat/internal").mkdir(parents=True, exist_ok=True)
shutil.copy2(sample / "java/com/arm/aichat/InferenceEngine.kt", java / "com/arm/aichat/InferenceEngine.kt")
shutil.copy2(sample / "java/com/arm/aichat/internal/InferenceEngineImpl.kt", java / "com/arm/aichat/internal/InferenceEngineImpl.kt")
license_path = root / "app/src/main/assets/licenses/llama.cpp/LICENSE"
license_path.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(llama / "LICENSE", license_path)
# Keep only the C/C++ library sources in app/src/main/jni; sample Android tests are not app code.
shutil.rmtree(llama / "examples/llama.android")

# Add llama.cpp as a second JNI library while preserving the OCR target.
replace("app/src/main/jni/CMakeLists.txt",
"""find_package(OpenCV REQUIRED core imgproc)
find_package(ncnn REQUIRED)
""",
"""find_package(OpenCV REQUIRED core imgproc)
find_package(ncnn REQUIRED)

# Local text LLM runtime. GGUF weights are downloaded post-install, not bundled.
set(LLAMA_SRC "${THIRD_PARTY_DIR}/llama.cpp")
if(NOT EXISTS "${LLAMA_SRC}/CMakeLists.txt")
    message(FATAL_ERROR "llama.cpp checkout missing: ${LLAMA_SRC}")
endif()
set(BUILD_SHARED_LIBS ON CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_COMMON ON CACHE BOOL "" FORCE)
set(LLAMA_OPENSSL OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(GGML_LLAMAFILE OFF CACHE BOOL "" FORCE)
set(GGML_BACKEND_DL ON CACHE BOOL "" FORCE)
add_subdirectory("${LLAMA_SRC}" "${CMAKE_CURRENT_BINARY_DIR}/llama.cpp" EXCLUDE_FROM_ALL)
add_library(ai-chat SHARED ai_chat.cpp)
target_compile_options(ai-chat PRIVATE -O3 -fvisibility=hidden)
target_include_directories(ai-chat PRIVATE
    "${LLAMA_SRC}" "${LLAMA_SRC}/common" "${LLAMA_SRC}/include"
    "${LLAMA_SRC}/ggml/include" "${LLAMA_SRC}/ggml/src"
)
target_link_libraries(ai-chat llama llama-common android log)
""")
replace("app/src/main/jni/ai_chat.cpp", "constexpr int   DEFAULT_CONTEXT_SIZE    = 8192;", "constexpr int   DEFAULT_CONTEXT_SIZE    = 4096;")
replace("app/src/main/jni/ai_chat.cpp", "constexpr int   BATCH_SIZE              = 512;", "constexpr int   BATCH_SIZE              = 128;")
replace("app/src/main/java/com/arm/aichat/internal/InferenceEngineImpl.kt",
        '            check(_readyForSystemPrompt) { "System prompt must be set ** RIGHT AFTER ** model loaded!" }\n',
        '            // Re-applying the system prompt resets native conversation/KV state for the next translation batch.\n')
engine_rel = "app/src/main/java/com/arm/aichat/internal/InferenceEngineImpl.kt"
engine_source = read(engine_rel).replace("_readyForSystemPrompt", "readyForSystemPrompt").replace("_cancelGeneration", "cancelGeneration")
write(engine_rel, engine_source)

write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/local/LocalModelManager.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate.local

import android.content.Context
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

data class LocalTranslationModel(
    val id: String, val name: String, val parameterLabel: String,
    val quantization: String, val displaySize: String, val minimumBytes: Long, val url: String,
)

class LocalModelManager(context: Context, private val client: OkHttpClient) {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences("shinpo_local_models", Context.MODE_PRIVATE)
    private val dir = File(app.filesDir, "local_translation_models").apply { mkdirs() }

    fun models() = CATALOG
    fun model(id: String) = CATALOG.firstOrNull { it.id == id }
    fun selectedModelId() = prefs.getString(KEY_SELECTED, "").orEmpty()
    fun installedIds() = CATALOG.mapNotNull { it.id.takeIf { id -> installedFile(id) != null } }.toSet()
    fun installedFile(id: String): File? {
        val spec = model(id) ?: return null
        return File(dir, "${spec.id}.gguf").takeIf { it.isFile && it.length() >= spec.minimumBytes }
    }
    fun select(id: String) {
        require(model(id) != null && installedFile(id) != null) { "Download the model before selecting it." }
        prefs.edit().putString(KEY_SELECTED, id).apply()
    }
    private fun clearSelection(id: String) {
        if (selectedModelId() == id) prefs.edit().remove(KEY_SELECTED).apply()
    }

    suspend fun download(id: String, onProgress: (Long, Long?) -> Unit): File = withContext(Dispatchers.IO) {
        val spec = model(id) ?: throw IllegalArgumentException("Unknown local model.")
        installedFile(id)?.let { return@withContext it }
        val target = File(dir, "${spec.id}.gguf")
        val part = File(dir, "${spec.id}.gguf.part")
        for (attempt in 0..1) {
            val offset = if (part.isFile) part.length() else 0L
            val request = Request.Builder().url(spec.url).header("Accept-Encoding", "identity")
                .apply { if (offset > 0) header("Range", "bytes=$offset-") }.get().build()
            client.newCall(request).execute().use { response ->
                if (response.code == 416 && offset > 0 && attempt == 0) {
                    part.delete()
                    return@use
                }
                if (response.code != 200 && response.code != 206) throw IOException("Model download failed (HTTP ${response.code}).")
                val body = response.body ?: throw IOException("Empty model response.")
                val append = offset > 0 && response.code == 206
                if (!append) part.delete()
                val base = if (append) offset else 0L
                val len = body.contentLength().takeIf { it >= 0 }
                val total = len?.let { base + it }
                body.byteStream().use { input ->
                    FileOutputStream(part, append).use { output ->
                        val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                        var done = base
                        var reported = 0L
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            output.write(buffer, 0, count)
                            done += count
                            if (done - reported >= 2L * 1024L * 1024L) {
                                onProgress(done, total)
                                reported = done
                            }
                        }
                        output.fd.sync()
                        onProgress(done, total)
                    }
                }
                if (total != null && part.length() != total) {
                    throw IOException("Incomplete download (${part.length()} of $total bytes); retry to resume.")
                }
                if (part.length() < spec.minimumBytes) throw IOException("Downloaded model file is incomplete.")
                if (target.exists() && !target.delete()) throw IOException("Cannot replace existing model file.")
                if (!part.renameTo(target)) throw IOException("Cannot finalize downloaded model.")
                return@withContext target
            }
        }
        throw IOException("The server rejected the resume request. Retry the download.")
    }

    suspend fun delete(id: String) = withContext(Dispatchers.IO) {
        require(model(id) != null)
        val file = File(dir, "$id.gguf")
        val part = File(dir, "$id.gguf.part")
        if (file.exists() && !file.delete()) throw IOException("Could not delete model.")
        if (part.exists() && !part.delete()) throw IOException("Could not delete partial download.")
        clearSelection(id)
    }

    companion object {
        private const val KEY_SELECTED = "selected_model"
        val CATALOG = listOf(
            LocalTranslationModel(
                "qwen35-2b", "Qwen 3.5 2B", "2B", "Q4_K_M · GGUF", "حوالي 1.28 GB", 1_000_000_000L,
                "https://huggingface.co/Vana-Labs/llm-qwen/resolve/main/Qwen3.5-2B-Q4_K_M.gguf?download=true",
            ),
            LocalTranslationModel(
                "qwen35-4b", "Qwen 3.5 4B", "4B", "Q4_K_M · GGUF", "حوالي 2.74 GB", 2_000_000_000L,
                "https://huggingface.co/Vana-Labs/llm-qwen/resolve/main/Qwen3.5-4B-Q4_K_M.gguf?download=true",
            ),
        )
    }
}
''')

write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/local/LocalLlmRuntime.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate.local

import android.content.Context
import com.arm.aichat.InferenceEngine
import com.arm.aichat.internal.InferenceEngineImpl
import com.arm.aichat.isModelLoaded
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import java.io.IOException

/** Owns llama.cpp's one native context; concurrent inference calls are serialized. */
class LocalLlmRuntime(context: Context, private val models: LocalModelManager) {
    private val app = context.applicationContext
    private val mutex = Mutex()
    private var engine: InferenceEngine? = null
    private var loadedId: String? = null

    suspend fun generate(id: String, system: String, user: String): String = withContext(Dispatchers.IO) {
        mutex.withLock {
            val file = models.installedFile(id) ?: throw IOException("Download the selected local model first.")
            val native = getEngine()
            awaitInitialized(native)
            val state = native.state.value
            if (state is InferenceEngine.State.Error) {
                native.cleanUp()
                loadedId = null
            } else if (loadedId != null && loadedId != id && state.isModelLoaded) {
                native.cleanUp()
                loadedId = null
            }
            if (native.state.value == InferenceEngine.State.Initialized) {
                native.loadModel(file.absolutePath)
                loadedId = id
            } else if (loadedId != id || !native.state.value.isModelLoaded) {
                throw IllegalStateException("Local inference engine is not ready.")
            }
            native.setSystemPrompt(system)
            val output = native.sendUserPrompt(user, 1024).toList().joinToString("")
            if (output.isBlank()) throw IOException("Local model returned an empty response.")
            output
        }
    }

    suspend fun unload(id: String? = null) = withContext(Dispatchers.IO) {
        mutex.withLock {
            val native = engine ?: return@withLock
            if (id != null && loadedId != id) return@withLock
            val state = native.state.value
            if (state.isModelLoaded || state is InferenceEngine.State.Error) native.cleanUp()
            loadedId = null
        }
    }

    private fun getEngine(): InferenceEngine {
        engine?.let { return it }
        return InferenceEngineImpl.getInstance(app).also { engine = it }
    }

    private suspend fun awaitInitialized(native: InferenceEngine) {
        val state = withTimeout(120_000L) {
            native.state.first {
                it == InferenceEngine.State.Initialized || it.isModelLoaded || it is InferenceEngine.State.Error
            }
        }
        if (state is InferenceEngine.State.Error) {
            throw IllegalStateException("Could not initialize local AI engine.", state.exception)
        }
    }
}
''')

write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/LocalModelsScreen.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate.ui

import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cafe.adriel.voyager.navigator.LocalNavigator
import cafe.adriel.voyager.navigator.currentOrThrow
import eu.kanade.presentation.components.AppBar
import eu.kanade.presentation.util.Screen
import eu.kanade.tachiyomi.ui.reader.translate.TranslationPreferences
import eu.kanade.tachiyomi.ui.reader.translate.local.LocalLlmRuntime
import eu.kanade.tachiyomi.ui.reader.translate.local.LocalModelManager
import eu.kanade.tachiyomi.util.system.toast
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import tachiyomi.presentation.core.components.material.Scaffold
import uy.kohesive.injekt.Injekt
import uy.kohesive.injekt.api.get

class LocalModelsScreen : Screen() {
    @Composable
    override fun Content() {
        val navigator = LocalNavigator.currentOrThrow
        val context = LocalContext.current
        val scope = rememberCoroutineScope()
        val manager = remember { Injekt.get<LocalModelManager>() }
        val runtime = remember { Injekt.get<LocalLlmRuntime>() }
        val prefs = remember { Injekt.get<TranslationPreferences>() }
        var installed by remember { mutableStateOf(manager.installedIds()) }
        var selected by remember { mutableStateOf(manager.selectedModelId()) }
        var busy by remember { mutableStateOf<String?>(null) }
        var progress by remember { mutableStateOf<Map<String, Float>>(emptyMap()) }
        var error by remember { mutableStateOf<String?>(null) }
        fun refresh() { installed = manager.installedIds(); selected = manager.selectedModelId() }

        Scaffold(topBar = { scroll ->
            AppBar(title = "نماذج الترجمة المحلية", navigateUp = { navigator.pop() }, scrollBehavior = scroll)
        }) { padding ->
            LazyColumn(
                modifier = Modifier.padding(horizontal = 16.dp),
                contentPadding = padding,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    Column(Modifier.padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("نزّل النموذج الذي تريده. تُحفظ الأوزان داخل مساحة شينبو الخاصة ويمكن حذفها متى شئت.")
                        Text(
                            "بعد التنزيل يعمل محلياً دون إرسال نصوص OCR إلى خادم Qwen. هذه النماذج نصية فقط ولا تنفذ OCR أو تحليل الصور.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.secondary,
                        )
                    }
                }
                items(manager.models(), key = { it.id }) { model ->
                    val file = manager.installedFile(model.id)
                    val ready = model.id in installed
                    val chosen = selected == model.id
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(model.name, style = MaterialTheme.typography.titleMedium)
                            Text(
                                "${model.parameterLabel} · ${model.quantization} · ${model.displaySize}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.secondary,
                            )
                            if (ready && file != null) Text(
                                "مثبّت · ${Formatter.formatFileSize(context, file.length())}",
                                color = MaterialTheme.colorScheme.primary,
                            )
                            if (busy == model.id) Text("جارٍ التنزيل: ${((progress[model.id] ?: 0f) * 100).toInt()}%")
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (!ready) {
                                    Button(enabled = busy == null, onClick = {
                                        busy = model.id
                                        error = null
                                        scope.launch {
                                            try {
                                                manager.download(model.id) { done, total ->
                                                    val fraction = if (total != null && total > 0) (done.toFloat() / total).coerceIn(0f, 1f) else 0f
                                                    scope.launch(Dispatchers.Main.immediate) {
                                                        progress = progress + (model.id to fraction)
                                                    }
                                                }
                                                if (manager.selectedModelId().isBlank()) manager.select(model.id)
                                                prefs.requestRetranslate()
                                                refresh()
                                                context.toast("اكتمل تنزيل ${model.name}")
                                            } catch (e: Exception) {
                                                error = e.message ?: "فشل تنزيل النموذج"
                                            } finally {
                                                busy = null
                                                progress = progress - model.id
                                                refresh()
                                            }
                                        }
                                    }) { Text("تنزيل") }
                                } else {
                                    if (!chosen) OutlinedButton(enabled = busy == null, onClick = {
                                        manager.select(model.id)
                                        prefs.requestRetranslate()
                                        refresh()
                                    }) { Text("اختيار") }
                                    else Text("النموذج المحدد", Modifier.padding(top = 12.dp), color = MaterialTheme.colorScheme.primary)
                                    OutlinedButton(enabled = busy == null, onClick = {
                                        busy = model.id
                                        scope.launch {
                                            try {
                                                runtime.unload(model.id)
                                                manager.delete(model.id)
                                                prefs.requestRetranslate()
                                                refresh()
                                            } catch (e: Exception) {
                                                error = e.message ?: "تعذر حذف النموذج"
                                            } finally {
                                                busy = null
                                                refresh()
                                            }
                                        }
                                    }) { Text("حذف") }
                                }
                            }
                        }
                    }
                }
                item {
                    error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    Text(
                        "المصدر: Hugging Face · Qwen 3.5 · Apache-2.0. يلزم اتصال مستقر ومساحة تخزين كافية.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.secondary,
                        modifier = Modifier.padding(bottom = 16.dp),
                    )
                }
            }
        }
    }
}
''')

# Local translation routing through the same prompt formatter/parser as cloud AI.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TextTranslator.kt"
d = read(p)
anchor = "import eu.kanade.tachiyomi.ui.reader.translate.ai.ChatMessage\n"
if d.count(anchor) != 1: raise SystemExit("TextTranslator imports changed")
d = d.replace(anchor, anchor +
    "import eu.kanade.tachiyomi.ui.reader.translate.local.LocalLlmRuntime\n"
    "import eu.kanade.tachiyomi.ui.reader.translate.local.LocalModelManager\n", 1)
old_ctor = """    private val bing: BingWebTranslator,
    private val caiyun: CaiyunWebTranslator,
) {"""
new_ctor = """    private val bing: BingWebTranslator,
    private val caiyun: CaiyunWebTranslator,
    private val localModels: LocalModelManager,
    private val localRuntime: LocalLlmRuntime,
) {"""
if d.count(old_ctor) != 1: raise SystemExit("TextTranslator constructor changed")
d = d.replace(old_ctor, new_ctor, 1)
old_sig = """    fun signature(): String {
        if (online()) return "${effectiveEngine()}|b${preferences.batchSize().get()}|e${preferences.epoch().get()}"
"""
new_sig = """    fun signature(): String {
        if (effectiveEngine() == TranslationEngine.LOCAL_AI.id) {
            return "${TranslationEngine.LOCAL_AI.id}|${localModels.selectedModelId()}|b${preferences.batchSize().get()}|e${preferences.epoch().get()}"
        }
        if (online()) return "${effectiveEngine()}|b${preferences.batchSize().get()}|e${preferences.epoch().get()}"
"""
if d.count(old_sig) != 1: raise SystemExit("TextTranslator signature changed")
d = d.replace(old_sig, new_sig, 1)
d = d.replace(
    "    private fun online() = effectiveEngine() != TranslationEngine.AI.id\n",
    "    private fun online() = effectiveEngine() !in setOf(TranslationEngine.AI.id, TranslationEngine.LOCAL_AI.id)\n", 1
)
old_translate = """    suspend fun translate(request: TranslateRequest): TranslateResult {
        if (online()) {
"""
if d.count(old_translate) != 1: raise SystemExit("TextTranslator translate changed")
d = d.replace(old_translate, """    suspend fun translate(request: TranslateRequest): TranslateResult {
        if (effectiveEngine() == TranslationEngine.LOCAL_AI.id) return attemptLocal(request)
        if (online()) {
""", 1)
old_retry = """    suspend fun retryLowQuality(request: TranslateRequest): TranslateResult {
        if (online()) {
"""
if d.count(old_retry) != 1: raise SystemExit("TextTranslator retry changed")
d = d.replace(old_retry, """    suspend fun retryLowQuality(request: TranslateRequest): TranslateResult {
        if (effectiveEngine() == TranslationEngine.LOCAL_AI.id) {
            return attemptLocal(TranslateRequest(request.texts, request.source, request.target, null, qualityRetry = true))
        }
        if (online()) {
""", 1)
anchor_attempt = "    private suspend fun attempt(profile: AiProfile, request: TranslateRequest): TranslateResult {\n"
local_attempt = """    private suspend fun attemptLocal(request: TranslateRequest): TranslateResult {
        val modelId = localModels.selectedModelId()
        val model = localModels.model(modelId)
            ?: throw PageTranslationException("Choose and download a local Qwen model in Reader settings > Local AI models.")
        if (localModels.installedFile(modelId) == null) throw PageTranslationException("Download ${model.name} before selecting Local AI.")
        val system = LlmPrompt.system(
            PromptOptions(
                source = request.source,
                target = request.target,
                template = StyleTemplate.fromId(preferences.styleTemplate().get()),
                customStyle = preferences.customStyle().get(),
                profileInstructions = "You are Shinpo's on-device manga translation engine. Follow the JSON output format exactly. Do not add explanations or reveal private reasoning.",
                withImage = false,
                qualityRetry = request.qualityRetry,
            ),
        )
        val user = LlmPrompt.user(request.texts)
        suspend fun ask(text: String): List<String> =
            LlmPrompt.parse(localRuntime.generate(modelId, system, text), request.texts.size)
        val translated = try {
            ask(user)
        } catch (e: PageTranslationException) {
            ask(user + "\\n\\nReturn exactly ${request.texts.size} indexed JSON objects and do not omit any index.")
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            throw PageTranslationException("Local ${model.name} failed: ${e.message ?: e.javaClass.simpleName}", e)
        }
        return TranslateResult(translated, false, model.name)
    }

"""
if d.count(anchor_attempt) != 1: raise SystemExit("TextTranslator attempt point changed")
write(p, d.replace(anchor_attempt, local_attempt + anchor_attempt, 1))

# Dependency injection in existing preference module.
p = "app/src/main/java/eu/kanade/tachiyomi/di/PreferenceModule.kt"
d = read(p)
anchor = "import eu.kanade.tachiyomi.ui.reader.translate.ai.KeyVault\n"
if d.count(anchor) != 1: raise SystemExit("PreferenceModule imports changed")
d = d.replace(anchor, anchor +
    "import eu.kanade.tachiyomi.ui.reader.translate.local.LocalLlmRuntime\n"
    "import eu.kanade.tachiyomi.ui.reader.translate.local.LocalModelManager\n", 1)
old_factory = """        addSingletonFactory {
            AiClient(get<NetworkHelper>().client)
        }
        addSingletonFactory {
            TextTranslator(get(), get(), get(), GoogleWebTranslator(get<NetworkHelper>().client), BingWebTranslator(get<NetworkHelper>().client), CaiyunWebTranslator(get<NetworkHelper>().client))
        }
"""
new_factory = """        addSingletonFactory { AiClient(get<NetworkHelper>().client) }
        addSingletonFactory { LocalModelManager(get<Application>(), get<NetworkHelper>().client) }
        addSingletonFactory { LocalLlmRuntime(get<Application>(), get()) }
        addSingletonFactory {
            TextTranslator(
                get(), get(), get(),
                GoogleWebTranslator(get<NetworkHelper>().client),
                BingWebTranslator(get<NetworkHelper>().client),
                CaiyunWebTranslator(get<NetworkHelper>().client),
                get(), get(),
            )
        }
"""
if d.count(old_factory) != 1: raise SystemExit("PreferenceModule factory changed")
write(p, d.replace(old_factory, new_factory, 1))

# Reader translation settings: engine selector plus local model manager screen.
p = "app/src/main/java/eu/kanade/presentation/more/settings/screen/SettingsReaderScreen.kt"
d = read(p)
anchor = "import eu.kanade.tachiyomi.ui.reader.translate.ui.AiModelScreen\n"
if d.count(anchor) != 1: raise SystemExit("Reader settings imports changed")
d = d.replace(anchor, anchor + "import eu.kanade.tachiyomi.ui.reader.translate.ui.LocalModelsScreen\n", 1)
old_engine = """                    TranslationEngine.AI.id to stringResource(KMR.strings.translate_engine_ai),
                    TranslationEngine.ONLINE.id to stringResource(KMR.strings.translate_engine_online),
"""
new_engine = """                    TranslationEngine.AI.id to stringResource(KMR.strings.translate_engine_ai),
                    TranslationEngine.LOCAL_AI.id to "Local AI · Qwen 3.5 (on-device)",
                    TranslationEngine.ONLINE.id to stringResource(KMR.strings.translate_engine_online),
"""
if d.count(old_engine) != 1: raise SystemExit("Reader engine selector changed")
d = d.replace(old_engine, new_engine, 1)
old_pref = """            Preference.PreferenceItem.TextPreference(
                title = stringResource(KMR.strings.pref_page_translation_ai_model),
                subtitle = stringResource(KMR.strings.pref_page_translation_ai_model_summary),
                onClick = { navigator.push(AiModelScreen()) },
            ),
"""
new_pref = old_pref + """            Preference.PreferenceItem.TextPreference(
                title = "نماذج الذكاء الاصطناعي المحلية",
                subtitle = "تنزيل أو حذف Qwen 3.5 2B و4B واختيار المحرك المحلي للترجمة دون إنترنت.",
                onClick = { navigator.push(LocalModelsScreen()) },
            ),
"""
if d.count(old_pref) != 1: raise SystemExit("Reader AI model entry changed")
write(p, d.replace(old_pref, new_pref, 1))

replace(
    "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationPreferences.kt",
    'enum class TranslationEngine(val id: String) {\n    AI("ai"),\n',
    'enum class TranslationEngine(val id: String) {\n    AI("ai"),\n    LOCAL_AI("local-ai"),\n',
)
replace("app/build.gradle.kts", 'version = "3.31.5"', 'version = "3.31.6"')
prepare = ".github/scripts/prepare_ocr_native.sh"
if (root / prepare).is_file(): replace(prepare, '"cmake;3.31.5"', '"cmake;3.31.6"')


# Validate GGUF magic instead of trusting a large file with the right extension.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/local/LocalModelManager.kt"
d = read(p)
d = d.replace("import java.io.IOException\n", "import java.io.IOException\nimport java.io.RandomAccessFile\n", 1)
old = """    fun installedFile(id: String): File? {
        val spec = model(id) ?: return null
        return File(dir, "DOLLAR{spec.id}.gguf").takeIf { it.isFile && it.length() >= spec.minimumBytes }
    }
"""
new = """    private fun hasGgufMagic(file: File): Boolean = try {
        RandomAccessFile(file, "r").use { input ->
            val magic = ByteArray(4)
            input.readFully(magic)
            magic.contentEquals("GGUF".toByteArray(Charsets.US_ASCII))
        }
    } catch (_: Exception) {
        false
    }

    fun installedFile(id: String): File? {
        val spec = model(id) ?: return null
        return File(dir, "DOLLAR{spec.id}.gguf").takeIf {
            it.isFile && it.length() >= spec.minimumBytes && hasGgufMagic(it)
        }
    }
"""
if d.count(old) != 1: raise SystemExit("LocalModelManager installedFile anchor changed")
d = d.replace(old, new, 1)
old = """                if (part.length() < spec.minimumBytes) throw IOException("Downloaded model file is incomplete.")
                if (target.exists() && !target.delete()) throw IOException("Cannot replace existing model file.")
"""
new = """                if (part.length() < spec.minimumBytes) throw IOException("Downloaded model file is incomplete.")
                if (!hasGgufMagic(part)) {
                    part.delete()
                    throw IOException("The downloaded file is not a valid GGUF model (missing GGUF header).")
                }
                if (target.exists() && !target.delete()) throw IOException("Cannot replace existing model file.")
"""
if d.count(old) != 1: raise SystemExit("LocalModelManager GGUF validation anchor changed")
write(p, d.replace(old, new, 1))

# Replace the fragile runtime: recover native Error states and never report an empty answer as success.
write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/local/LocalLlmRuntime.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate.local

import android.content.Context
import android.os.SystemClock
import android.util.Log
import com.arm.aichat.InferenceEngine
import com.arm.aichat.internal.InferenceEngineImpl
import com.arm.aichat.isModelLoaded
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout

/** Owns llama.cpp's process-wide native context. Inference and model switching are serialized. */
class LocalLlmRuntime(context: Context, private val models: LocalModelManager) {
    private val app = context.applicationContext
    private val mutex = Mutex()
    private var engine: InferenceEngine? = null
    private var loadedId: String? = null

    suspend fun generate(id: String, system: String, user: String): String = withContext(Dispatchers.IO) {
        mutex.withLock {
            val file = models.installedFile(id)
                ?: throw IOException("The selected GGUF model is missing or invalid. Download it again.")
            val native = getEngine()

            if (native.state.value is InferenceEngine.State.Error) {
                try {
                    native.cleanUp()
                } catch (error: Exception) {
                    loadedId = null
                    throw IOException("Could not reset the local inference engine: DOLLAR{error.message}", error)
                }
                loadedId = null
            }
            awaitReady(native)

            var state = native.state.value
            if (state.isModelLoaded && loadedId != id) {
                native.cleanUp()
                loadedId = null
                state = native.state.value
            }

            if (state == InferenceEngine.State.Initialized) {
                val loadStarted = SystemClock.elapsedRealtime()
                native.loadModel(file.absolutePath)
                loadedId = id
                Log.i(TAG, "Loaded model=$id bytes=DOLLAR{file.length()} in DOLLAR{SystemClock.elapsedRealtime() - loadStarted}ms")
            } else if (state !is InferenceEngine.State.ModelReady || loadedId != id) {
                throw IllegalStateException("Local engine cannot use model=$id while in DOLLAR{state.javaClass.simpleName}.")
            }

            val started = SystemClock.elapsedRealtime()
            try {
                native.setSystemPrompt(system)
                val output = native.sendUserPrompt(user, MAX_OUTPUT_TOKENS).toList().joinToString("")
                if (output.isBlank()) {
                    throw IOException("Qwen returned an empty response. Check the model architecture and native logs.")
                }
                Log.i(
                    TAG,
                    "Inference ok model=$id inputChars=DOLLAR{user.length} outputChars=DOLLAR{output.length} elapsedMs=DOLLAR{SystemClock.elapsedRealtime() - started}",
                )
                output
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                Log.e(TAG, "Inference failed model=$id state=DOLLAR{native.state.value.javaClass.simpleName}", error)
                if (native.state.value is InferenceEngine.State.Error) {
                    runCatching { native.cleanUp() }
                    loadedId = null
                }
                throw IOException("Local Qwen inference failed: DOLLAR{error.message ?: error.javaClass.simpleName}", error)
            }
        }
    }

    suspend fun unload(id: String? = null) = withContext(Dispatchers.IO) {
        mutex.withLock {
            val native = engine ?: return@withLock
            if (id != null && loadedId != id) return@withLock
            val state = native.state.value
            if (state.isModelLoaded || state is InferenceEngine.State.Error) native.cleanUp()
            loadedId = null
        }
    }

    private fun getEngine(): InferenceEngine {
        engine?.let { return it }
        return InferenceEngineImpl.getInstance(app).also { engine = it }
    }

    private suspend fun awaitReady(native: InferenceEngine) {
        val state = withTimeout(INIT_TIMEOUT_MS) {
            native.state.first {
                it == InferenceEngine.State.Initialized ||
                    it == InferenceEngine.State.ModelReady ||
                    it is InferenceEngine.State.Error
            }
        }
        if (state is InferenceEngine.State.Error) {
            throw IllegalStateException("Could not initialize the local AI engine.", state.exception)
        }
    }

    private companion object {
        const val TAG = "ShinpoLocalAI"
        const val MAX_OUTPUT_TOKENS = 1024
        const val INIT_TIMEOUT_MS = 120_000L
    }
}
'''.replaceAll("DOLLAR{","$"+"{"))

# Surface JNI inference failures instead of returning an empty Flow and leaving a stuck state.
p = "app/src/main/java/com/arm/aichat/internal/InferenceEngineImpl.kt"
d = read(p)
old = """            } catch (e: Exception) {
                Log.e(TAG, "Failed to load native library", e)
                throw e
            }
"""
new = """            } catch (error: Throwable) {
                val failure = if (error is Exception) error else IllegalStateException("Native initialization failed", error)
                _state.value = InferenceEngine.State.Error(failure)
                Log.e(TAG, "Failed to load native library", error)
            }
"""
if d.count(old) != 1: raise SystemExit("llama JNI initialization error anchor changed")
d = d.replace(old, new, 1)
old = """                if (result != 0) {
                    Log.e(TAG, "Failed to process user prompt: $result")
                    return@flow
                }
"""
new = """                if (result != 0) {
                    val failure = IOException("llama.cpp could not process the user prompt (code $result).")
                    _state.value = InferenceEngine.State.Error(failure)
                    Log.e(TAG, "Failed to process user prompt: $result", failure)
                    throw failure
                }
"""
if d.count(old) != 1: raise SystemExit("llama JNI empty-flow failure anchor changed")
d = d.replace(old, new, 1)
old = """                is InferenceEngine.State.Error -> {
                    Log.i(TAG, "Resetting error states...")
                    _state.value = InferenceEngine.State.Initialized
                    Log.i(TAG, "States reset!")
                    Unit
                }
"""
new = """                is InferenceEngine.State.Error -> {
                    Log.i(TAG, "Releasing native resources after inference/load error...")
                    runCatching { unload() }.onFailure {
                        Log.w(TAG, "Best-effort native cleanup after error did not complete", it)
                    }
                    _state.value = InferenceEngine.State.Initialized
                    Log.i(TAG, "Error state reset!")
                    Unit
                }
"""
if d.count(old) != 1: raise SystemExit("llama JNI Error cleanup anchor changed")
write(p, d.replace(old, new, 1))

# Use Qwen's actual Jinja chat template; turn off hidden reasoning for compact JSON translation.
p = "app/src/main/jni/ai_chat.cpp"
d = read(p)
old = "g_chat_templates.get(), chat_msgs, new_msg, role == ROLE_USER, /* use_jinja */ false);"
new = "g_chat_templates.get(), chat_msgs, new_msg, role == ROLE_USER, /* use_jinja */ true);"
if d.count(old) != 1: raise SystemExit("llama.cpp Jinja template anchor changed")
d = d.replace(old, new, 1)
old = "stop_generation_position = current_position + user_prompt_size + n_predict;"
new = "stop_generation_position = current_position + n_predict;"
if d.count(old) != 1: raise SystemExit("llama.cpp generation token limit anchor changed")
d = d.replace(old, new, 1)
old = """    common_sampler_free(g_sampler);
    g_chat_templates.reset();
    g_batch = common_batch();
    llama_free(g_context);
    llama_model_free(g_model);
"""
new = """    if (g_sampler) common_sampler_free(g_sampler);
    g_sampler = nullptr;
    g_chat_templates.reset();
    g_batch = common_batch();
    if (g_context) llama_free(g_context);
    g_context = nullptr;
    if (g_model) llama_model_free(g_model);
    g_model = nullptr;
"""
if d.count(old) != 1: raise SystemExit("llama.cpp safe unload anchor changed")
write(p, d.replace(old, new, 1))

p = "app/src/main/jni/third_party/llama.cpp/common/chat.cpp"
d = read(p)
old = """    inputs.use_jinja = use_jinja;
    inputs.add_bos   = tmpls->add_bos;
    inputs.add_eos   = tmpls->add_eos;
"""
new = """    inputs.use_jinja = use_jinja;
    inputs.add_bos   = tmpls->add_bos;
    inputs.add_eos   = tmpls->add_eos;
    inputs.enable_thinking = false;
    inputs.chat_template_kwargs["enable_thinking"] = "false";
"""
if d.count(old) != 1: raise SystemExit("llama.cpp chat-template kwargs anchor changed")
write(p, d.replace(old, new, 1))

print("Shinpo local Qwen runtime/native hardening applied.")


# Add a separate context envelope for local Qwen and carry nearby OCR dialogue into each batch.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TextTranslator.kt"
d = read(p)
old = """    val pageJpeg: ByteArray?,
    val qualityRetry: Boolean = false,
)
"""
new = """    val pageJpeg: ByteArray?,
    val qualityRetry: Boolean = false,
    /** Nearby OCR blocks used only as dialogue context by local text models. */
    val contextTexts: List<String> = emptyList(),
)
"""
if d.count(old) != 1: raise SystemExit("TranslateRequest context-field anchor changed")
d = d.replace(old, new, 1)
old = """        if (effectiveEngine() == TranslationEngine.LOCAL_AI.id) {
            return "\${TranslationEngine.LOCAL_AI.id}|\${localModels.selectedModelId()}|b\${preferences.batchSize().get()}|e\${preferences.epoch().get()}"
        }
"""
new = """        if (effectiveEngine() == TranslationEngine.LOCAL_AI.id) {
            return listOf(
                TranslationEngine.LOCAL_AI.id,
                localModels.selectedModelId(),
                preferences.styleTemplate().get(),
                preferences.customStyle().get().hashCode(),
                preferences.batchSize().get(),
                preferences.epoch().get(),
            ).joinToString("|")
        }
"""
if d.count(old) != 1: raise SystemExit("Local AI cache signature anchor changed")
d = d.replace(old, new, 1)
old = """            return attemptLocal(TranslateRequest(request.texts, request.source, request.target, null, qualityRetry = true))
"""
new = """            return attemptLocal(
                TranslateRequest(
                    texts = request.texts,
                    source = request.source,
                    target = request.target,
                    pageJpeg = null,
                    qualityRetry = true,
                    contextTexts = request.contextTexts,
                ),
            )
"""
if d.count(old) != 1: raise SystemExit("Local AI quality retry anchor changed")
d = d.replace(old, new, 1)
old = """        val user = LlmPrompt.user(request.texts)
"""
new = """        val user = if (request.contextTexts.isEmpty()) {
            LlmPrompt.user(request.texts)
        } else {
            LlmPrompt.userWithContext(request.texts, request.contextTexts)
        }
"""
if d.count(old) != 1: raise SystemExit("Local AI context payload anchor changed")
write(p, d.replace(old, new, 1))

p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationPrompt.kt"
d = read(p)
old = '        append("The user message is a JSON array of indexed objects in reading order: OCR-detected text blocks. ")'
new = '        append("The user message is either a JSON array of indexed OCR text blocks, or a JSON object with separate context and items arrays. Context is nearby dialogue background only: use it to understand speakers and continuity, never translate it or include it in the answer. Translate only the indexed items and preserve every item index exactly once. ")'
if d.count(old) != 1: raise SystemExit("LlmPrompt context instruction anchor changed")
d = d.replace(old, new, 1)
anchor = """    /** Extracts the JSON array of strings from an LLM reply, tolerating code fences and prose around it. */
"""
method = """    /** Context is separate so neighboring bubbles inform meaning without being repainted. */
    fun userWithContext(texts: List<String>, contextTexts: List<String>): String = buildJsonObject {
        put(
            "context",
            buildJsonArray {
                contextTexts.map(String::trim).filter(String::isNotEmpty).forEach { value ->
                    add(buildJsonObject { put("t", value) })
                }
            },
        )
        put(
            "items",
            buildJsonArray {
                texts.forEachIndexed { index, text ->
                    add(buildJsonObject {
                        put("i", index)
                        put("t", text)
                    })
                }
            },
        )
    }.toString()

"""
if d.count(anchor) != 1: raise SystemExit("LlmPrompt userWithContext insertion anchor changed")
write(p, d.replace(anchor, method + anchor, 1))

# Attach nearby OCR blocks to each Qwen batch, but never send that context to cloud providers.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
d = read(p)
old = """        val batchLimit = preferences.batchSize().get().coerceIn(1, TranslationBatchPlanner.MAX_ITEMS)

        data class Planned"""
new = """        val batchLimit = preferences.batchSize().get().coerceIn(1, TranslationBatchPlanner.MAX_ITEMS)
        val localAi = preferences.engine().get() == TranslationEngine.LOCAL_AI.id

        data class Planned"""
if d.count(old) != 1: raise SystemExit("translateAll Local AI mode anchor changed")
d = d.replace(old, new, 1)
old = """            val parts = plannedBatch.batch.parts
            val requestTexts = parts.map { it.text }
            var locked = false
"""
new = """            val parts = plannedBatch.batch.parts
            val requestTexts = parts.map { it.text }
            val batchIndexes = parts.map { it.blockIndex }.toSet()
            val contextTexts = if (localAi) {
                texts.indices
                    .filter { candidate ->
                        candidate !in batchIndexes && batchIndexes.any { current ->
                            kotlin.math.abs(candidate - current) <= 4
                        }
                    }
                    .sortedWith(
                        compareBy<Int> { candidate ->
                            batchIndexes.minOf { current -> kotlin.math.abs(candidate - current) }
                        }.thenBy { it },
                    )
                    .take(6)
                    .sorted()
                    .map { texts[it].take(180) }
                    .filter(String::isNotBlank)
            } else {
                emptyList()
            }
            var locked = false
"""
if d.count(old) != 1: raise SystemExit("translateAll context selection anchor changed")
d = d.replace(old, new, 1)
old = "val first = translator.translate(TranslateRequest(requestTexts, source, target, image))"
new = "val first = translator.translate(TranslateRequest(requestTexts, source, target, image, contextTexts = contextTexts))"
if d.count(old) != 1: raise SystemExit("translateAll translator call anchor changed")
d = d.replace(old, new, 1)
old = """                                pageJpeg = null,
                                qualityRetry = true,
                            ),"""
new = """                                pageJpeg = null,
                                qualityRetry = true,
                                contextTexts = contextTexts,
                            ),"""
if d.count(old) != 1: raise SystemExit("translateAll quality retry context anchor changed")
d = d.replace(old, new, 1)

old = """                        }
                    } catch (error: CancellationException) {
                        throw error
                    } catch (error: Exception) {
                        logcat(LogPriority.WARN, error) { "Arabic-script quality retry failed for one translation batch" }
"""
new = """                        }
                        val unresolved = failed.filter { index ->
                            !TranslationQualityGate.inspect(requestTexts[index], acceptedTexts[index], target, source).accepted
                        }
                        if (localAi && unresolved.isNotEmpty()) {
                            throw PageTranslationException(
                                "Local Qwen did not return valid target-language translations for \${unresolved.size} item(s) in this batch.",
                            )
                        }
                    } catch (error: CancellationException) {
                        throw error
                    } catch (error: Exception) {
                        if (localAi) {
                            throw PageTranslationException(
                                "Local Qwen quality retry failed: \${error.message ?: error.javaClass.simpleName}",
                                error,
                            )
                        }
                        logcat(LogPriority.WARN, error) { "Arabic-script quality retry failed for one translation batch" }
"""
if d.count(old) != 1: raise SystemExit("translateAll unresolved quality anchor changed")
d = d.replace(old, new, 1)

old = """            } catch (error: Exception) {
                logcat(LogPriority.WARN, error) { "Translation batch failed; trying one bounded alternate-provider retry" }
                acceptedTexts = try {
"""
new = """            } catch (error: Exception) {
                if (localAi) {
                    throw PageTranslationException(
                        "Local Qwen failed on this translation batch: \${error.message ?: error.javaClass.simpleName}",
                        error,
                    )
                }
                logcat(LogPriority.WARN, error) { "Translation batch failed; trying one bounded alternate-provider retry" }
                acceptedTexts = try {
"""
if d.count(old) != 1: raise SystemExit("translateAll silent local failure anchor changed")
write(p, d.replace(old, new, 1))

# Local AI is selectable directly from the reader's floating translation window.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationExperienceWindow.kt"
d = read(p)
old = """        TranslationEngine.AI.id to stringResource(KMR.strings.translate_engine_ai),
        TranslationEngine.ONLINE.id to "Google Translate",
"""
new = """        TranslationEngine.AI.id to stringResource(KMR.strings.translate_engine_ai),
        TranslationEngine.LOCAL_AI.id to "Local AI · Qwen 3.5",
        TranslationEngine.ONLINE.id to "Google Translate",
"""
if d.count(old) != 1: raise SystemExit("Popup Local AI chooser anchor changed")
write(p, d.replace(old, new, 1))

print("Shinpo local Qwen context integration applied.")


# Preserve native OCR detail in tall crops; the device's per-region pixel budget remains the hard cap.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlanner.kt"
d = read(p)
d = d.replace("import kotlin.math.min\n", "import kotlin.math.min\nimport kotlin.math.sqrt\n", 1)
anchor = """    /** Lines whose gap is within this many line heights belong to the same region. */
"""
method = """    /** Keeps native crop detail unless the device's per-region pixel budget requires downscaling. */
    fun scaleFactor(
        width: Int,
        height: Int,
        pixelBudget: Long,
        targetMaxSide: Float = 2000f,
        maxEnlarge: Float = 3f,
    ): Float {
        require(width > 0 && height > 0 && pixelBudget > 0L)
        require(targetMaxSide > 0f && maxEnlarge > 0f)
        val area = width.toLong() * height.toLong()
        val budgetScale = sqrt(pixelBudget.toDouble() / area).toFloat()
        val sideScale = targetMaxSide / max(width, height).toFloat()
        return min(min(sideScale, maxEnlarge), budgetScale).coerceAtLeast(0.05f)
    }

"""
if d.count(anchor) != 1: raise SystemExit("RegionPlanner scaleFactor insertion anchor changed")
write(p, d.replace(anchor, method + anchor, 1))

p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
d = read(p)
old = """            val longest = max(region.width(), region.height()).toFloat()
            // Small lettering is enlarged up to 3x, never past the pixel budget of one region.
            val budget = kotlin.math.sqrt(maxOcrRegionPixels.toDouble() / (region.width().toLong() * region.height())).toFloat()
            val factor = min(min(REGION_TARGET_SIDE / longest, REGION_MAX_ENLARGE), budget).coerceAtLeast(0.05f)
"""
new = """            // Keep tall lettering at native size; resize only when the per-region pixel budget requires it.
            val factor = RegionPlanner.scaleFactor(
                region.width(),
                region.height(),
                maxOcrRegionPixels,
                REGION_TARGET_SIDE,
                REGION_MAX_ENLARGE,
            )
"""
if d.count(old) != 1: raise SystemExit("PageTranslationService region scale anchor changed")
if d.count("private const val REGION_TARGET_SIDE = 900f") != 1:
    raise SystemExit("Expected OCR region target to be 900px")
d = d.replace(old, new, 1).replace("private const val REGION_TARGET_SIDE = 900f", "private const val REGION_TARGET_SIDE = 2000f", 1)
write(p, d)

p = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlannerTest.kt"
d = read(p)
tests = """
    @Test
    fun tall800By1700RegionKeepsNativeDetailWithinTwoMillionPixels() {
        val factor = RegionPlanner.scaleFactor(800, 1700, 2_000_000L)
        (factor >= 1f) shouldBe true
        (800f * factor * 1700f * factor <= 2_000_000f) shouldBe true
    }

    @Test
    fun lowMemoryRegionDownscalesOnlyToItsPixelBudget() {
        val factor = RegionPlanner.scaleFactor(800, 1700, 700_000L)
        (factor < 1f) shouldBe true
        (800f * factor * 1700f * factor <= 700_000f * 1.001f) shouldBe true
    }
"""
if "tall800By1700RegionKeepsNativeDetailWithinTwoMillionPixels" not in d:
    pos = d.rfind("\n}")
    if pos < 0: raise SystemExit("RegionPlannerTest closing brace not found")
    d = d[:pos] + tests + d[pos:]
write(p, d)

print("High-resolution OCR region policy and regression tests applied.")


# Replace the model list UI with explicit provider activation and an actual on-device translation smoke test.
write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/LocalModelsScreen.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate.ui

import android.os.SystemClock
import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cafe.adriel.voyager.navigator.LocalNavigator
import cafe.adriel.voyager.navigator.currentOrThrow
import eu.kanade.presentation.components.AppBar
import eu.kanade.presentation.util.Screen
import eu.kanade.tachiyomi.ui.reader.translate.TextTranslator
import eu.kanade.tachiyomi.ui.reader.translate.TranslateRequest
import eu.kanade.tachiyomi.ui.reader.translate.TranslationEngine
import eu.kanade.tachiyomi.ui.reader.translate.TranslationPreferences
import eu.kanade.tachiyomi.ui.reader.translate.TranslationQualityGate
import eu.kanade.tachiyomi.ui.reader.translate.local.LocalLlmRuntime
import eu.kanade.tachiyomi.ui.reader.translate.local.LocalModelManager
import eu.kanade.tachiyomi.util.system.toast
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import tachiyomi.presentation.core.components.material.Scaffold
import uy.kohesive.injekt.Injekt
import uy.kohesive.injekt.api.get

class LocalModelsScreen : Screen() {
    @Composable
    override fun Content() {
        val navigator = LocalNavigator.currentOrThrow
        val context = LocalContext.current
        val scope = rememberCoroutineScope()
        val manager = remember { Injekt.get<LocalModelManager>() }
        val runtime = remember { Injekt.get<LocalLlmRuntime>() }
        val translator = remember { Injekt.get<TextTranslator>() }
        val prefs = remember { Injekt.get<TranslationPreferences>() }
        var installed by remember { mutableStateOf(manager.installedIds()) }
        var selected by remember { mutableStateOf(manager.selectedModelId()) }
        var activeEngine by remember { mutableStateOf(prefs.engine().get()) }
        var busy by remember { mutableStateOf<String?>(null) }
        var progress by remember { mutableStateOf<Map<String, Float>>(emptyMap()) }
        var error by remember { mutableStateOf<String?>(null) }
        var testResult by remember { mutableStateOf<String?>(null) }

        fun refresh() {
            installed = manager.installedIds()
            selected = manager.selectedModelId()
            activeEngine = prefs.engine().get()
        }

        fun activate(modelId: String) {
            manager.select(modelId)
            prefs.engine().set(TranslationEngine.LOCAL_AI.id)
            prefs.requestRetranslate()
            refresh()
        }

        Scaffold(topBar = { scroll ->
            AppBar(title = "نماذج الترجمة المحلية", navigateUp = { navigator.pop() }, scrollBehavior = scroll)
        }) { padding ->
            LazyColumn(
                modifier = Modifier.padding(horizontal = 16.dp),
                contentPadding = padding,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    Column(Modifier.padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("نزّل النموذج ثم فعّله للترجمة. وجود ملف النموذج وحده لا يغيّر محرك الترجمة النشط.")
                        Text(
                            "بعد تفعيل Local AI تُرسل نصوص OCR إلى Qwen محلياً. النموذجان نصّيان ولا ينفذان OCR أو تحليل الصور.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.secondary,
                        )
                        Text(
                            "المحرك الحالي: \${if (activeEngine == TranslationEngine.LOCAL_AI.id) "Qwen محلي" else activeEngine}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
                items(manager.models(), key = { it.id }) { model ->
                    val file = manager.installedFile(model.id)
                    val ready = model.id in installed
                    val chosen = selected == model.id
                    val active = chosen && activeEngine == TranslationEngine.LOCAL_AI.id
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(model.name, style = MaterialTheme.typography.titleMedium)
                            Text(
                                "\${model.parameterLabel} · \${model.quantization} · \${model.displaySize}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.secondary,
                            )
                            if (ready && file != null) {
                                Text(
                                    "مثبّت · \${Formatter.formatFileSize(context, file.length())}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.secondary,
                                )
                            }
                            if (active) {
                                Text("نشط الآن لمحرك الترجمة", color = MaterialTheme.colorScheme.primary)
                            } else if (chosen) {
                                Text("النموذج محدد، لكن محرك Local AI غير مفعّل", color = MaterialTheme.colorScheme.error)
                            }
                            if (busy == model.id) {
                                val value = progress[model.id]
                                Text(if (value == null) "جارٍ تحميل/اختبار النموذج…" else "جارٍ التنزيل: \${(value * 100).toInt()}%")
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (!ready) {
                                    Button(
                                        enabled = busy == null,
                                        onClick = {
                                            busy = model.id
                                            error = null
                                            testResult = null
                                            scope.launch {
                                                try {
                                                    val firstInstall = manager.selectedModelId().isBlank()
                                                    manager.download(model.id) { done, total ->
                                                        val fraction = if (total != null && total > 0L) {
                                                            (done.toFloat() / total).coerceIn(0f, 1f)
                                                        } else {
                                                            0f
                                                        }
                                                        scope.launch(Dispatchers.Main.immediate) {
                                                            progress = progress + (model.id to fraction)
                                                        }
                                                    }
                                                    if (firstInstall && prefs.engine().get() == TranslationEngine.AI.id) {
                                                        activate(model.id)
                                                        context.toast("تم التنزيل وتفعيل Qwen للترجمة")
                                                    } else {
                                                        refresh()
                                                        context.toast("اكتمل تنزيل \${model.name}؛ اضغط تفعيل للترجمة")
                                                    }
                                                } catch (e: Exception) {
                                                    error = e.message ?: "فشل تنزيل النموذج"
                                                } finally {
                                                    busy = null
                                                    progress = progress - model.id
                                                    refresh()
                                                }
                                            }
                                        },
                                    ) { Text("تنزيل") }
                                } else {
                                    if (!active) {
                                        Button(
                                            enabled = busy == null,
                                            onClick = {
                                                try {
                                                    activate(model.id)
                                                    error = null
                                                    testResult = null
                                                    context.toast("تم تفعيل \${model.name} كمحرك ترجمة")
                                                } catch (e: Exception) {
                                                    error = e.message ?: "تعذر تفعيل النموذج"
                                                }
                                            },
                                        ) { Text("تفعيل للترجمة") }
                                    } else {
                                        Text("المحرك مفعّل", Modifier.padding(top = 12.dp), color = MaterialTheme.colorScheme.primary)
                                    }
                                    OutlinedButton(
                                        enabled = busy == null,
                                        onClick = {
                                            busy = model.id
                                            error = null
                                            testResult = null
                                            scope.launch {
                                                try {
                                                    activate(model.id)
                                                    val started = SystemClock.elapsedRealtime()
                                                    val result = translator.translate(
                                                        TranslateRequest(
                                                            texts = listOf("WELCOME!"),
                                                            source = "en",
                                                            target = "ar",
                                                            pageJpeg = null,
                                                        ),
                                                    )
                                                    val output = result.texts.singleOrNull()?.trim().orEmpty()
                                                    val verdict = TranslationQualityGate.inspect("WELCOME!", output, "ar", "en")
                                                    if (!verdict.accepted) {
                                                        throw IllegalStateException(
                                                            "وصل رد من النموذج لكنه لم يجتز فحص الترجمة العربية: \${verdict.reason}; output=\${output.take(120)}",
                                                        )
                                                    }
                                                    val elapsed = SystemClock.elapsedRealtime() - started
                                                    testResult = "\${model.name}: $output · \${elapsed}ms"
                                                    context.toast("نجح اختبار Qwen الفعلي")
                                                } catch (e: Exception) {
                                                    error = e.message ?: "فشل اختبار الترجمة المحلية"
                                                } finally {
                                                    busy = null
                                                    refresh()
                                                }
                                            }
                                        },
                                    ) { Text("اختبار الترجمة") }
                                    OutlinedButton(
                                        enabled = busy == null,
                                        onClick = {
                                            busy = model.id
                                            error = null
                                            testResult = null
                                            scope.launch {
                                                try {
                                                    val wasSelected = selected == model.id
                                                    val localWasActive = activeEngine == TranslationEngine.LOCAL_AI.id
                                                    runtime.unload(model.id)
                                                    manager.delete(model.id)
                                                    if (wasSelected) {
                                                        val replacement = manager.models().firstOrNull {
                                                            manager.installedFile(it.id) != null
                                                        }
                                                        if (replacement != null) {
                                                            manager.select(replacement.id)
                                                        } else if (localWasActive) {
                                                            prefs.engine().set(TranslationEngine.AI.id)
                                                        }
                                                    }
                                                    if (wasSelected && localWasActive) prefs.requestRetranslate()
                                                    refresh()
                                                } catch (e: Exception) {
                                                    error = e.message ?: "تعذر حذف النموذج"
                                                } finally {
                                                    busy = null
                                                    refresh()
                                                }
                                            }
                                        },
                                    ) { Text("حذف") }
                                }
                            }
                        }
                    }
                }
                item {
                    error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    testResult?.let { Text("نتيجة الاختبار: $it", color = MaterialTheme.colorScheme.primary) }
                    Text(
                        "الأوزان تحفظ داخل مساحة شينبو الخاصة. يمكن حذف كل نموذج مستقلاً مع إبقاء محركات API متاحة.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.secondary,
                        modifier = Modifier.padding(bottom = 16.dp),
                    )
                }
            }
        }
    }
}
'''.replaceAll("DOLLAR{","$"+"{"))

# A translation smoke-test result must pass the same target-script gate used by page rendering.
write("app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/LocalTranslationModelSmokeTest.kt", r'''package eu.kanade.tachiyomi.ui.reader.translate

internal object LocalTranslationModelSmokeTest {
    fun isValid(original: String, translated: String): Boolean =
        TranslationQualityGate.inspect(original, translated, "ar", "en").accepted
}
''')

print("Local model activation/test UI applied.")


# Raise only the soft crop-side ceiling; actual bitmap memory remains bounded by maxOcrRegionPixels.
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlanner.kt"
d = read(p)
d = d.replace("targetMaxSide: Float = 2000f", "targetMaxSide: Float = 5000f", 1)
write(p, d)
p = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
d = read(p)
if d.count("private const val REGION_TARGET_SIDE = 2000f") != 1:
    raise SystemExit("OCR region target-side anchor changed")
write(p, d.replace("private const val REGION_TARGET_SIDE = 2000f", "private const val REGION_TARGET_SIDE = 5000f", 1))
print("Tall OCR crop side ceiling aligned to page height; the 2M/700k pixel budget remains the hard cap.")

print("Shinpo local Qwen patch applied.")
