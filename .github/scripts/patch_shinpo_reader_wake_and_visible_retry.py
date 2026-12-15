#!/usr/bin/env python3
"""Add bounded Latin OCR recovery, pen-exit wakeup, and viewport-scoped retry."""
from __future__ import annotations
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_reader_wake_and_visible_retry.py <shinpo-source-root>")
root = Path(sys.argv[1]).resolve()
if not (root / "app/src/main/java").is_dir():
    raise SystemExit(f"Not a Shinpo source tree: {root}")

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"Required source file is missing: {relative}")
    return path.read_text(encoding="utf-8")

def write(relative: str, value: str) -> None:
    (root / relative).write_text(value, encoding="utf-8", newline="\n")

def once(value: str, old: str, new: str, label: str) -> str:
    count = value.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    return value.replace(old, new, 1)

def add_import(value: str, existing: str, new: str, label: str) -> str:
    if new in value:
        return value
    return once(value, existing, existing + "\n" + new, label)

def add_before_final_brace(value: str, addition: str, label: str) -> str:
    index = value.rfind("\n}")
    if index < 0:
        raise SystemExit(f"{label}: class closing brace not found")
    return value[:index] + "\n" + addition.rstrip() + value[index:]

# 0) AGP is published in Google Maven. Resolve it there before Plugin Portal can redirect
# to rate-limited Maven Central; this is build infrastructure only, not runtime dependencies.
path = "buildSrc/build.gradle.kts"
value = read(path)
value = once(
    value,
    """repositories {
    // Resolve Maven Central artifacts from the mirror before hitting rate-limited Central.
    maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
    gradlePluginPortal()
    google()
    mavenCentral()
}""",
    """repositories {
    google()
    maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
    gradlePluginPortal()
    mavenCentral()
}""",
    "Resolve Android Gradle Plugin from Google Maven before Plugin Portal",
)
write(path, value)

path = "buildSrc/settings.gradle.kts"
value = read(path)
value = once(
    value,
    """pluginManagement {
    repositories {
        // buildSrc is an independent build; declare the mirror here as well.
        maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
        gradlePluginPortal()
        google()
        mavenCentral()
    }
}""",
    """pluginManagement {
    repositories {
        google()
        // buildSrc is an independent build; declare the mirror here as well.
        maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
        gradlePluginPortal()
        mavenCentral()
    }
}""",
    "Prioritise Google Maven in buildSrc plugin resolution",
)
write(path, value)

path = "settings.gradle.kts"
value = read(path)
value = once(
    value,
    """    repositories {
        // Prefer Google's Maven Central mirror to avoid rate limits on repo.maven.apache.org.
        maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
        gradlePluginPortal()
        google()
        mavenCentral()""",
    """    repositories {
        google()
        // Prefer Google's Maven Central mirror to avoid rate limits on repo.maven.apache.org.
        maven(url = "https://maven-central.storage-download.googleapis.com/maven2")
        gradlePluginPortal()
        mavenCentral()""",
    "Prioritise Google Maven in root plugin resolution",
)
write(path, value)

# 1) Resolve AUTO to a Latin-script recogniser only when page evidence is strongly Latin.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/OcrLanguageProfiles.kt"
value = read(path)
anchor = """    /** Prefer the manga-trained FP32 recogniser for explicit or observed Japanese/Chinese pages. */"""
addition = """    /**
     * Resolve AUTO to a Latin-script recogniser when at least two observed letters are overwhelmingly Latin.
     * This affects missed-region/second-look recognition, never the user's translation language.
     */
    fun recognitionLanguage(language: String, blocks: List<TextBlock>): String {
        if (language != TranslationLanguages.AUTO || prefersManga(language, blocks)) return language
        var letters = 0
        var latin = 0
        for (block in blocks) {
            for (char in block.text) {
                if (!char.isLetter()) continue
                letters++
                if (Character.UnicodeScript.of(char.code) == Character.UnicodeScript.LATIN) latin++
            }
        }
        return if (latin >= 2 && letters > 0 && latin * 100 >= letters * 85) "und-Latn" else language
    }

    /** Whether an automatic or explicit page is sufficiently Latin to use the V5 Latin reader. */
    fun prefersLatin(language: String, blocks: List<TextBlock>): Boolean {
        if (language != TranslationLanguages.AUTO) {
            val tag = parse(language)
            return tag.script == "latn" || tag.legacyCode == "rs_latin" ||
                tag.language == "en" || tag.language in latinLanguages
        }
        return recognitionLanguage(language, blocks) == "und-Latn"
    }

"""
value = once(value, anchor, addition + anchor, "Add conservative AUTO-to-Latin model routing")
write(path, value)

