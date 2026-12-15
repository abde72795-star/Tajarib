#!/usr/bin/env python3
"""Apply OCR tolerance and reliable page-retranslation fixes to the pinned Shinpo tree."""
from __future__ import annotations
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_ocr_tolerance_and_retry.py <shinpo-source-root>")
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

def add_before_final_brace(value: str, addition: str, label: str) -> str:
    index = value.rfind("\n}")
    if index < 0:
        raise SystemExit(f"{label}: class closing brace not found")
    return value[:index] + "\n" + addition.rstrip() + value[index:]

# 1) Preserve legitimate one-letter Latin dialogue and lower the tiny-text geometry floor.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/OcrPostProcessor.kt"
value = read(path)
value = once(
    value,
    "        val confidenceThreshold = confidenceThresholdPercent.coerceIn(0, 100) / 100f",
    """        val configuredThreshold = confidenceThresholdPercent.coerceIn(0, 100) / 100f
        val letterCount = text.count(Char::isLetter)
        val textHeightFloor = maxOf(3f, minOf(pageWidth, pageHeight) * 0.0045f)
        // Tiny bubbles and one-to-three-letter words must not inherit the full-page confidence floor.
        val shortOrSmall = letterCount <= 3 || (bottom - top) < textHeightFloor * 1.6f
        val confidenceThreshold = if (shortOrSmall) minOf(configuredThreshold, 0.35f) else configuredThreshold""",
    "Use a calibrated confidence ceiling for short/small lettering",
)
value = once(
    value,
    """        val minimumLetters = when {
            profile.script == CandidateScript.CJK -> 1
            else -> 2
        }""",
    """        val minimumLetters = when {
            profile.script == CandidateScript.CJK -> 1
            profile.script == CandidateScript.LATIN && value.length == 1 && value[0] in "AI" -> 1
            else -> 2
        }""",
    "Keep standalone Latin I/A dialogue",
)
value = once(
    value,
    "val minTextHeight = maxOf(3f, minOf(pageWidth, pageHeight) * 0.006f)",
    "val minTextHeight = maxOf(3f, minOf(pageWidth, pageHeight) * 0.0045f)",
    "Lower minimum accepted text height",
)
write(path, value)

# 2) Lower detector probability floors modestly; retain script-specific manga behavior.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrMath.kt"
value = read(path)
value = once(value, "            0 -> 0.25f\n            1 -> 0.25f\n            else -> 0.20f",
              "            0 -> 0.22f\n            1 -> 0.22f\n            else -> 0.18f",
              "Lower Latin detector pixel thresholds")
value = once(value, "        1 -> 0.3f\n        else -> 0.4f",
              "        1 -> 0.22f\n        else -> 0.30f",
              "Lower medium/accurate detector component-score floors")
value = once(
    value,
    "        if (text.isBlank()) return false\n        var previous = ' '",
    """        if (text.isBlank()) return false
        // Short numeric-only decodes can be letter confusions (TO -> 10, IS -> 15).
        // Force the larger recogniser to inspect the original crop; never rewrite digits to letters.
        if (text.length in 1..2 && text.all(Char::isDigit)) return false
        var previous = ' '""",
    "Force a full pass for ambiguous very-short numeric decodes",
)
write(path, value)

# Keep the probability-map density floor permissive enough for thin lettering.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrEngine.kt"
value = read(path)
value = once(value, "minDensity = if (manga) 0.006f else 0.008f",
              "minDensity = if (manga) 0.006f else 0.0065f",
              "Lower detector density floor for faint/thin Latin strokes")
write(path, value)

# 3) Small detector boxes and secondary recovery must not discard faint text prematurely.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlanner.kt"
value = read(path)
value = once(value, "private const val MIN_SIDE = 5", "private const val MIN_SIDE = 3",
              "Retain smaller detector fragments for recognition")
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngine.kt"
value = read(path)
value = once(value, "private const val REPLACE_CONFIDENCE = 0.6f",
              "private const val REPLACE_CONFIDENCE = 0.50f",
              "Allow a stronger PP reading to replace a doubtful ML Kit line")
value = once(value, "private const val ADD_CONFIDENCE = 0.5f",
              "private const val ADD_CONFIDENCE = 0.40f",
              "Allow useful low-confidence missed-region additions")
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageWindows.kt"
value = read(path)
value = once(value, "const val ADD_CONFIDENCE = 0.5f", "const val ADD_CONFIDENCE = 0.40f",
              "Lower supplemental missed-line floor")
write(path, value)

# 4) A short numeric-only OCR result is suspicious even when its mean CTC score is high.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
value = read(path)
value = once(
    value,
    """    private fun needsConfidenceRetry(blocks: List<TextBlock>, sureThreshold: Float): Boolean {
        if (blocks.isEmpty()) return true
        val confidences = blocks.mapNotNull { it.confidence?.takeIf(Float::isFinite) }""",
    """    private fun needsConfidenceRetry(blocks: List<TextBlock>, sureThreshold: Float): Boolean {
        if (blocks.isEmpty()) return true
        if (blocks.any { block ->
                val text = block.text.trim()
                text.length <= 2 && text.isNotEmpty() && text.all(Char::isDigit)
            }
        ) return true
        val confidences = blocks.mapNotNull { it.confidence?.takeIf(Float::isFinite) }""",
    "Schedule a second OCR pass for likely I/S-to-1/5 confusions",
)
write(path, value)

# Do not rewrite numeric OCR output into letters from language context.
# Ambiguous short numeric quick-pass results are retried by the larger recogniser below.

# 5) Auto OCR must re-check short digit-only ML Kit tokens with PP-OCR.
# A short "10" can be a visual TO/IO confusion. Keep it as a candidate for the
# second recogniser instead of treating it as a completed, confident region.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngine.kt"
value = read(path)
value = once(
    value,
    """        val script = UncertainTextDetector.scriptOf(line, language)
        if (script != Script.LATIN && script != Script.OTHER) return false
        val text = line.text
        if (text.isBlank() || text.any { it.code >= 0x250 }) return false
        val visibleCharacters = text.count { !it.isWhitespace() }""",
    """        val text = line.text
        if (text.isBlank() || text.any { it.code >= 0x250 }) return false
        val compact = text.filterNot(Char::isWhitespace)
        // Re-read short numeric-only strings, even at high ML Kit confidence. Never rewrite them.
        if (compact.length in 1..2 && compact.all(Char::isDigit)) return true
        val script = UncertainTextDetector.scriptOf(line, language)
        if (script != Script.LATIN && script != Script.OTHER) return false
        val visibleCharacters = text.count { !it.isWhitespace() }""",
    "Recheck short digit-only ML Kit readings with PP-OCR",
)
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngineTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun shortDigitOnlyMlKitReadingsAreRereadButLongNumbersAreNot() {
        val mistaken = block(1, 1, "10", confidence = 0.99f)
        val realYear = block(1, 1, "2026", confidence = 0.99f)
        assertTrue(DoubtedReading.isDoubted(mistaken, "en"))
        assertFalse(DoubtedReading.isDoubted(realYear, "en"))
    }

    @Test
    fun highConfidencePpReadingCanReplaceAnAmbiguousShortMlKitNumber() {
        val mistaken = block(1, 1, "10", confidence = 0.99f)
        val corrected = block(1, 1, "TO", confidence = 0.91f)
        val merged = DoubtedReading.merge(
            confident = emptyList(),
            doubted = listOf(mistaken),
            pp = listOf(corrected),
        )
        assertEquals(listOf("TO"), merged.lines.map { it.text })
        assertEquals(1, merged.replaced)
    }