# 2) Route Auto's uncovered-region pass through the Latin head when ML Kit evidence supports it.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngine.kt"
value = read(path)
value = once(
    value,
    "                val ppEngine = selectPaddleEngine(sourceLanguage, mlKitBlocks)\n",
    "                val ppEngine = selectPaddleEngine(sourceLanguage, mlKitBlocks)\n" +
    "                val ppLanguage = OcrLanguageProfiles.recognitionLanguage(sourceLanguage, mlKitBlocks)\n",
    "Route Auto missed-region OCR by detected writing system",
)
value = once(
    value,
    "action = { ppEngine.recogniseUncovered(bitmap, sourceLanguage, confident) }",
    "action = { ppEngine.recogniseUncovered(bitmap, ppLanguage, confident) }",
    "Use Latin profile for Auto missed regions",
)
value = once(
    value,
    """failures += "PP-OCR could not isolate uncovered regions; using full-page fallback."
                    runRecoverableOcr(
                        action = { ppEngine.recognise(bitmap, sourceLanguage) },""",
    """failures += "PP-OCR could not isolate uncovered regions; using full-page fallback."
                    runRecoverableOcr(
                        action = { ppEngine.recognise(bitmap, ppLanguage) },""",
    "Use selected script profile for Auto missed-region full-page recovery",
)
# DoubtedReading already delegates to the shared Closer Look rules; avoid duplicating its numeric gate.

write(path, value)