""", "Add regressions for short digit lookalikes in Auto OCR")
write(path, value)

# 5b) Apply the same short-number second-look rule to Closer Look (ML Kit and other engines).
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLook.kt"
value = read(path)
value = once(
    value,
    """        val text = line.text
        val floor = confidenceFloor(scriptOf(line, language))
        if (floor <= 0f || text.isBlank()) return emptyList()
        val reasons = ArrayList<String>()""",
    """        val text = line.text
        if (text.isBlank()) return emptyList()
        val reasons = ArrayList<String>()
        val compact = text.filterNot(Char::isWhitespace)
        if (compact.length in 1..2 && compact.all(Char::isDigit)) {
            reasons += "short numeric lookalike"
        }
        val floor = confidenceFloor(scriptOf(line, language))
        if (floor <= 0f) return reasons""",
    "Trigger Closer Look for short numeric-only OCR results, including Latin",
)
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLookTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun shortDigitOnlyLatinTokensAreRecheckedWithoutALatinConfidenceFloor() {
        UncertainTextDetector.reasons(line("10", 0.99f), "en").contains("short numeric lookalike") shouldBe true
        UncertainTextDetector.reasons(line("2026", 0.99f), "en").shouldBeEmpty()
        UncertainTextDetector.reasons(line("TO", 0.99f), "en").shouldBeEmpty()
    }

    @Test
    fun validSecondReadingCanCorrectAShortNumericLookalike() {
        val original = line("10", 0.99f)
        OcrResultResolver.decide(original, "TO", 0.88f, Script.OTHER) shouldBe CloserLookDecision.TAKEN
        OcrResultResolver.decide(original, "10", 0.99f, Script.OTHER) shouldBe CloserLookDecision.AGREED
    }
""", "Add Closer Look regressions for short numeric glyph confusions")
write(path, value)

# The second-read confidence must also use all returned lines, not the single weakest line.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLook.kt"
value = read(path)
value = once(
    value,
    "val confidence = read.mapNotNull { it.confidence?.takeIf(Float::isFinite) }.minOrNull() ?: 0f",
    "val confidence = PaddleOcrMath.aggregateConfidence(read) ?: 0f",
    "Aggregate confidence across all lines returned by Closer Look",
)
write(path, value)

# 5c) Keep the merge regression below the newly calibrated 0.40 supplemental-add floor.
# A 0.40 PP-OCR line is now intentionally eligible; 0.39 must remain rejected.
path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLookTest.kt"
value = read(path)
# No-op guard: the failing fixture belongs to AscentAutoOcrEngineTest, not CloserLookTest.
path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/AscentAutoOcrEngineTest.kt"
value = read(path)
value = once(
    value,
    'line("weak", 0.4f, Rect(0, 500, 100, 520))',
    'line("weak", 0.39f, Rect(0, 500, 100, 520))',
    "Keep the weak-line merge fixture below the lowered 0.40 add threshold",
)
write(path, value)

# 5a) Split densely stacked detector rows at a slightly stronger horizontal valley.
# This prevents one CTC crop from containing two tightly spaced dialogue lines.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrMath.kt"
value = read(path)
value = once(
    value,
    "private const val SPLIT_VALLEY_SHARE = 0.06f",
    "private const val SPLIT_VALLEY_SHARE = 0.10f",
    "Separate tightly stacked dialogue lines inside dense detector components",
)
write(path, value)