# 2b) Extend the existing short-text tolerance without stacking duplicate confidence variables.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/OcrPostProcessor.kt"
value = read(path)
value = once(
    value,
    """        val letterCount = text.count(Char::isLetter)
        val textHeightFloor = maxOf(3f, minOf(pageWidth, pageHeight) * 0.0045f)
        // Tiny bubbles and one-to-three-letter words must not inherit the full-page confidence floor.
        val shortOrSmall = letterCount <= 3 || (bottom - top) < textHeightFloor * 1.6f""",
    """        val letterCount = text.count(Char::isLetter)
        val wordCount = text.trim().split(Regex("\\\\s+")).count { it.any(Char::isLetter) }
        val textHeightFloor = maxOf(3f, minOf(pageWidth, pageHeight) * 0.0045f)
        // Short dialogue (including two-word fragments) keeps a bounded, non-zero confidence floor.
        val shortOrSmall = letterCount in 1..6 || (letterCount <= 18 && wordCount in 2..4) ||
            (bottom - top) < textHeightFloor * 1.6f""",
    "Extend short-text confidence allowance to 2–6-letter words and compact phrases",
)
value = once(
    value,
    """        val minimumLetters = when {
            profile.script == CandidateScript.CJK -> 1
            profile.script == CandidateScript.LATIN && value.length == 1 && value[0] in "AI" -> 1
            else -> 2
        }""",
    """        val minimumLetters = when {
            profile.script == CandidateScript.CJK -> 1
            profile.script == CandidateScript.LATIN && letters == 1 &&
                (value.equals("i", ignoreCase = true) || value.equals("a", ignoreCase = true) ||
                    (confidence != null && confidence.isFinite() && confidence >= 0.90f)) -> 1
            else -> 2
        }""",
    "Keep a single Latin character only when OCR confidence is very high",
)
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationLanguageGate.kt"
value = read(path)
value = once(
    value,
    "        val detections = blocks.map { detect(it.text, allowArabicFallback) }",
    """        val detections = blocks.map { detect(it.text, allowArabicFallback) }
        // Individually short English fragments often fall below ML Kit language-ID confidence.
        // Identify their combined Latin context once, then use it only for otherwise-unidentified
        // Latin blocks; this does not override a confidently detected language on any block.
        val latinContext = latinContextText(blocks.map { it.text })
        val latinContextLetters = latinContext.count(Char::isLetter)
        val hasLatinDetection = detections.any { it?.language in LATIN_LANGUAGES }
        val contextDetection = if (
            primaryLanguage == TranslationLanguages.AUTO &&
            !hasLatinDetection &&
            latinContextLetters >= 8
        ) detect(latinContext, allowArabicFallback) else null""",
    "Collect page-level Latin context for short OCR fragments",
)
value = once(
    value,
    """        detections.forEachIndexed { index, detection ->
            if (detection != null) {
                val letters = blocks[index].text.count(Char::isLetter).coerceAtLeast(1)
                weights[detection.language] = (weights[detection.language] ?: 0.0) + letters * detection.confidence
            }
        }""",
    """        detections.forEachIndexed { index, detection ->
            if (detection != null) {
                val letters = blocks[index].text.count(Char::isLetter).coerceAtLeast(1)
                weights[detection.language] = (weights[detection.language] ?: 0.0) + letters * detection.confidence
            }
        }
        if (contextDetection != null) {
            weights[contextDetection.language] =
                (weights[contextDetection.language] ?: 0.0) + latinContextLetters * contextDetection.confidence
        }""",
    "Include combined Latin evidence when individual fragments are unidentified",
)
value = once(
    value,
    """            val language = detected[index]
            if (language != null && language in allowed) return@mapNotNull index to language
            val letters = texts[index].count(Char::isLetter)
            val doubtful = language == null || (language in LATIN_LANGUAGES && letters <= SHORT_TEXT_LETTERS)
            if (latinFallback != null && doubtful && letters >= 2 && ScriptDetector.detect(texts[index]) == Script.LATIN) {
                index to latinFallback
            } else {
                null
            }""",
    """            val language = detected[index]
            val token = texts[index].trim()
            val letters = token.count(Char::isLetter)
            val latinFragment = isLatinDialogueFragment(token)
            val commonSingleLetter = token.equals("i", ignoreCase = true) ||
                token.equals("a", ignoreCase = true) ||
                token.equals("n", ignoreCase = true)
            // Ignore arbitrary isolated Latin glyphs, but preserve common dialogue tokens.
            if (latinFragment && letters == 1 && !commonSingleLetter) return@mapNotNull null
            if (language != null && language in allowed) return@mapNotNull index to language
            val doubtful = language == null || (language in LATIN_LANGUAGES && letters <= SHORT_TEXT_LETTERS)
            if (latinFallback != null && doubtful && latinFragment && (letters >= 2 || commonSingleLetter)) {
                index to latinFallback
            } else {
                null
            }""",
    "Retain short Latin dialogue using Unicode script and a narrow single-letter allow-list",
)
value = once(
    value,
    "    // KMK -->\n    internal fun assignAllowed",
    """    private fun isLatinDialogueFragment(text: String): Boolean {
        val letters = text.filter(Char::isLetter)
        if (letters.isEmpty()) return false
        if (letters.any { Character.UnicodeScript.of(it.code) != Character.UnicodeScript.LATIN }) return false
        return text.all { it.isLetter() || it.isWhitespace() || it in "'’.,!?-:" }
    }

    internal fun latinContextText(texts: List<String>): String =
        texts.asSequence()
            .filter(::isLatinDialogueFragment)
            .map { it.trim() }
            .filter { token ->
                token.count(Char::isLetter) >= 2 ||
                    token.equals("i", ignoreCase = true) ||
                    token.equals("a", ignoreCase = true) ||
                    token.equals("n", ignoreCase = true)
            }
            .joinToString(" ")

    // KMK -->
    internal fun assignAllowed""",
    "Expose Unicode-aware Latin dialogue context for language fallback",
)
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/OcrPostProcessorTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun commonStandaloneLatinWordsRemainValidButOtherLoneGlyphsNeedHighConfidence() {
        valid("I") shouldBe true
        valid("A") shouldBe true
        valid("i") shouldBe true
        valid("a") shouldBe true
        valid("X") shouldBe false
        valid("n", confidence = 0.95f) shouldBe true
        valid("n", confidence = 0.89f) shouldBe false
    }
""", "Protect common I/A dialogue and keep other lone-glyph noise gated")
test = """    @Test
    fun shortDialogueWordsGetBoundedConfidenceAndOneClearLetterIsRetained() {
        fun accepted(text: String, confidence: Float) = OcrPostProcessor.isAcceptedCandidate(
            text = text, left = 10, top = 10, right = 40, bottom = 30,
            pageWidth = 100, pageHeight = 1000, confidence = confidence,
            confidenceThresholdPercent = 80, backgroundIsClean = { true },
        )
        accepted("yes", 0.40f) shouldBe true
        accepted("boss", 0.40f) shouldBe true
        accepted("thank", 0.40f) shouldBe true
        accepted("i see", 0.40f) shouldBe true
        accepted("boss", 0.30f) shouldBe false
        accepted("n", 0.95f) shouldBe true
        accepted("n", 0.89f) shouldBe false
    }

"""
value = add_before_final_brace(value, test, "Add regression coverage for short Latin word lengths")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationLanguageGateTest.kt"
value = read(path)
test = """    @Test
    fun shortLatinFragmentsRetainPageContextAndOneLetterDialogue() {
        TranslationLanguageGate.latinContextText(listOf("i", "see", "yes", "boss", "thank")) shouldBe
            "i see yes boss thank"
        TranslationLanguageGate.assignAllowed(
            listOf("n", "i see", "yes", "boss", "thank"),
            listOf(null, null, null, null, null),
            setOf("en"),
        ) shouldBe mapOf(0 to "en", 1 to "en", 2 to "en", 3 to "en", 4 to "en")
    }

"""
value = add_before_final_brace(value, test, "Test short Latin fallback and page-level context assembly")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLookTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun shortDialogueTriggersSecondLookWithoutRetestingOrdinaryTwoWordText() {
        listOf("yes", "boss", "thank").forEach { word ->
            UncertainTextDetector.reasons(line(word, 0.50f), "auto").isNotEmpty() shouldBe true
            UncertainTextDetector.reasons(line(word, 0.80f), "auto").shouldBeEmpty()
        }
        UncertainTextDetector.reasons(line("i see", 0.50f), "auto").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("n no", 0.50f), "auto").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("ML text", null), "auto").shouldBeEmpty()
        UncertainTextDetector.reasons(line("ML text", 0.40f), "auto").shouldBeEmpty()
    }
""", "Test short dialogue retries without false-positive ordinary phrases")
value = once(
    value,
    '        DoubtedReading.isDoubted(line("ok", 0.4f), "en") shouldBe false',
    '        DoubtedReading.isDoubted(line("ok", 0.4f), "en") shouldBe true\n        DoubtedReading.isDoubted(line("ok", 0.8f), "en") shouldBe false',
    "Update the stale Latin short-token test for selective low-confidence rereads",
)
write(path, value)

# 3) Closer Look selectively rereads low-confidence short Latin tokens and short numbers.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLook.kt"
value = read(path)
value = once(
    value,
    "    fun reasons(line: TextBlock, language: String): List<String> {",
    "    private const val SHORT_LATIN_CONFIDENCE = 0.55f\n\n    fun reasons(line: TextBlock, language: String): List<String> {",
    "Declare the bounded confidence floor used by short-Latin Closer Look",
)
value = once(
    value,
    """        val compact = text.filterNot(Char::isWhitespace)
        if (compact.length in 1..2 && compact.all(Char::isDigit)) {
            reasons += "short numeric lookalike"
        }
        val floor = confidenceFloor(scriptOf(line, language))
        if (floor <= 0f) return reasons""",
    """        val compact = text.filterNot(Char::isWhitespace)
        if (compact.length in 1..2 && compact.all(Char::isDigit)) {
            reasons += "short numeric lookalike"
        }
        val script = scriptOf(line, language)
        if (script == Script.LATIN) {
            val letters = text.count(Char::isLetter)
            val confidence = line.confidence
            val words = text.trim().split(Regex("\\\\s+")).filter { it.isNotBlank() }
            val hasStandaloneDialogueWord = words.any { word ->
                val token = word.trim { !it.isLetter() }
                token.equals("i", ignoreCase = true) ||
                    token.equals("a", ignoreCase = true) ||
                    token.equals("n", ignoreCase = true)
            }
            val shortWordOrPhrase = (letters in 2..12 && words.size == 1) ||
                (letters in 2..6 && words.size == 2 && hasStandaloneDialogueWord)
            if (shortWordOrPhrase &&
                (confidence == null || !confidence.isFinite() || confidence < SHORT_LATIN_CONFIDENCE)
            ) reasons += "short Latin low confidence"
            if (letters >= 3 && compact.any(Char::isDigit) &&
                confidence != null && confidence.isFinite() && confidence < 0.80f
            ) reasons += "mixed Latin-digit lookalike"
            return reasons
        }
        val floor = confidenceFloor(script)
        if (floor <= 0f) return reasons""",
    "Use dialogue-aware Latin second-look triggers without false-positive headings",
)
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
value = read(path)
value = once(
    value,
    """                                val closer = CloserLook(
                                    primaryId = readEngine.id,
                                    secondary = if (OcrLanguageProfiles.prefersManga(ocrLanguage, lines) && readEngine !== paddleMangaOcr) {
                                        paddleMangaOcr
                                    } else {
                                        paddleSmallOcr
                                    },
                                    language = ocrLanguage,
                                    maxPixels = maxOcrRegionPixels,
                                )""",
    """                                val closerManga = OcrLanguageProfiles.prefersManga(ocrLanguage, lines)
                                val closerLatin = !closerManga && OcrLanguageProfiles.prefersLatin(ocrLanguage, lines) &&
                                    (readEngine === mlKitOcr || readEngine === ascentAutoOcr)
                                val closerLanguage = OcrLanguageProfiles.recognitionLanguage(ocrLanguage, lines)
                                val closer = CloserLook(
                                    primaryId = readEngine.id,
                                    secondary = when {
                                        closerManga && readEngine !== paddleMangaOcr -> paddleMangaOcr
                                        closerLatin -> paddleOcrV5
                                        else -> paddleSmallOcr
                                    },
                                    language = closerLanguage,
                                    maxPixels = maxOcrRegionPixels,
                                )""",
    "Use the V5 Latin model for selective Auto/ML Kit closer-look",
)
write(path, value)