# 5b) Aggregate confidence across the lines of one bubble. The weakest short line
# must not veto a much longer, clearly recognised sentence.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrMath.kt"
value = read(path)
value = once(
    value,
    "TextBlock(box, text, confidence = ordered.mapNotNull { it.confidence }.minOrNull(), angle = angle, corners = outline)",
    "TextBlock(box, text, confidence = aggregateConfidence(ordered), angle = angle, corners = outline)",
    "Use weighted confidence when merging stacked speech lines",
)
value = once(
    value,
    "TextBlock(bounds, text.toString(), confidence = ordered.mapNotNull { it.confidence }.minOrNull(), angle = angle, corners = outline)",
    "TextBlock(bounds, text.toString(), confidence = aggregateConfidence(ordered), angle = angle, corners = outline)",
    "Use weighted confidence when merging adjacent word fragments",
)
value = once(
    value,
    '''text = ordered.joinToString(separator = "") { it.text.replace("\\n", "").trim() },
                confidence = ordered.mapNotNull { it.confidence }.minOrNull(),''',
    '''text = ordered.joinToString(separator = "") { it.text.replace("\\n", "").trim() },
                confidence = aggregateTextConfidence(ordered.map { it.text to it.confidence }),''',
    "Use weighted confidence for merged vertical columns",
)
value = once(
    value,
    '''ordered.joinToString(separator = "") { it.text.replace("\\n", "").trim() },
                verticalSource = true,
                confidence = ordered.mapNotNull { it.confidence }.minOrNull(),''',
    '''ordered.joinToString(separator = "") { it.text.replace("\\n", "").trim() },
                verticalSource = true,
                confidence = aggregateConfidence(ordered),''',
    "Use weighted confidence for vertical line fragments",
)
helper = """    /** A speech block uses all recognised lines; a tiny weak line cannot veto the whole bubble. */
    internal fun aggregateConfidence(blocks: List<TextBlock>): Float? =
        aggregateTextConfidence(blocks.map { it.text to it.confidence })

    /** Confidence is weighted by alphanumeric content, not by the number of OCR boxes. */
    internal fun aggregateTextConfidence(lines: List<Pair<String, Float?>>): Float? {
        val known = lines.mapNotNull { (text, confidence) ->
            confidence?.takeIf { it.isFinite() && it in 0f..1f }?.let { score ->
                text.count(Char::isLetterOrDigit).coerceAtLeast(1).toLong() to score
            }
        }
        if (known.isEmpty()) return null
        val totalWeight = known.sumOf { it.first }
        if (totalWeight <= 0L) return null
        val weightedScore = known.sumOf { (weight, score) -> weight * score.toDouble() }
        return (weightedScore / totalWeight).toFloat().coerceIn(0f, 1f)
    }

"""
value = add_before_final_brace(value, helper, "Add weighted OCR confidence aggregation")
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
value = read(path)
value = once(
    value,
    "confidence = members.mapNotNull { it.confidence }.minOrNull(),",
    "confidence = PaddleOcrMath.aggregateConfidence(members),",
    "Use weighted confidence for caption columns",
)
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrMathTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun splitsTwoCloselyStackedLinesWhenTheDetectorComponentHasANarrowValley() {
        val hits = intArrayOf(100, 100, 100, 8, 100, 100, 100)
        val left = IntArray(hits.size) { 10 }
        val right = IntArray(hits.size) { 49 }
        val bands = PaddleOcrMath.splitRows(hits, left, right, 0, hits.lastIndex, minSize = 2)
        bands.size shouldBe 2
        bands[0][1] shouldBe 0
        bands[0][3] shouldBe 2
        bands[1][1] shouldBe 4
        bands[1][3] shouldBe 6
    }
""", "Add tightly stacked line split regression")
value = add_before_final_brace(value, """    @Test
    fun aTinyLowConfidenceLineDoesNotDiscardTheReadableRestOfOneBubble() {
        val confidence = PaddleOcrMath.aggregateTextConfidence(
            listOf(
                "This is a readable sentence" to 0.92f,
                "I" to 0.20f,
            ),
        )
        (confidence!! > 0.88f) shouldBe true
    }

    @Test
    fun confidenceOfSeveralEquallyShortLinesRemainsTheirAverage() {
        PaddleOcrMath.aggregateTextConfidence(
            listOf("NO" to 0.60f, "YES" to 0.80f),
        ) shouldBe 0.72f
    }

    @Test
    fun unknownLineConfidenceDoesNotReplaceKnownScores() {
        PaddleOcrMath.aggregateTextConfidence(
            listOf("Readable" to 0.90f, "Unknown" to null),
        ) shouldBe 0.90f
    }