# 4) Pen cancellation emits a wake signal; successful selection strokes stay unchanged.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationWindowState.kt"
value = read(path)
value = once(
    value,
    "    data class RetryRequest(val id: Long, val chapterId: Long, val pageIndex: Int)\n",
    """    data class RetryRequest(val id: Long, val chapterId: Long, val pageIndex: Int)
    data class VisibleRetryRequest(val id: Long, val chapterId: Long, val pageIndex: Int)
    val visibleRetryRequests = MutableSharedFlow<VisibleRetryRequest>(extraBufferCapacity = 16)
    private data class VisibleRetryKey(val id: Long, val chapterId: Long, val pageIndex: Int)
    private val activeVisibleRetryTasks = mutableSetOf<VisibleRetryKey>()
    private val primaryRetrySuccess = mutableMapOf<Long, Boolean>()
    private val visibleRetrySuccess = mutableMapOf<Long, Boolean>()
""",
    "Add shared viewport retry coordination",
)
value = once(
    value,
    "    val selecting = MutableStateFlow(false)\n",
    """    val selecting = MutableStateFlow(false)
    /** Cancelling the drawing tool wakes incomplete OCR on pages currently visible in the reader. */
    val selectionStopRequests = MutableSharedFlow<Unit>(extraBufferCapacity = 16)

    fun stopSelectionAndWakeOcr() {
        if (selecting.value) {
            selecting.value = false
            selectionStopRequests.tryEmit(Unit)
        }
    }
""",
    "Add OCR wake signal when free selection is cancelled",
)
value = once(
    value,
    """    @Synchronized
    fun requestRetry(chapterId: Long, pageIndex: Int) {
        val request = RetryRequest(++nextRetryId, chapterId, pageIndex)
        retryRequests.update { it + request }
        retrying.value = true
        retryCompleted.value = false
    }

    fun finishRetry(requestId: Long, success: Boolean) {
        retryRequests.update { requests -> requests.filterNot { it.id == requestId } }
        retrying.value = retryRequests.value.isNotEmpty()
        retryCompleted.value = success
    }""",
    """    @Synchronized
    fun requestRetry(chapterId: Long, pageIndex: Int, includeVisible: Boolean = false) {
        val request = RetryRequest(++nextRetryId, chapterId, pageIndex)
        retryRequests.update { it + request }
        primaryRetrySuccess[request.id] = true
        visibleRetrySuccess[request.id] = true
        retrying.value = true
        retryCompleted.value = false
        if (includeVisible) visibleRetryRequests.tryEmit(VisibleRetryRequest(request.id, chapterId, pageIndex))
    }

    @Synchronized
    fun beginVisibleRetry(requestId: Long, chapterId: Long, pageIndex: Int): Boolean {
        val added = activeVisibleRetryTasks.add(VisibleRetryKey(requestId, chapterId, pageIndex))
        if (added) {
            visibleRetrySuccess.putIfAbsent(requestId, true)
            retrying.value = true
            retryCompleted.value = false
        }
        return added
    }

    @Synchronized
    fun finishVisibleRetry(requestId: Long, chapterId: Long, pageIndex: Int, success: Boolean) {
        if (!activeVisibleRetryTasks.remove(VisibleRetryKey(requestId, chapterId, pageIndex))) return
        visibleRetrySuccess[requestId] = (visibleRetrySuccess[requestId] ?: true) && success
        updateRetryStatus()
    }

    @Synchronized
    fun finishRetry(requestId: Long, success: Boolean) {
        retryRequests.update { requests -> requests.filterNot { it.id == requestId } }
        primaryRetrySuccess[requestId] = success
        updateRetryStatus()
    }

    private fun updateRetryStatus() {
        val pending = retryRequests.value.isNotEmpty() || activeVisibleRetryTasks.isNotEmpty()
        retrying.value = pending
        if (!pending) {
            retryCompleted.value = primaryRetrySuccess.values.all { it } && visibleRetrySuccess.values.all { it }
            primaryRetrySuccess.clear()
            visibleRetrySuccess.clear()
        }
    }""",
    "Add visible-page retry broadcast and completion tracking",
)
write(path, value)

# 5) All explicit cancellation paths wake OCR; a completed drawn selection does not.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/SelectionOverlay.kt"
value = read(path)
value = once(value, "BackHandler { TranslationWindowState.selecting.value = false }",
              "BackHandler { TranslationWindowState.stopSelectionAndWakeOcr() }",
              "Wake OCR after Back cancels free selection")
value = once(
    value,
    "TranslationWindowState.selecting.value = false\n                    }\n                }\n            }",
    "TranslationWindowState.stopSelectionAndWakeOcr()\n                    }\n                }\n            }",
    "Wake OCR after toolbar tap cancels free selection",
)
value = once(value,
             ".clickable { TranslationWindowState.selecting.value = false }",
             ".clickable { TranslationWindowState.stopSelectionAndWakeOcr() }",
             "Wake OCR after the selection hint cancels free selection")
write(path, value)

path = "app/src/main/java/eu/kanade/presentation/reader/appbars/ReaderAppBars.kt"
value = read(path)
value = once(
    value,
    "                            TranslationWindowState.selecting.value = false\n                            TranslationWindowState.pending.value = emptyList()",
    "                            TranslationWindowState.stopSelectionAndWakeOcr()\n                            TranslationWindowState.pending.value = emptyList()",
    "Wake OCR when the free-selection toolbar button is turned off",
)
call = "TranslationWindowState.requestRetry(chapterId, pageIndex)"
if value.count(call) != 2:
    raise SystemExit(f"ReaderAppBars visible retry: expected two calls, found {value.count(call)}")
value = value.replace(call, "TranslationWindowState.requestRetry(chapterId, pageIndex, includeVisible = true)")
write(path, value)

for path in [
    "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationExperienceWindow.kt",
    "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationWindow.kt",
]:
    value = read(path)
    call = "TranslationWindowState.requestRetry(chapterId, pageIndex)"
    if call not in value:
        raise SystemExit(f"{path}: visible retry call not found")
    value = value.replace(call, "TranslationWindowState.requestRetry(chapterId, pageIndex, includeVisible = true)")
    if path.endswith("TranslationExperienceWindow.kt"):
        value = value.replace(
            "else -> \"إعادة فحص وترجمة الصفحة الحالية\"",
            "else -> \"إعادة فحص الصفحة وما يظهر على الشاشة\"",
        )
        value = value.replace(
            "يعيد قراءة الصفحة الحالية بالمستوى الدقيق ويتجاوز كاش نتيجة الصفحة؛ يمكن الضغط مرة أخرى لطلب إعادة جديدة.",
            "يعيد قراءة الصفحة الحالية والمناطق الظاهرة على الشاشة، ويحتفظ بالترجمات خارج الإطار المرئي.",
        )
    write(path, value)

# 6) Other visible webtoon holders join the retry request and process only their current viewport.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/viewer/webtoon/WebtoonPageHolder.kt"
value = read(path)
value = add_import(value, "import kotlinx.coroutines.flow.collectLatest", "import kotlinx.coroutines.flow.collect", "Import visible retry collector")
value = once(
    value,
    "    private var translationRetryJob: Job? = null\n",
    "    private var translationRetryJob: Job? = null\n    private var visibleRetryJob: Job? = null\n    private var selectionWakeJob: Job? = null\n",
    "Track viewport retry and selection wake subscriptions",
)
bind_anchor = """        selectionJob?.cancel()
        selectionJob = scope.launch {
            TranslationWindowState.selections.collect { selection ->"""