""", "Add weighted multi-line bubble confidence regressions")
write(path, value)
print("Weighted confidence changes added to OCR patch script.");
# 6) Make retry requests durable and bind them to both chapter and page.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationWindowState.kt"
value = read(path)
value = once(value, "import kotlinx.coroutines.flow.MutableStateFlow",
              "import kotlinx.coroutines.flow.MutableStateFlow\nimport kotlinx.coroutines.flow.update",
              "Import StateFlow atomic update")
value = once(
    value,
    """    /** A one-shot retry request scoped to the visible page index (zero-based). */
    val retryPageIndex = MutableStateFlow<Int?>(null)
    val retryRequest = MutableStateFlow(0)
    /** True only while a user-requested retranslation is being processed. */
    val retrying = MutableStateFlow(false)
    /** Visual confirmation that the requested retranslation produced a translated page. */
    val retryCompleted = MutableStateFlow(false)""",
    """    /** Retry requests remain queued until the matching page holder can process them. */
    data class RetryRequest(val id: Long, val chapterId: Long, val pageIndex: Int)
    val retryRequests = MutableStateFlow<List<RetryRequest>>(emptyList())
    private var nextRetryId = 0L
    /** True while at least one user-requested retranslation is pending or running. */
    val retrying = MutableStateFlow(false)
    /** Visual confirmation that the latest requested retranslation produced a translated page. */
    val retryCompleted = MutableStateFlow(false)""",
    "Replace lossy index-only retry event with a durable targeted queue",
)
value = once(
    value,
    """    fun requestRetry(pageIndex: Int) {
        retryPageIndex.value = pageIndex
        retrying.value = true
        retryCompleted.value = false
        retryRequest.value += 1
    }

    fun finishRetry(success: Boolean) {
        retrying.value = false
        retryCompleted.value = success
    }""",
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
    "Queue page-specific retries and complete them by request ID",
)
write(path, value)

# 7) Expose the selected chapter and page as one stable retry target.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageOrder.kt"
value = read(path)
value = once(
    value,
    """    /** Zero-based index of the page the reader is on, or null before a page is selected. */
    fun selectedIndex(): Int? = position.takeIf { it.chapterId != null }?.index""",
    """    /** Stable target for a user action: chapter ID plus zero-based page index. */
    fun selectedPage(): Pair<Long, Int>? =
        position.chapterId?.let { chapterId -> chapterId to position.index }

    /** Zero-based index of the page the reader is on, or null before a page is selected. */
    fun selectedIndex(): Int? = selectedPage()?.second""",
    "Expose stable selected page identity",
)
write(path, value)

# 8) Both reader implementations observe the durable queue and wait until their page is ready.
retry_block = """        translationRetryJob = scope.launch {
            TranslationWindowState.retryRequest.drop(1).collectLatest {
                if (TranslationWindowState.retryPageIndex.value == page.index && page.status == Page.State.Ready) {
                    var success = false
                    try {
                        success = setImage(forceRetranslate = true)
                    } finally {
                        TranslationWindowState.finishRetry(success)
                    }
                }
            }
        }"""
retry_replacement = """        translationRetryJob = scope.launch {
            TranslationWindowState.retryRequests
                .map { requests ->
                    requests.firstOrNull { it.chapterId == page.chapter.chapter.id && it.pageIndex == page.index }
                }
                .filterNotNull()
                .distinctUntilChangedBy { it.id }
                .collectLatest { request ->
                    var success = false
                    var completed = false
                    try {
                        val ready = page.statusFlow.first {
                            it == Page.State.Ready || it is Page.State.Error
                        }
                        if (ready == Page.State.Ready) success = setImage(forceRetranslate = true)
                        completed = true
                    } finally {
                        // A recycled holder must not consume the request; a newly bound holder will resume it.
                        if (completed) TranslationWindowState.finishRetry(request.id, success)
                    }
                }
        }"""
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/viewer/pager/PagerPageHolder.kt"
value = read(path)
for import_line in [
    "import kotlinx.coroutines.flow.distinctUntilChangedBy",
    "import kotlinx.coroutines.flow.filterNotNull",
    "import kotlinx.coroutines.flow.first",
    "import kotlinx.coroutines.flow.map",
]:
    if import_line not in value:
        value = once(value, "import kotlinx.coroutines.flow.collectLatest",
                     "import kotlinx.coroutines.flow.collectLatest\n" + import_line,
                     "Add retry queue flow import " + import_line)
value = once(value, retry_block, retry_replacement, "Use durable retry queue in Pager holder")
write(path, value)

retry_webtoon = """        translationRetryJob = scope.launch {
            TranslationWindowState.retryRequest.drop(1).collectLatest {
                val current = this@WebtoonPageHolder.page
                if (current != null && TranslationWindowState.retryPageIndex.value == current.index && current.status == Page.State.Ready) {
                    var success = false
                    try {
                        success = setImage(forceRetranslate = true)
                    } finally {
                        TranslationWindowState.finishRetry(success)
                    }
                }
            }
        }"""
replacement_webtoon = """        translationRetryJob = scope.launch {
            TranslationWindowState.retryRequests
                .map { requests ->
                    val current = this@WebtoonPageHolder.page
                    current?.let { selected ->
                        requests.firstOrNull {
                            it.chapterId == selected.chapter?.chapter?.id && it.pageIndex == selected.index
                        }
                    }
                }
                .filterNotNull()
                .distinctUntilChangedBy { it.id }
                .collectLatest { request ->
                    val current = this@WebtoonPageHolder.page ?: return@collectLatest
                    var success = false
                    var completed = false
                    try {
                        val ready = current.statusFlow.first {
                            it == Page.State.Ready || it is Page.State.Error
                        }
                        if (ready == Page.State.Ready) success = setImage(forceRetranslate = true)
                        completed = true
                    } finally {
                        // Cancellation during rebind keeps the request queued for the replacement holder.
                        if (completed) TranslationWindowState.finishRetry(request.id, success)
                    }
                }
        }"""
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/viewer/webtoon/WebtoonPageHolder.kt"
value = read(path)
for import_line in [
    "import kotlinx.coroutines.flow.distinctUntilChangedBy",
    "import kotlinx.coroutines.flow.filterNotNull",
    "import kotlinx.coroutines.flow.first",
    "import kotlinx.coroutines.flow.map",
]:
    if import_line not in value:
        value = once(value, "import kotlinx.coroutines.flow.collectLatest",
                     "import kotlinx.coroutines.flow.collectLatest\n" + import_line,
                     "Add retry queue flow import " + import_line)
value = once(value, retry_webtoon, replacement_webtoon, "Use durable retry queue in Webtoon holder")
write(path, value)

# 9) Keep the older settings-panel entry point compatible with the durable request API.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationWindow.kt"
value = read(path)
value = once(
    value,
    "PageOrder.selectedIndex()?.let { TranslationWindowState.requestRetry(it) }",
    """PageOrder.selectedPage()?.let { (chapterId, pageIndex) ->
                            TranslationWindowState.requestRetry(chapterId, pageIndex)
                        }""",
    "Pass chapter and page identity from legacy retry button",
)
write(path, value)

# 9b) Keep the reader toolbar retry controls compatible with the chapter+page request API.
path = "app/src/main/java/eu/kanade/presentation/reader/appbars/ReaderAppBars.kt"
value = read(path)
if "import eu.kanade.tachiyomi.ui.reader.translate.PageOrder" not in value:
    value = once(
        value,
        "import eu.kanade.tachiyomi.ui.reader.translate.PageTranslationService",
        "import eu.kanade.tachiyomi.ui.reader.translate.PageOrder\nimport eu.kanade.tachiyomi.ui.reader.translate.PageTranslationService",
        "Import stable page identity into reader toolbar",
    )
old_retry_call = "TranslationWindowState.requestRetry((currentPage - 1).coerceAtLeast(0))"
new_retry_call = """PageOrder.selectedPage()?.let { (chapterId, pageIndex) ->
                            TranslationWindowState.requestRetry(chapterId, pageIndex)
                        }"""
retry_call_count = value.count(old_retry_call)
if retry_call_count != 2:
    raise SystemExit(f"Reader toolbar retry controls: expected two legacy calls, found {retry_call_count}")
value = value.replace(old_retry_call, new_retry_call)
write(path, value)

# 10) Add the retry control to the active popup UI (TranslationWindow delegates here).
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationExperienceWindow.kt"
value = read(path)
if "import eu.kanade.tachiyomi.ui.reader.translate.PageOrder" not in value:
    value = once(value, "import eu.kanade.tachiyomi.ui.reader.translate.PageTranslationService",
                 "import eu.kanade.tachiyomi.ui.reader.translate.PageOrder\nimport eu.kanade.tachiyomi.ui.reader.translate.PageTranslationService",
                 "Import selected page identity")
if "import eu.kanade.tachiyomi.ui.reader.translate.ui.TranslationWindowState" not in value:
    value = once(value, "import eu.kanade.tachiyomi.ui.reader.translate.TranslationPreferences",
                 "import eu.kanade.tachiyomi.ui.reader.translate.TranslationPreferences\nimport eu.kanade.tachiyomi.ui.reader.translate.ui.TranslationWindowState",
                 "Import retry queue state")
value = once(
    value,
    """        Row(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) {
                PopupChooser("من", lang(source), listOf(TranslationLanguages.AUTO to auto) + TranslationLanguages.display) { prefs.sourceLanguage().set(it) }
            }""",
    """        val retrying by TranslationWindowState.retrying.collectAsState()
        val retryCompleted by TranslationWindowState.retryCompleted.collectAsState()
        PopupButton(
            when {
                retrying -> "جاري إعادة OCR والترجمة..."
                retryCompleted -> "اكتملت إعادة الترجمة"
                else -> "إعادة فحص وترجمة الصفحة الحالية"
            },
        ) {
            PageOrder.selectedPage()?.let { (chapterId, pageIndex) ->
                TranslationWindowState.requestRetry(chapterId, pageIndex)
            }
        }
        Text(
            "يعيد قراءة الصفحة الحالية بالمستوى الدقيق ويتجاوز كاش نتيجة الصفحة؛ يمكن الضغط مرة أخرى لطلب إعادة جديدة.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontSize = 10.sp,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) {
                PopupChooser("من", lang(source), listOf(TranslationLanguages.AUTO to auto) + TranslationLanguages.display) { prefs.sourceLanguage().set(it) }
            }""",
    "Add a working retry button to the active popup",
)
write(path, value)

# 11) Regression tests for short text, thresholds, numeric ambiguity and selected-page identity.
path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/DetectionThresholdTest.kt"
value = read(path)
value = once(value, "PaddleOcrMath.detectionThreshold(0, manga = false) shouldBe 0.25f",
              "PaddleOcrMath.detectionThreshold(0, manga = false) shouldBe 0.22f",
              "Update fast Latin detector threshold test")
value = once(value, "PaddleOcrMath.detectionBoxScoreFloor(1) shouldBe 0.3f",
              "PaddleOcrMath.detectionBoxScoreFloor(1) shouldBe 0.22f",
              "Update medium detector component floor test")
value = once(value, "PaddleOcrMath.detectionBoxScoreFloor(2) shouldBe 0.4f",
              "PaddleOcrMath.detectionBoxScoreFloor(2) shouldBe 0.30f",
              "Update accurate detector component floor test")
value = add_before_final_brace(value, """    @Test
    fun shortNumericQuickResultsAreSentToTheLargerRecognizer() {
        PaddleOcrMath.isCleanQuickText("10") shouldBe false
        PaddleOcrMath.isCleanQuickText("15") shouldBe false
        PaddleOcrMath.isCleanQuickText("2026") shouldBe true
        PaddleOcrMath.isCleanQuickText("IS") shouldBe true
    }