addition = """        selectionWakeJob?.cancel()
        selectionWakeJob = scope.launch {
            TranslationWindowState.selectionStopRequests.collect {
                val current = this@WebtoonPageHolder.page ?: return@collect
                if (
                    current.status == Page.State.Ready &&
                    frame.visibleImageFractions() != null &&
                    translationPreferences.enabled().get() &&
                    !translationComplete &&
                    !translationInFlight
                ) {
                    setImage()
                }
            }
        }
        visibleRetryJob?.cancel()
        visibleRetryJob = scope.launch {
            TranslationWindowState.visibleRetryRequests.collect { request ->
                val current = this@WebtoonPageHolder.page ?: return@collect
                val currentChapterId = current.chapter.chapter.id ?: return@collect
                if (
                    currentChapterId != request.chapterId ||
                    current.index == request.pageIndex ||
                    !translationPreferences.enabled().get()
                ) return@collect
                val visibleBounds = android.graphics.Rect()
                if (!frame.getGlobalVisibleRect(visibleBounds) || visibleBounds.isEmpty) return@collect
                if (!TranslationWindowState.beginVisibleRetry(request.id, currentChapterId, current.index)) {
                    return@collect
                }
                var success = false
                try {
                    val ready = current.statusFlow.first {
                        it == Page.State.Ready || it is Page.State.Error
                    }
                    if (ready == Page.State.Ready && frame.visibleImageFractions() != null) {
                        success = setImage(forceRetranslate = true)
                    }
                } finally {
                    TranslationWindowState.finishVisibleRetry(
                        request.id,
                        currentChapterId,
                        current.index,
                        success,
                    )
                }
            }
        }
"""
value = once(value, bind_anchor, addition + bind_anchor, "Subscribe visible webtoon holders to OCR wake and retry")
value = once(
    value,
    "        selectionJob?.cancel()\n        selectionJob = null\n        originalImageBytes = null",
    "        selectionJob?.cancel()\n        selectionJob = null\n        selectionWakeJob?.cancel()\n        selectionWakeJob = null\n        visibleRetryJob?.cancel()\n        visibleRetryJob = null\n        originalImageBytes = null",
    "Cancel viewport and wake subscriptions when a webtoon holder is recycled",
)
write(path, value)

# Pager is a single visible page/spread; wake its foreground page when the pen is cancelled.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/viewer/pager/PagerPageHolder.kt"
value = read(path)
value = add_import(value, "import kotlinx.coroutines.flow.collectLatest", "import kotlinx.coroutines.flow.collect", "Import selection wake collector")
value = once(
    value,
    "    private var selectionJob: Job? = null\n",
    "    private var selectionJob: Job? = null\n    private var selectionWakeJob: Job? = null\n",
    "Track selection-exit OCR wake subscription",
)
anchor = "        selectionJob = scope.launch {\n            TranslationWindowState.selections.collect { selection ->"
wake = """        selectionWakeJob = scope.launch {
            TranslationWindowState.selectionStopRequests.collect {
                if (
                    PageOrder.selectedPage() == (page.chapter.chapter.id to page.index) &&
                    page.status == Page.State.Ready &&
                    translationPreferences.enabled().get() &&
                    !translationComplete &&
                    !translationInFlight
                ) {
                    setImage()
                }
            }
        }
"""
value = once(value, anchor, wake + anchor, "Wake the current pager page after pen cancellation")
value = once(
    value,
    "        selectionJob?.cancel()\n        selectionJob = null\n        originalImageBytes = null",
    "        selectionJob?.cancel()\n        selectionJob = null\n        selectionWakeJob?.cancel()\n        selectionWakeJob = null\n        originalImageBytes = null",
    "Cancel pager selection wake subscription when detached",
)
write(path, value)