""", "Add short numeric quick-pass regression")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/OcrPostProcessorTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun keepsStandaloneLatinIAndAWhileRejectingArbitraryOneLetterNoise() {
        valid("I") shouldBe true
        valid("A") shouldBe true
        valid("X") shouldBe false
    }

    @Test
    fun shortLetteringIsNotHeldToTheFullPageConfidenceThreshold() {
        OcrPostProcessor.isAcceptedCandidate(
            text = "I", left = 10, top = 10, right = 14, bottom = 16,
            pageWidth = 100, pageHeight = 1000, confidence = 0.40f,
            confidenceThresholdPercent = 90, backgroundIsClean = { true },
        ) shouldBe true
        OcrPostProcessor.isAcceptedCandidate(
            text = "HELLO", left = 10, top = 10, right = 60, bottom = 30,
            pageWidth = 100, pageHeight = 1000, confidence = 0.40f,
            confidenceThresholdPercent = 90, backgroundIsClean = { true },
        ) shouldBe false
    }

    @Test
    fun shorterGlyphHeightFloorPreservesSmallDialogue() {
        OcrPostProcessor.isValidCandidate(
            text = "HELLO", left = 10, top = 10, right = 40, bottom = 15,
            pageWidth = 1000, pageHeight = 1000, confidence = null,
            confidenceThreshold = 0f,
        ) shouldBe true
    }
""", "Add small/short OCR acceptance regressions")
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/PageOrderTest.kt"
value = read(path)
value = add_before_final_brace(value, """    @Test
    fun selectedPageIdentityIncludesTheChapter() {
        PageOrder.moveTo(chapterId = 55L, index = 7, nextChapterId = 56L)
        PageOrder.selectedPage() shouldBe (55L to 7)
        PageOrder.selectedIndex() shouldBe 7
    }
""", "Test stable selected-page target")
write(path, value)

print("OCR tolerance and retry-queue patch applied.")
print("Updated: confidence/geometry floors, short numeric second-look, weighted bubble confidence, durable chapter+page retry queue and active popup control.")
print("Preserved: source bubble boxes, per-bubble result mapping, translation batch tiers and background erase/render implementation.")