# 7) Focused regressions for Latin/numeric recovery and Auto's Latin model route.
path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLookTest.kt"
value = read(path)
test = """    @Test
    fun shortLowConfidenceLatinWordsAndPhrasesAreSentForASecondLook() {
        listOf("yes", "boss", "thank").forEach { word ->
            UncertainTextDetector.reasons(line(word, 0.50f), "auto").isNotEmpty() shouldBe true
            UncertainTextDetector.reasons(line(word, 0.80f), "auto").shouldBeEmpty()
        }
        UncertainTextDetector.reasons(line("i see", 0.50f), "auto").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("i see", 0.80f), "auto").shouldBeEmpty()
        UncertainTextDetector.reasons(line("n no", 0.50f), "auto").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("ML text", null), "auto").shouldBeEmpty()
        UncertainTextDetector.reasons(line("ML text", 0.40f), "auto").shouldBeEmpty()
        DoubtedReading.isDoubted(line("boss", 0.50f), "auto") shouldBe true
        DoubtedReading.isDoubted(line("boss", 0.90f), "auto") shouldBe false
    }

    @Test
    fun shortNumericTokensAreReconsideredWithoutRewritingGenuineLongerNumbers() {
        UncertainTextDetector.reasons(line("10", 0.99f), "auto").isNotEmpty() shouldBe true
        DoubtedReading.isDoubted(line("10", 0.99f), "auto") shouldBe true
        DoubtedReading.isDoubted(line("2026", 0.99f), "auto") shouldBe false
    }

"""
value = add_before_final_brace(value, test, "Add Latin and numeric OCR recovery tests")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/OcrLanguageProfilesTest.kt"
value = read(path)
test = """    @Test
    fun autoRoutesStronglyLatinPageEvidenceToTheLatinRecognizerOnly() {
        val english = listOf(
            TextBlock(android.graphics.Rect(0, 0, 100, 20), "AND STICK CLOSE TO"),
            TextBlock(android.graphics.Rect(0, 30, 80, 50), "boss"),
        )
        OcrLanguageProfiles.recognitionLanguage("auto", english) shouldBe "und-Latn"
        OcrLanguageProfiles.prefersLatin("auto", english) shouldBe true

        val shortYes = listOf(TextBlock(android.graphics.Rect(0, 60, 80, 80), "yes"))
        OcrLanguageProfiles.recognitionLanguage("auto", shortYes) shouldBe "und-Latn"
        OcrLanguageProfiles.prefersLatin("auto", shortYes) shouldBe true
        val shortNo = listOf(TextBlock(android.graphics.Rect(0, 60, 80, 80), "no"))
        OcrLanguageProfiles.recognitionLanguage("auto", shortNo) shouldBe "und-Latn"
        OcrLanguageProfiles.prefersLatin("auto", shortNo) shouldBe true

        val mixed = english + TextBlock(android.graphics.Rect(0, 90, 100, 120), "こんにちは")
        OcrLanguageProfiles.recognitionLanguage("auto", mixed) shouldBe "auto"
        OcrLanguageProfiles.prefersLatin("auto", mixed) shouldBe false
        OcrLanguageProfiles.recognitionLanguage("en", english) shouldBe "en"
    }

"""
value = add_before_final_brace(value, test, "Test conservative Auto Latin model routing")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngineTest.kt"
value = read(path)
value = once(
    value,
    "        var lastExisting: List<TextBlock> = emptyList()\n",
    "        var lastExisting: List<TextBlock> = emptyList()\n        var lastLanguage: String? = null\n",
    "Capture language selected for Auto PP recovery tests",
)
value = once(
    value,
    "            fullPageCalls++\n            return fullPage(bitmap, sourceLanguage)",
    "            fullPageCalls++\n            lastLanguage = sourceLanguage\n            return fullPage(bitmap, sourceLanguage)",
    "Record the full-page PP language",
)
value = once(
    value,
    "            uncoveredCalls++\n            lastExisting = alreadyRead",
    "            uncoveredCalls++\n            lastLanguage = sourceLanguage\n            lastExisting = alreadyRead",
    "Record the uncovered-region PP language",
)
value = add_before_final_brace(value, """    @Test
    fun twoAndThreeLetterEnglishTokensUseTheLatinPpRecognizerInAutoMode() = runBlocking {
        val shortWord = block(1, 1, "yes", confidence = 0.35f)
        val mlKit = FakeMlKit { _, _ -> listOf(shortWord) }
        val paddle = FakePaddle(
            fullPage = { _, _ -> error("Successful missed-region pass must not run a full-page fallback") },
            uncovered = { _, _, _ -> emptyList() },
        )
        val result = AscentAutoOcrEngine(mlKit, paddle).recognise(page(), TranslationLanguages.AUTO)

        assertEquals("und-Latn", paddle.lastLanguage)
        assertEquals(listOf("yes"), result.map { it.text })
        assertEquals(1, paddle.uncoveredCalls)
    }
""", "Test Latin PP routing for very short Auto-language dialogue")
test = """    @Test
    fun autoRoutesAnEnglishOnlyPagesMissedRegionsThroughTheLatinPpRecognizer() = runBlocking {
        val mlKit = FakeMlKit { _, _ ->
            listOf(block(1, 1, "The hero stays close to his boss", confidence = 0.92f))
        }
        val paddle = FakePaddle(
            fullPage = { _, _ -> emptyList() },
            uncovered = { _, _, _ -> listOf(block(25, 25, "missed English word")) },
        )
        val result = AscentAutoOcrEngine(mlKit, paddle).recognise(page(), TranslationLanguages.AUTO)

        assertTrue(result.any { it.text == "missed English word" })
        assertEquals("und-Latn", paddle.lastLanguage)
    }

"""
value = add_before_final_brace(value, test, "Test the Auto Latin PP fallback path")
write(path, value)

print("Applied selective Latin OCR recovery, pen-exit wakeup and visible-viewport retry.")
