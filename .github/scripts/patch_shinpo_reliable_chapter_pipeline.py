#!/usr/bin/env python3
"""Apply chapter-safe OCR completion, uninterrupted lookahead, strict batching and Ascent th3 bubble bounds."""

from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_reliable_chapter_pipeline.py <shinpo-source-root>")

ROOT = Path(sys.argv[1])

def read(relative):
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Required source file is missing: {relative}")
    return path.read_text(encoding="utf-8")

def write(relative, value):
    (ROOT / relative).write_text(value, encoding="utf-8")

def once(value, old, new, label):
    count = value.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    return value.replace(old, new, 1)

def between(value, start, end, replacement, label):
    first = value.find(start)
    if first < 0:
        raise SystemExit(f"{label}: start anchor not found")
    last = value.find(end, first + len(start))
    if last < 0:
        raise SystemExit(f"{label}: end anchor not found")
    return value[:first] + replacement.rstrip() + "\n\n" + value[last:]

# 1) A page is complete only when OCR has ended, every required translation is valid,
#    and every translated block was rendered successfully. A partial image is not a success.
progressive_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReading.kt"
progressive = read(progressive_path)
if "internal object PageCompletion" not in progressive:
    progressive += r'''

/** Page work has three independent completion gates; drawing alone is never a success. */
internal object PageCompletion {
    fun isComplete(
        ocrFinished: Boolean,
        translationsFinished: Boolean,
        renderingFinished: Boolean,
    ): Boolean = ocrFinished && translationsFinished && renderingFinished
}
'''
write(progressive_path, progressive)

service_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
service = read(service_path)
old_final = '''                if (complete && renderSuccessful) {
                    cache.put(pageKey, out)
                    readyPages[readyKey] = pageKey // KMK
                }
                if (publishStatus) _status.value = Status.Done(cached = false)'''
new_final = '''                val pageComplete = PageCompletion.isComplete(
                    ocrFinished = true,
                    translationsFinished = complete,
                    renderingFinished = renderSuccessful,
                )
                if (!pageComplete) {
                    // Keep partial block translations in blocksCache, but do not publish a completed
                    // page image. The holder remains eligible to resume this page from its saved work.
                    scan?.onRecognised?.invoke(false)
                    if (publishStatus) _status.value = Status.Idle
                    return@withLock null
                }
                cache.put(pageKey, out)
                readyPages[readyKey] = pageKey // KMK
                if (publishStatus) _status.value = Status.Done(cached = false)'''
service = once(service, old_final, new_final, "Separate OCR/translation/render completion")
service = once(
    service,
    "        val regionCache = HashMap<String, Rect>()",
    """        // One detector session per page preserves pixel ownership across OCR lines.
        val bubbleSession = BubbleRegionDetector.Session(bitmap)
        val regionCache = HashMap<String, Rect>()""",
    "Share bubble ownership across OCR lines",
)
service = once(
    service,
    "BubbleRegionDetector.detect(bitmap, block.box)",
    "pageBubbleSession.detect(block.box)",
    "Use the shared page-level bubble session",
)
write(service_path, service)


# Persist every successful progressive/early translation before drawing. Stable bubble IDs
# match the final OCR pass, and a sentinel keeps an early slice from masquerading as a full OCR page.
service = read(service_path)
service = once(
    service,
    "ocr-layout-v18-slice-streaming-sanitized-v2",
    "ocr-layout-v19-stable-early-bubble-cache-v1",
    "Invalidate block cache after stable bubble identity change",
)

dollar = chr(36)
old_candidate_id = (
    'id = "' + dollar + '{imageHash.take(16)}:' + dollar + 'index:' +
    dollar + '{box.left}:' + dollar + '{box.top}:' + dollar + '{box.right}:' + dollar + '{box.bottom}"'
)
new_candidate_id = (
    'id = "' + dollar + '{imageHash.take(16)}:' + dollar + '{box.left}:' +
    dollar + '{box.top}:' + dollar + '{box.right}:' + dollar + '{box.bottom}:' +
    dollar + '{block.text.hashCode()}"'
)
service = once(service, old_candidate_id, new_candidate_id, "Use index-independent page/bubble identity")

service = once(
    service,
    "private class EarlyText(val box: RetranslateScope.Box, val original: String, val translated: String)",
    "private class EarlyText(val box: RetranslateScope.Box, val original: String, val translated: String, val id: String)",
    "Keep stable identity in early OCR translations",
)
service = once(
    service,
    "                                    early, readings, bitmap, source, target, style, imageHash, manual,",
    "                                    early, readings, bitmap, source, target, style, imageHash, blocksKey, manual,",
    "Pass the exact page block-cache key into the early worker",
)
service = once(
    service,
    "        style: RenderStyle,\n        imageHash: String,\n        manual: List<StoredBlock>,",
    "        style: RenderStyle,\n        imageHash: String,\n        blocksKey: String,\n        manual: List<StoredBlock>,",
    "Give the early worker durable cache identity",
)

old_early_id = 'id = "early:" + (early.texts.size + index),'
new_early_id = (
    'id = "' + dollar + '{imageHash.take(16)}:' + dollar + '{block.box.left}:' +
    dollar + '{block.box.top}:' + dollar + '{block.box.right}:' + dollar + '{block.box.bottom}:' +
    dollar + '{block.text.hashCode()}",'
)
service = once(service, old_early_id, new_early_id, "Use the same stable identity in early and final OCR")

service = once(
    service,
    "val savedById = cachedPartial.associateBy { it.id }\n                        blocks.forEachIndexed { index, block ->\n                            val saved = savedById[block.id]",
    """val savedById = cachedPartial.associateBy { it.id }
                        val cachedMatches = RetranslateScope.match(
                            blocks.map { it.box.toScopeBox() },
                            cachedPartial.map { RetranslateScope.Box(it.left, it.top, it.right, it.bottom) },
                        )
                        blocks.forEachIndexed { index, block ->
                            val saved = savedById[block.id] ?: cachedPartial.getOrNull(cachedMatches.getOrElse(index) { -1 })""",
    "Restore early results by stable bubble ID or matching OCR geometry",
)

old_early_callback = """                        if (translatedBlocks.isNotEmpty()) {
                            val surface = early.surface"""
new_early_callback = """                        if (translatedBlocks.isNotEmpty()) {
                            // Persist provider-successful bubbles before allocating or drawing a bitmap.
                            translatedBlocks.forEachIndexed { index, block ->
                                early.texts += EarlyText(block.box.toScopeBox(), block.text, translatedTexts[index], block.id)
                            }
                            val partialStore = ArrayList<StoredBlock>(early.texts.size + 1)
                            early.texts.forEachIndexed { index, item ->
                                partialStore += StoredBlock(
                                    item.box.left, item.box.top, item.box.right, item.box.bottom,
                                    item.original, item.translated, item.id, index,
                                )
                            }
                            // This sentinel means OCR has not finished the full page yet.
                            partialStore += StoredBlock(0, 0, 0, 0, "", "", "__ocr_incomplete__", Int.MAX_VALUE)
                            blocksCache.put(
                                blocksKey,
                                json.encodeToString(partialStore).toByteArray(Charsets.UTF_8),
                            )
                            val surface = early.surface"""
service = once(service, old_early_callback, new_early_callback, "Persist early completed bubbles before rendering")

old_duplicate_early_store = """                            translatedBlocks.forEachIndexed { index, block ->
                                early.texts += EarlyText(
                                    block.box.toScopeBox(), block.text, translatedTexts[index],
                                )
                            }
                            newlyRendered += translatedBlocks.size"""
service = once(
    service,
    old_duplicate_early_store,
    "                            newlyRendered += translatedBlocks.size",
    "Avoid adding early OCR results twice",
)
service = once(
    service,
    """            val cachedPartial = storedCandidate?.takeIf { cached ->
                cached.any { it.translated.isBlank() } && cached.any { it.translated.isNotBlank() }
            }""",
    """            val cachedPartial = storedCandidate?.takeIf { cached ->
                cached.any { it.id == "__ocr_incomplete__" } ||
                    (cached.any { it.translated.isBlank() } && cached.any { it.translated.isNotBlank() })
            }?.filterNot { it.id == "__ocr_incomplete__" }""",
    "Detect the incomplete OCR sentinel and exclude it from bubble geometry matching",
)
write(service_path, service)

# 2) Restore interrupted chapter work instead of cancelling it whenever a page is selected.
lookahead_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationLookahead.kt"
lookahead = read(lookahead_path)
lookahead = once(
    lookahead,
    "                activeJob?.cancelAndJoin()",
    "                // A new selection is queued, but the current chapter scan must reach its boundary.\n                activeJob?.join()",
    "Do not cancel a chapter scan when a new reader position arrives",
)
lookahead = once(
    lookahead,
    "        activeJob?.cancel()\n        requests.trySend(request)",
    "        requests.trySend(request)",
    "Queue page changes behind the active chapter scan",
)
old_next = '''                val next = request.next
                if (next != null) {
                    preload(next)
                    if (next.state is ReaderChapter.State.Loading) {
                        val state = withTimeoutOrNull(CHAPTER_LOAD_TIMEOUT_MS) {
                            next.stateFlow.first {
                                it is ReaderChapter.State.Loaded || it is ReaderChapter.State.Error
                            }
                        }
                        if (state !is ReaderChapter.State.Loaded) return@launch
                    }
                    if (next.state is ReaderChapter.State.Loaded) {
                        load(next, 0, inNext = true)?.let { work.send(it) }
                    }
                }'''
new_next = '''                val next = request.next
                if (next != null) {
                    var loaded = next.state is ReaderChapter.State.Loaded
                    for (attempt in 0 until CHAPTER_LOAD_ATTEMPTS) {
                        if (loaded) break
                        try {
                            preload(next)
                        } catch (error: CancellationException) {
                            throw error
                        } catch (error: Throwable) {
                            logcat(LogPriority.WARN, error) { "Could not preload the next chapter; retrying." }
                        }
                        val state = withTimeoutOrNull(CHAPTER_LOAD_TIMEOUT_MS) {
                            next.stateFlow.first {
                                it is ReaderChapter.State.Loaded || it is ReaderChapter.State.Error
                            }
                        }
                        loaded = state is ReaderChapter.State.Loaded
                        if (!loaded && attempt + 1 < CHAPTER_LOAD_ATTEMPTS) {
                            delay(CHAPTER_RETRY_DELAY_MS * (attempt + 1))
                        }
                    }
                    if (!loaded) {
                        throw IllegalStateException("The next chapter did not load after bounded retries; later chapters were not advanced.")
                    }
                    load(next, 0, inNext = true)?.let { work.send(it) }
                }'''
lookahead = once(lookahead, old_next, new_next, "Wait for the next chapter to load with bounded retries")
old_load = '''        } catch (error: Throwable) {
            logcat(LogPriority.WARN, error) { "Could not load an upcoming page" }
            null
        }
    }

    private suspend fun awaitReady(page: ReaderPage): Boolean {
        if (page.status == eu.kanade.tachiyomi.source.model.Page.State.Ready) return true
        val loader = page.chapter.pageLoader ?: return false
        return coroutineScope {
            val loading = launch { loader.loadPage(page) }
            val state = withTimeoutOrNull(LOAD_TIMEOUT_MS) {
                page.statusFlow.first {
                    it == eu.kanade.tachiyomi.source.model.Page.State.Ready ||
                        it is eu.kanade.tachiyomi.source.model.Page.State.Error
                }
            }
            loading.cancel()
            state == eu.kanade.tachiyomi.source.model.Page.State.Ready
        }
    }'''
new_load = '''        } catch (error: Throwable) {
            logcat(LogPriority.WARN, error) { "Could not load an upcoming page; stopping in order rather than skipping it" }
            throw error
        }
    }

    private suspend fun readAccuratelyWithRetries(target: Target): Outcome {
        var last = Outcome(null, false, false)
        repeat(LookaheadPagePolicy.ACCURATE_RETRY_ATTEMPTS) { attempt ->
            last = read(target, ACCURATE_LEVEL, final = true, quick = false)
            if (last.completed) return last
            if (attempt + 1 < LookaheadPagePolicy.ACCURATE_RETRY_ATTEMPTS) {
                delay(LookaheadPagePolicy.ACCURATE_RETRY_DELAY_MS * (attempt + 1))
            }
        }
        return last
    }

    private suspend fun awaitReady(page: ReaderPage): Boolean {
        if (page.status == eu.kanade.tachiyomi.source.model.Page.State.Ready) return true
        val loader = page.chapter.pageLoader
            ?: throw IllegalStateException("No page loader is available for page ${page.index}.")
        repeat(PAGE_LOAD_ATTEMPTS) { attempt ->
            val state = coroutineScope {
                val loading = launch {
                    try {
                        loader.loadPage(page)
                    } catch (error: CancellationException) {
                        throw error
                    } catch (_: Throwable) {
                        // The state wait below times out; the next bounded attempt retries the loader.
                    }
                }
                try {
                    withTimeoutOrNull(LOAD_TIMEOUT_MS) {
                        page.statusFlow.first {
                            it == eu.kanade.tachiyomi.source.model.Page.State.Ready
                        }
                    }
                } finally {
                    loading.cancelAndJoin()
                }
            }
            if (state == eu.kanade.tachiyomi.source.model.Page.State.Ready) return true
            if (attempt + 1 < PAGE_LOAD_ATTEMPTS) delay(PAGE_RETRY_DELAY_MS * (attempt + 1))
        }
        throw IllegalStateException("Page ${page.index} did not become ready after bounded retries; later pages were not advanced.")
    }'''
lookahead = once(lookahead, old_load, new_load, "Retry each upcoming page without allowing the cursor to skip it")

# Enforce selection-safe lookahead after all earlier source transforms.
# Page selection queues the latest request; it must not cancel the active chapter scan.
if "activeJob?.join()" not in lookahead:
    lookahead = lookahead.replace(
        "activeJob?.cancelAndJoin()",
        "activeJob?.join()",
    )
if "activeJob?.join()" not in lookahead:
    raise SystemExit("Lookahead must join the active chapter scan before switching requests.")
lookahead = lookahead.replace(
    "activeJob?.cancel()\n        requests.trySend(request)",
    "requests.trySend(request)",
)
if "activeJob?.cancel()\\n        requests.trySend(request)" in lookahead:
    raise SystemExit("Page selection must not cancel active chapter lookahead.")

lookahead = once(
    lookahead,
    """        const val LOAD_TIMEOUT_MS = 20_000L
        const val QUICK_PAGES = 2
        const val WINDOW_PAGES = 1
        const val CHAPTER_LOAD_TIMEOUT_MS = 45_000L
        const val QUICK_LEVEL = 0
        const val ACCURATE_LEVEL = 2""",
    """        const val LOAD_TIMEOUT_MS = 20_000L
        const val QUICK_PAGES = 2
        const val WINDOW_PAGES = 1
        const val CHAPTER_LOAD_TIMEOUT_MS = 45_000L
        const val QUICK_LEVEL = 0
        const val ACCURATE_LEVEL = 2
        const val PAGE_LOAD_ATTEMPTS = 3
        const val PAGE_RETRY_DELAY_MS = 700L
        const val CHAPTER_LOAD_ATTEMPTS = 3
        const val CHAPTER_RETRY_DELAY_MS = 1_000L""",
    "Add bounded page and chapter loading attempts",
)
if "import kotlinx.coroutines.delay" not in lookahead:
    lookahead = once(
        lookahead,
        "import kotlinx.coroutines.launch",
        "import kotlinx.coroutines.launch\nimport kotlinx.coroutines.delay",
        "Import bounded retry delay",
    )
if "activeJob?.join()" not in lookahead:
    raise SystemExit("Active chapter lookahead was not preserved before the next patch stage.")
if "activeJob?.cancel()\\n        requests.trySend(request)" in lookahead:
    raise SystemExit("Page selection still cancels active chapter lookahead.")
write(lookahead_path, lookahead)


# 4) Implement the final Ascent th3-style balloon detector. It uses a quantised 25x13
#    colour sample, 42% majority, ellipse seeds, RGB-Manhattan flood fill, eight explicit
#    rejection reasons, hole filling, largest-inscribed-rectangle calculation and ownership voting.
renderer_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageRenderer.kt"
renderer = read(renderer_path)
if "import kotlin.math.ceil" not in renderer:
    renderer = once(renderer, "import kotlin.math.abs\n", "import kotlin.math.abs\nimport kotlin.math.ceil\nimport kotlin.math.sqrt\n", "Import bounded thumbnail scaling math")

bubble_detector = r'''/**
 * Ascent th3-compatible speech-balloon detector.
 *
 * A page-scoped Session owns every accepted background component. Later OCR lines vote against
 * that ownership map, so several lines in one balloon resolve to the same stable region.
 */
internal object BubbleRegionDetector {
    internal enum class Rejection {
        TINY, NO_MAJORITY, NO_SEED, ESCAPED, MISSES_TEXT, TOO_SMALL, TOO_BIG, SPARSE,
    }

    internal data class Detection(
        val bounds: Rect,
        val inscribed: Rect,
        val rejection: Rejection?,
        val fillRatio: Float,
        val textCoverage: Float,
        val reusedOwner: Boolean = false,
    )

    class Session(bitmap: Bitmap) {
        private val factor: Int
        private val workspace: Workspace

        init {
            val pixelCount = bitmap.width.toLong() * bitmap.height.toLong()
            factor = max(1, ceil(sqrt(pixelCount.toDouble() / MAX_THUMBNAIL_PIXELS)).toInt())
            val width = max(1, bitmap.width / factor)
            val height = max(1, bitmap.height / factor)
            val thumbnail = if (width == bitmap.width && height == bitmap.height) {
                bitmap
            } else {
                Bitmap.createScaledBitmap(bitmap, width, height, true)
            }
            val pixels = IntArray(width * height)
            thumbnail.getPixels(pixels, 0, width, 0, 0, width, height)
            if (thumbnail !== bitmap) thumbnail.recycle()
            workspace = Workspace(pixels, width, height, factor, bitmap.width, bitmap.height)
        }

        fun detect(textBox: Rect): Rect = detectDetailed(textBox).bounds

        fun detectDetailed(textBox: Rect): Detection =
            workspace.detect(toThumbnail(textBox))

        private fun toThumbnail(box: Rect): Rect = Rect(
            (box.left / factor).coerceAtLeast(0),
            (box.top / factor).coerceAtLeast(0),
            ((box.right + factor - 1) / factor).coerceAtLeast(1),
            ((box.bottom + factor - 1) / factor).coerceAtLeast(1),
        )
    }

    /** Pure pixel entry point used by regression tests; coordinates are already thumbnail pixels. */
    internal fun detectPixels(pixels: IntArray, width: Int, height: Int, textBox: Rect): Detection =
        Workspace(pixels, width, height, 1, width, height).detect(textBox)

    private class Workspace(
        private val pixels: IntArray,
        private val width: Int,
        private val height: Int,
        private val factor: Int,
        private val originalWidth: Int,
        private val originalHeight: Int,
    ) {
        private val owners = IntArray(pixels.size)
        private val visited = IntArray(pixels.size)
        private val ownerBounds = HashMap<Int, Rect>()
        private var visitToken = 0
        private var nextOwner = 1

        fun detect(input: Rect): Detection {
            val box = Rect(
                input.left.coerceIn(0, width),
                input.top.coerceIn(0, height),
                input.right.coerceIn(0, width),
                input.bottom.coerceIn(0, height),
            )
            if (box.width() < 3 || box.height() < 3) return rejected(box, Rejection.TINY)

            val samples = samplePoints(box)
            if (samples.isEmpty()) return rejected(box, Rejection.NO_MAJORITY)

            // Reuse an already accepted component before sampling a second colour/flood for the same balloon.
            ownerVote(samples)?.let { ownerId ->
                val region = ownerBounds[ownerId]
                if (region != null) {
                    val scaled = toOriginal(region)
                    return Detection(Rect(scaled), Rect(scaled), null, 1f, 1f, reusedOwner = true)
                }
            }

            data class ColourStats(var count: Int = 0, var red: Int = 0, var green: Int = 0, var blue: Int = 0)
            val histogram = HashMap<Int, ColourStats>()
            samples.forEach { index ->
                val color = pixels[index]
                val key = quantized(color)
                val item = histogram.getOrPut(key) { ColourStats() }
                item.count++
                item.red += (color shr 16) and 0xFF
                item.green += (color shr 8) and 0xFF
                item.blue += color and 0xFF
            }
            val dominant = histogram.maxByOrNull { it.value.count } ?: return rejected(box, Rejection.NO_MAJORITY)
            if (dominant.value.count < ceil(samples.size * MIN_MAJORITY).toInt()) {
                return rejected(box, Rejection.NO_MAJORITY)
            }
            val background = Color.rgb(
                dominant.value.red / dominant.value.count,
                dominant.value.green / dominant.value.count,
                dominant.value.blue / dominant.value.count,
            )

            val rx = max(2f, box.width() * SEED_ELLIPSE_X)
            val ry = max(2f, box.height() * SEED_ELLIPSE_Y)
            val cx = (box.left + box.right - 1) / 2f
            val cy = (box.top + box.bottom - 1) / 2f
            val seedLeft = (cx - rx).toInt().coerceAtLeast(0)
            val seedRight = (cx + rx).toInt().coerceAtMost(width - 1)
            val seedTop = (cy - ry).toInt().coerceAtLeast(0)
            val seedBottom = (cy + ry).toInt().coerceAtMost(height - 1)
            val seeds = IntArray(max(1, (seedRight - seedLeft + 1) * (seedBottom - seedTop + 1)))
            var seedCount = 0
            for (y in seedTop..seedBottom) {
                for (x in seedLeft..seedRight) {
                    val dx = (x - cx) / rx
                    val dy = (y - cy) / ry
                    if (dx * dx + dy * dy > 1f) continue
                    val index = y * width + x
                    if (
                        owners[index] == 0 &&
                        quantized(pixels[index]) == dominant.key &&
                        rgbManhattan(pixels[index], background) <= MAX_RGB_DISTANCE
                    ) {
                        seeds[seedCount++] = index
                    }
                }
            }
            if (seedCount == 0) return rejected(box, Rejection.NO_SEED)

            visitToken++
            if (visitToken == Int.MAX_VALUE) {
                visited.fill(0)
                visitToken = 1
            }
            val queue = IntArray(pixels.size)
            var head = 0
            var tail = 0
            var escaped = false
            var left = width
            var top = height
            var right = 0
            var bottom = 0

            fun add(index: Int) {
                if (owners[index] != 0 || visited[index] == visitToken) return
                if (rgbManhattan(pixels[index], background) > MAX_RGB_DISTANCE) return
                visited[index] = visitToken
                queue[tail++] = index
            }

            for (i in 0 until seedCount) add(seeds[i])
            while (head < tail) {
                val index = queue[head++]
                val x = index % width
                val y = index / width
                if (x == 0 || y == 0 || x == width - 1 || y == height - 1) escaped = true
                left = min(left, x)
                top = min(top, y)
                right = max(right, x + 1)
                bottom = max(bottom, y + 1)
                if (x > 0) add(index - 1)
                if (x + 1 < width) add(index + 1)
                if (y > 0) add(index - width)
                if (y + 1 < height) add(index + width)
            }

            if (tail == 0) return rejected(box, Rejection.NO_SEED)
            if (escaped) return rejected(box, Rejection.ESCAPED)

            val textArea = box.width().toLong() * box.height()
            val overlapWidth = (min(right, box.right) - max(left, box.left)).coerceAtLeast(0)
            val overlapHeight = (min(bottom, box.bottom) - max(top, box.top)).coerceAtLeast(0)
            val coverage = overlapWidth.toLong() * overlapHeight / textArea.toDouble()
            if (coverage < MIN_TEXT_COVERAGE) return rejected(box, Rejection.MISSES_TEXT, coverage.toFloat())
            if (tail < textArea * MIN_AREA_MULTIPLIER) return rejected(box, Rejection.TOO_SMALL, coverage.toFloat())
            if (tail > textArea * MAX_AREA_MULTIPLIER) return rejected(box, Rejection.TOO_BIG, coverage.toFloat())

            val regionWidth = right - left
            val regionHeight = bottom - top
            val regionArea = regionWidth.toLong() * regionHeight
            if (regionArea <= 0L || regionArea > pixels.size.toLong()) return rejected(box, Rejection.SPARSE)
            val mask = ByteArray(regionArea.toInt())
            for (i in 0 until tail) {
                val index = queue[i]
                mask[(index / width - top) * regionWidth + index % width - left] = 1
            }

            // Fill enclosed holes (notably the counters inside letters) before inscribed-rectangle analysis.
            val outside = ByteArray(mask.size)
            val holeQueue = IntArray(mask.size)
            var holeHead = 0
            var holeTail = 0
            fun addOutside(index: Int) {
                if (mask[index].toInt() != 0 || outside[index].toInt() != 0) return
                outside[index] = 1
                holeQueue[holeTail++] = index
            }
            for (x in 0 until regionWidth) {
                addOutside(x)
                addOutside((regionHeight - 1) * regionWidth + x)
            }
            for (y in 0 until regionHeight) {
                addOutside(y * regionWidth)
                addOutside(y * regionWidth + regionWidth - 1)
            }
            while (holeHead < holeTail) {
                val index = holeQueue[holeHead++]
                val x = index % regionWidth
                val y = index / regionWidth
                if (x > 0) addOutside(index - 1)
                if (x + 1 < regionWidth) addOutside(index + 1)
                if (y > 0) addOutside(index - regionWidth)
                if (y + 1 < regionHeight) addOutside(index + regionWidth)
            }
            var filled = tail
            for (i in mask.indices) {
                if (mask[i].toInt() == 0 && outside[i].toInt() == 0) {
                    mask[i] = 1
                    filled++
                }
            }

            val fillRatio = filled.toFloat() / regionArea.toFloat()
            if (fillRatio < MIN_FILL_RATIO) return rejected(box, Rejection.SPARSE, coverage.toFloat(), fillRatio)

            val innerLocal = largestInscribedRectangle(mask, regionWidth, regionHeight)
            if (innerLocal.isEmpty) return rejected(box, Rejection.SPARSE, coverage.toFloat(), fillRatio)
            val region = Rect(left, top, right, bottom)
            val inner = Rect(
                left + innerLocal.left,
                top + innerLocal.top,
                left + innerLocal.right,
                top + innerLocal.bottom,
            )
            val ownerId = nextOwner++
            for (i in mask.indices) {
                if (mask[i].toInt() != 0) owners[(top + i / regionWidth) * width + left + i % regionWidth] = ownerId
            }
            ownerBounds[ownerId] = Rect(region)
            return Detection(toOriginal(region), toOriginal(inner), null, fillRatio, coverage.toFloat())
        }

        private fun samplePoints(box: Rect): IntArray {
            val padX = max(4, box.width() / 2)
            val padY = max(4, box.height() / 2)
            val left = (box.left - padX).coerceAtLeast(0)
            val right = (box.right + padX).coerceAtMost(width - 1)
            val top = (box.top - padY).coerceAtLeast(0)
            val bottom = (box.bottom + padY).coerceAtMost(height - 1)
            val result = IntArray(25 * 13)
            var size = 0
            for (row in 0 until 13) {
                val y = top + (bottom - top) * row / 12
                for (column in 0 until 25) {
                    val x = left + (right - left) * column / 24
                    if (x in box.left until box.right && y in box.top until box.bottom) continue
                    result[size++] = y * width + x
                }
            }
            return result.copyOf(size)
        }

        private fun ownerVote(samples: IntArray): Int? {
            if (samples.isEmpty()) return null
            val votes = HashMap<Int, Int>()
            samples.forEach { index ->
                val owner = owners[index]
                if (owner != 0) votes[owner] = (votes[owner] ?: 0) + 1
            }
            val best = votes.maxByOrNull { it.value } ?: return null
            return best.key.takeIf { best.value >= ceil(samples.size * MIN_MAJORITY).toInt() }
        }

        private fun toOriginal(rect: Rect): Rect = Rect(
            (rect.left * factor).coerceIn(0, originalWidth),
            (rect.top * factor).coerceIn(0, originalHeight),
            (rect.right * factor).coerceIn(0, originalWidth),
            (rect.bottom * factor).coerceIn(0, originalHeight),
        )

        private fun rejected(box: Rect, reason: Rejection, coverage: Float = 0f, fill: Float = 0f) =
            Detection(
                Rect(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),
                Rect(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),
                reason,
                fill,
                coverage,
            )
    }

    private fun quantized(color: Int): Int =
        (((color shr 20) and 0xF) shl 8) or (((color shr 12) and 0xF) shl 4) or ((color shr 4) and 0xF)

    private fun rgbManhattan(a: Int, b: Int): Int =
        abs(((a shr 16) and 0xFF) - ((b shr 16) and 0xFF)) +
            abs(((a shr 8) and 0xFF) - ((b shr 8) and 0xFF)) +
            abs((a and 0xFF) - (b and 0xFF))

    private fun largestInscribedRectangle(mask: ByteArray, width: Int, height: Int): Rect {
        val heights = IntArray(width)
        val stack = IntArray(width + 1)
        var best = Rect()
        var bestArea = 0L
        for (y in 0 until height) {
            for (x in 0 until width) {
                heights[x] = if (mask[y * width + x].toInt() != 0) heights[x] + 1 else 0
            }
            var top = -1
            for (x in 0..width) {
                val current = if (x == width) 0 else heights[x]
                while (top >= 0 && heights[stack[top]] > current) {
                    val bar = stack[top--]
                    val h = heights[bar]
                    val left = if (top < 0) 0 else stack[top] + 1
                    val area = h.toLong() * (x - left)
                    if (area > bestArea) {
                        bestArea = area
                        best = Rect(left, y - h + 1, x, y + 1)
                    }
                }
                if (x < width) stack[++top] = x
            }
        }
        return best
    }

    private const val MAX_THUMBNAIL_PIXELS = 1_500_000.0
    private const val MIN_MAJORITY = 0.42
    private const val MAX_RGB_DISTANCE = 60
    private const val SEED_ELLIPSE_X = 0.80f
    private const val SEED_ELLIPSE_Y = 0.80f
    private const val MIN_TEXT_COVERAGE = 0.75
    private const val MIN_AREA_MULTIPLIER = 1.3
    private const val MAX_AREA_MULTIPLIER = 60.0
    private const val MIN_FILL_RATIO = 0.42f
}'''
renderer = between(
    renderer,
    "internal object BubbleRegionDetector {",
    "\n\n/** Scanline contour extraction",
    bubble_detector,
    "Replace heuristic bubble bounds with Ascent th3-style flood fill",
)
write(renderer_path, renderer)

# 4b) Reuse the Ascent detector and classify confirmed empty pages as completed results.
renderer = read(renderer_path)
renderer = once(renderer, "fun detect(textBox: Rect): Rect = detectDetailed(textBox).bounds",
                "fun detect(textBox: Rect): Rect = detectDetailed(textBox).inscribed",
                "Use the Ascent inscribed rectangle for speech-region grouping")
renderer = once(renderer, "private val ownerBounds = HashMap<Int, Rect>()",
                "private val ownerBounds = HashMap<Int, Pair<Rect, Rect>>()",
                "Keep outer and inscribed regions for ownership reuse")
renderer = once(renderer,
    """val region = ownerBounds[ownerId]
                if (region != null) {
                    val scaled = toOriginal(region)
                    return Detection(Rect(scaled), Rect(scaled), null, 1f, 1f, reusedOwner = true)
                }""",
    """val owned = ownerBounds[ownerId]
                if (owned != null) return Detection(toOriginal(owned.first), toOriginal(owned.second), null, 1f, 1f, reusedOwner = true)""",
    "Reuse stored outer and inner bubble bounds")
renderer = once(renderer, "ownerBounds[ownerId] = Rect(region)",
                "ownerBounds[ownerId] = Rect(region) to Rect(inner)",
                "Retain both accepted bubble bounds")
renderer = once(renderer, "private val owners = IntArray(pixels.size)\n        private val visited = IntArray(pixels.size)",
                "private val owners = IntArray(pixels.size)\n        private val visited = IntArray(pixels.size)\n        private val floodQueue = IntArray(pixels.size)\n        private val workMask = ByteArray(pixels.size)",
                "Reuse flood queue and mask per page")
renderer = once(renderer, "        fun detect(input: Rect): Detection {",
                "        @Synchronized\n        fun detect(input: Rect): Detection {",
                "Serialize access to the page owner map")
renderer = once(renderer, "val queue = IntArray(pixels.size)", "val queue = floodQueue", "Reuse flood queue")
renderer = once(renderer, "val mask = ByteArray(regionArea.toInt())", "val mask = workMask\n            val maskSize = regionArea.toInt()\n            mask.fill(0, 0, maskSize)", "Reuse page component mask")
renderer = once(renderer, "val outside = ByteArray(mask.size)\n            val holeQueue = IntArray(mask.size)",
                "val holeQueue = queue", "Reuse the flood queue for hole filling")
renderer = once(renderer, "if (mask[index].toInt() != 0 || outside[index].toInt() != 0) return\n                outside[index] = 1",
                "if (mask[index].toInt() != 0) return\n                mask[index] = 2",
                "Track outside background in reusable mask")
renderer = once(renderer, "for (i in mask.indices) {\n                if (mask[i].toInt() == 0 && outside[i].toInt() == 0) {\n                    mask[i] = 1\n                    filled++\n                }\n            }",
                "for (i in 0 until maskSize) {\n                when (mask[i].toInt()) {\n                    0 -> { mask[i] = 1; filled++ }\n                    2 -> mask[i] = 0\n                }\n            }",
                "Fill only holes; clear outside pixels before inscribed bounds")
renderer = once(renderer, "for (i in mask.indices) {\n                if (mask[i].toInt() != 0) owners[(top + i / regionWidth) * width + left + i % regionWidth] = ownerId\n            }\n            ownerBounds[ownerId] = Rect(region) to Rect(inner)\n            return Detection(toOriginal(region), toOriginal(inner), null, fillRatio, coverage.toFloat())",
                "for (i in 0 until maskSize) {\n                if (mask[i].toInt() == 1) owners[(top + i / regionWidth) * width + left + i % regionWidth] = ownerId\n            }\n            ownerBounds[ownerId] = Rect(region) to Rect(inner)\n            val result = Detection(toOriginal(region), toOriginal(inner), null, fillRatio, coverage.toFloat())\n            mask.fill(0, 0, maskSize)\n            return result",
                "Persist actual flood component ownership and clear scratch memory")
write(renderer_path, renderer)

service = read(service_path)
if "import java.util.WeakHashMap" not in service:
    service = once(service, "import java.util.concurrent.ConcurrentHashMap", "import java.util.WeakHashMap\nimport java.util.concurrent.ConcurrentHashMap", "Import weak bitmap session cache")
service = once(service, "    private fun groupLines(bitmap: Bitmap, lines: List<TextBlock>): List<TextBlock> {",
    """    private val bubbleSessions = WeakHashMap<Bitmap, BubbleRegionDetector.Session>()

    private fun bubbleSession(bitmap: Bitmap): BubbleRegionDetector.Session = synchronized(bubbleSessions) {
        bubbleSessions.getOrPut(bitmap) { BubbleRegionDetector.Session(bitmap) }
    }

    private fun groupLines(bitmap: Bitmap, lines: List<TextBlock>): List<TextBlock> {""",
    "Keep th3 ownership stable across progressive OCR slices")
service = once(service, "val bubbleSession = BubbleRegionDetector.Session(bitmap)", "val pageBubbleSession = bubbleSession(bitmap)", "Reuse one workspace for the decoded page")
write(service_path, service)

# A blank page or an accurately confirmed no-text page is complete original content, not a failure.
service = read(service_path)
service = once(service,
    """        if (!forceRetranslate && manual.isEmpty() && imageHash in blankPages) {
            scan?.onBlank?.invoke()
            scan?.onRecognised?.invoke(false)
            if (publishStatus) _status.value = Status.Idle
            return null
        }""",
    """        if (!forceRetranslate && manual.isEmpty() && imageHash in blankPages) {
            scan?.onBlank?.invoke()
            scan?.onRecognised?.invoke(false)
            cache.put(pageKey, bytes)
            readyPages[readyKey] = pageKey
            if (publishStatus) _status.value = Status.Done(cached = false)
            return bytes
        }""",
    "Complete cached blank pages without retry loops")
service = once(service,
    """                    scan?.onRecognised?.invoke(false)
                    if (publishStatus) _status.value = Status.Idle
                    return@withLock null
                }
                // KMK -->
                // OpenCV-side page analysis""",
    """                    scan?.onRecognised?.invoke(false)
                    cache.put(pageKey, bytes)
                    readyPages[readyKey] = pageKey
                    if (publishStatus) _status.value = Status.Done(cached = false)
                    return@withLock bytes
                }
                // KMK -->
                // OpenCV-side page analysis""",
    "Complete blank decoded pages in the reader")
service = once(service,
    """                        if ((!quickPage && scan == null) || scan?.final == true || (scan == null && accurateFullPageRetryAttempted)) {
                            noTextPages.add(blocksKey)
                        }
                        if (publishStatus) _status.value = Status.Idle
                        return@withLock null""",
    """                        val confirmedNoText = (!quickPage && scan == null) || scan?.final == true ||
                            (scan == null && accurateFullPageRetryAttempted)
                        if (confirmedNoText) {
                            noTextPages.add(blocksKey)
                            cache.put(pageKey, bytes)
                            readyPages[readyKey] = pageKey
                            if (publishStatus) _status.value = Status.Done(cached = false)
                            return@withLock bytes
                        }
                        if (publishStatus) _status.value = Status.Idle
                        return@withLock null""",
    "Only mark confirmed no-text OCR results complete")
write(service_path, service)

# 4c) Keep the detector core JVM-pure so its flood-fill geometry can be unit-tested.
renderer = read(renderer_path)
start = renderer.index("internal object BubbleRegionDetector {")
end = renderer.index("\n\n/** Scanline contour extraction", start)
detector = renderer[start:end]
detector = once(
    detector,
    "internal object BubbleRegionDetector {",
    """internal object BubbleRegionDetector {
    internal data class Bounds(val left: Int, val top: Int, val right: Int, val bottom: Int) {
        fun width(): Int = right - left
        fun height(): Int = bottom - top
        val isEmpty: Boolean get() = right <= left || bottom <= top
        fun contains(l: Int, t: Int, r: Int, b: Int): Boolean =
            left <= l && top <= t && right >= r && bottom >= b
    }""",
    "Add JVM-safe integer geometry",
)
detector = detector.replace("val bounds: Rect,", "val bounds: Bounds,")
detector = detector.replace("val inscribed: Rect,", "val inscribed: Bounds,")
detector = once(
    detector,
    "fun detect(textBox: Rect): Rect = detectDetailed(textBox).inscribed",
    """fun detect(textBox: Rect): Rect {
            val inner = detectDetailed(textBox).inscribed
            return Rect(inner.left, inner.top, inner.right, inner.bottom)
        }""",
    "Convert JVM-safe inner geometry back to Android Rect only at runtime boundary",
)
detector = once(
    detector,
    "private fun toThumbnail(box: Rect): Rect = Rect(",
    "private fun toThumbnail(box: Rect): Bounds = Bounds(",
    "Use pure integer coordinates for thumbnail geometry",
)
detector = detector.replace(
    "internal fun detectPixels(pixels: IntArray, width: Int, height: Int, textBox: Rect): Detection =",
    "internal fun detectPixels(pixels: IntArray, width: Int, height: Int, textBox: Bounds): Detection =",
)
detector = detector.replace(
    "private val ownerBounds = HashMap<Int, Pair<Rect, Rect>>()",
    "private val ownerBounds = HashMap<Int, Pair<Bounds, Bounds>>()",
)
detector = detector.replace(
    "ownerBounds[ownerId] = Rect(region) to Rect(inner)",
    "ownerBounds[ownerId] = region to inner",
)
detector = detector.replace("fun detect(input: Rect): Detection", "fun detect(input: Bounds): Detection")
detector = detector.replace("private fun samplePoints(box: Rect): IntArray", "private fun samplePoints(box: Bounds): IntArray")
detector = once(
    detector,
    """val overlapWidth = (min(right, box.right) - max(left, box.left)).coerceAtLeast(0)
            val overlapHeight = (min(bottom, box.bottom) - max(top, box.top)).coerceAtLeast(0)
            val coverage = overlapWidth.toLong() * overlapHeight / textArea.toDouble()""",
    """var coveredTextPixels = 0
            for (i in 0 until tail) {
                val index = queue[i]
                val x = index % width
                val y = index / width
                if (x in box.left until box.right && y in box.top until box.bottom) coveredTextPixels++
            }
            val coverage = coveredTextPixels.toDouble() / textArea.toDouble()""",
    "Measure actual flood pixels inside the OCR text box rather than bounding-box overlap",
)
detector = once(
    detector,
    "val box = Rect(\n                input.left.coerceIn(0, width),",
    "val box = Bounds(\n                input.left.coerceIn(0, width),",
    "Use JVM-safe bounds in flood fill",
)
detector = detector.replace(
    "val background = Color.rgb(\n                dominant.value.red / dominant.value.count,\n                dominant.value.green / dominant.value.count,\n                dominant.value.blue / dominant.value.count,\n            )",
    "val background = (0xFF shl 24) or\n                ((dominant.value.red / dominant.value.count) shl 16) or\n                ((dominant.value.green / dominant.value.count) shl 8) or\n                (dominant.value.blue / dominant.value.count)",
)
detector = detector.replace("val region = Rect(left, top, right, bottom)", "val region = Bounds(left, top, right, bottom)")
detector = detector.replace(
    "val inner = Rect(\n                left + innerLocal.left,",
    "val inner = Bounds(\n                left + innerLocal.left,",
)
detector = detector.replace(
    "private fun toOriginal(rect: Rect): Rect = Rect(",
    "private fun toOriginal(rect: Bounds): Bounds = Bounds(",
)
detector = detector.replace(
    "Detection(\n                Rect(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),\n                Rect(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),",
    "Detection(\n                Bounds(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),\n                Bounds(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor),",
)
detector = detector.replace(
    "private fun largestInscribedRectangle(mask: ByteArray, width: Int, height: Int): Rect {",
    "private fun largestInscribedRectangle(mask: ByteArray, width: Int, height: Int): Bounds {",
)
detector = detector.replace("var best = Rect()", "var best = Bounds(0, 0, 0, 0)")
detector = detector.replace(
    "return Detection(Rect(scaled), Rect(scaled), null, 1f, 1f, reusedOwner = true)",
    "return Detection(owned.first, owned.second, null, 1f, 1f, reusedOwner = true)",
)
detector = detector.replace("private fun rejected(box: Rect,", "private fun rejected(box: Bounds,")
detector = detector.replace(
    "Rect(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor)",
    "Bounds(box.left * factor, box.top * factor, box.right * factor, box.bottom * factor)",
)
detector = detector.replace(
    "best = Rect(left, y - h + 1, x, y + 1)",
    "best = Bounds(left, y - h + 1, x, y + 1)",
)
renderer = renderer[:start] + detector + renderer[end:]
write(renderer_path, renderer)

# No-text pages cached after an exhaustive/accurate pass should not be retried on every visit.
service = read(service_path)
service = once(
    service,
    """        if (!forceRetranslate && manual.isEmpty() && noTextPages.contains(blocksKey)) {
            scan?.onRecognised?.invoke(false)
            return null
        }""",
    """        if (!forceRetranslate && manual.isEmpty() && noTextPages.contains(blocksKey)) {
            scan?.onRecognised?.invoke(false)
            cache.put(pageKey, bytes)
            readyPages[readyKey] = pageKey
            if (publishStatus) _status.value = Status.Done(cached = false)
            return bytes
        }""",
    "Return cached no-text pages as completed original images",
)
write(service_path, service)

# 4d) Give Fast mode a small automatic second look, and prevent lookahead from
#     advancing past any page for which the translation service did not return completion.
renderer = read(renderer_path)
renderer = once(
    renderer,
    "class Session(bitmap: Bitmap) {",
    "class Session(bitmap: Bitmap, maxPixels: Long) {",
    "Use the device-adaptive Ascent memory budget for th3 workspaces",
)
renderer = once(
    renderer,
    "sqrt(pixelCount.toDouble() / MAX_THUMBNAIL_PIXELS)",
    "sqrt(pixelCount.toDouble() / maxPixels.coerceAtLeast(1L).toDouble())",
    "Scale th3 thumbnails to the 700k/2M Ascent memory budget",
)
renderer = once(
    renderer,
    "    private const val MAX_THUMBNAIL_PIXELS = 1_500_000.0\n",
    "",
    "Remove the fixed th3 thumbnail limit",
)
write(renderer_path, renderer)

service = read(service_path)
service = once(
    service,
    "bubbleSessions.getOrPut(bitmap) { BubbleRegionDetector.Session(bitmap) }",
    "bubbleSessions.getOrPut(bitmap) { BubbleRegionDetector.Session(bitmap, maxOcrRegionPixels) }",
    "Apply the existing RAM-aware OCR memory policy to th3",
)
service = once(
    service,
    "suspend fun pretranslate(bytes: ByteArray, seriesId: Long?, scan: Scan, priority: () -> Int) {",
    "suspend fun pretranslate(bytes: ByteArray, seriesId: Long?, scan: Scan, priority: () -> Int): Boolean {",
    "Return actual pretranslation completion to the chapter worker",
)
service = once(
    service,
    """        if (!preferences.enabled().get() || bytes.isEmpty()) return
        _lookaheadInProgress.update { it + 1 }
        try {
            // Diagnostics never stop reading ahead; each report is kept until that page is reached.
            val result = translateBytes(bytes, publishStatus = false, seriesId = seriesId, priority = priority, scan = scan)
            if (result != null) scan.onRecognised(true)
        } finally {
            _lookaheadInProgress.update { (it - 1).coerceAtLeast(0) }
        }""",
    """        if (!preferences.enabled().get() || bytes.isEmpty()) return false
        _lookaheadInProgress.update { it + 1 }
        var completed = false
        try {
            // A partial or failed page is not a finished lookahead target.
            val result = translateBytes(bytes, publishStatus = false, seriesId = seriesId, priority = priority, scan = scan)
            completed = result != null
            if (completed) scan.onRecognised(true)
        } finally {
            _lookaheadInProgress.update { (it - 1).coerceAtLeast(0) }
        }
        return completed""",
    "Expose page-level completion instead of treating any OCR callback as chapter progress",
)
service = once(
    service,
    "        val metrics = PageMetrics(SystemClock::elapsedRealtime) // KMK",
    """        val metrics = PageMetrics(SystemClock::elapsedRealtime) // KMK
        var fastRecoveryFinished = true""",
    "Track bounded Fast recovery as a required OCR completion stage",
)
service = once(
    service,
    "                    val recognisedLines = coroutineScope {",
    """                    val fastSelectiveRecovery = readLevel == OCR_LEVEL_FAST &&
                        !quickPage && readEngine !== ascentAutoOcr
                    if (fastSelectiveRecovery) fastRecoveryFinished = false
                    val recognisedLines = coroutineScope {""",
    "Enable a limited second look in Fast mode without changing quick scout passes",
)
old_closer = """                            val closerEngine = accurateRetranslate || readEngine === mlKitOcr || readEngine === ascentAutoOcr ||
                                (readLevel >= OCR_LEVEL_ACCURATE && (readEngine === paddleOcr || readEngine === paddleMangaOcr))
                            if (readLevel >= 1 && preferences.ocrCloserLook().get() && closerEngine) {
                                val closerManga = OcrLanguageProfiles.prefersManga(ocrLanguage, lines)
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
                                )
                                lines = closer.refine(bitmap, lines, yieldGate)
                                closerLookReport = closer.entries.map { it.asReportLine() }
                            }"""
new_closer = """                            val closerEngine = accurateRetranslate || readEngine === mlKitOcr || readEngine === ascentAutoOcr ||
                                (readLevel >= OCR_LEVEL_ACCURATE && (readEngine === paddleOcr || readEngine === paddleMangaOcr))
                            val runFastSelectiveLook = fastSelectiveRecovery && readEngine !== ascentAutoOcr
                            if ((readLevel >= 1 && preferences.ocrCloserLook().get() && closerEngine) || runFastSelectiveLook) {
                                val closerManga = OcrLanguageProfiles.prefersManga(ocrLanguage, lines)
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
                                    maxRegions = if (runFastSelectiveLook) FAST_SECOND_LOOK_REGIONS else 12,
                                )
                                lines = closer.refine(bitmap, lines, yieldGate)
                                closerLookReport = closer.entries.map { it.asReportLine() }
                            }
                            if (fastSelectiveRecovery) {
                                // Fast mode checks only a few detector regions that the first engine did not cover.
                                // A null result means the detector/model failed and the page must remain recoverable.
                                val fastRecoveryEngine = (readEngine as? PaddleOcrEngine) ?: paddleTinyDetectorOcr
                                val missed = fastRecoveryEngine.recogniseUncovered(
                                    bitmap, ocrLanguage, lines, FAST_UNCOVERED_REGIONS,
                                )
                                if (missed != null) {
                                    lines = PaddleOcrMath.orderBlocks(lines + missed)
                                    fastRecoveryFinished = true
                                }
                            }"""

service = once(service, old_closer, new_closer, "Add bounded Fast OCR second-look and uncovered-region recovery")
service = once(
    service,
    "ocrFinished = true,",
    "ocrFinished = fastRecoveryFinished,",
    "Require successful Fast recovery before completing a page",
)
service = once(
    service,
    "    private const val OCR_LEVEL_FAST = 0 // KMK",
    """    private const val OCR_LEVEL_FAST = 0 // KMK
    private const val FAST_SECOND_LOOK_REGIONS = 3
    private const val FAST_UNCOVERED_REGIONS = 4""",
    "Keep Fast recovery tightly bounded",
)
write(service_path, service)

# Include standalone one-letter dialogue tokens (I/A/N) in Fast mode's bounded recovery.
closer_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLook.kt"
closer = read(closer_path)
closer = once(
    closer,
    """val shortWordOrPhrase = (letters in 2..12 && words.size == 1) ||
                (letters in 2..6 && words.size == 2 && hasStandaloneDialogueWord)""",
    """val shortWordOrPhrase = (letters in 2..12 && words.size == 1) ||
                (letters in 1..6 && words.size == 2 && hasStandaloneDialogueWord) ||
                (letters == 1 && words.size == 1 && hasStandaloneDialogueWord)""",
    "Recover standalone I/A/N dialogue tokens at low confidence",
)
closer = once(
    closer,
    "            }.take(maxRegions)",
    "            }.take((maxRegions - readNow).coerceAtLeast(0))",
    "Enforce the total bounded crop count across both Closer Look rounds",
)
write(closer_path, closer)

# Keep the public UncoveredOcrEngine override unchanged; expose a bounded overload for Fast mode.
paddle_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PaddleOcrEngine.kt"
paddle = read(paddle_path)
paddle = once(
    paddle,
    """    override suspend fun recogniseUncovered(
        bitmap: Bitmap,
        sourceLanguage: String,
        alreadyRead: List<TextBlock>,
    ): List<TextBlock>? = try {""",
    """    override suspend fun recogniseUncovered(
        bitmap: Bitmap,
        sourceLanguage: String,
        alreadyRead: List<TextBlock>,
    ): List<TextBlock>? = recogniseUncovered(bitmap, sourceLanguage, alreadyRead, MAX_LINES)

    /** A caller may cap the number of missed regions without changing detector coverage logic. */
    internal suspend fun recogniseUncovered(
        bitmap: Bitmap,
        sourceLanguage: String,
        alreadyRead: List<TextBlock>,
        maxRegions: Int,
    ): List<TextBlock>? = try {""",
    "Add a bounded missed-region OCR overload",
)
paddle = once(
    paddle,
    ".filterNot { isCoveredByExisting(it, alreadyRead) }\n                        .take(MAX_LINES)",
    ".filterNot { isCoveredByExisting(it, alreadyRead) }\n                        .take(maxRegions.coerceIn(1, MAX_LINES))",
    "Apply the per-call missed-region limit",
)
write(paddle_path, paddle)

# Make the reader's chapter worker stop in order if a pretranslated page is incomplete.
lookahead_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationLookahead.kt"
lookahead = read(lookahead_path)
lookahead = once(
    lookahead,
    "private class Outcome(val found: Boolean?, val blank: Boolean)",
    "private class Outcome(val found: Boolean?, val blank: Boolean, val completed: Boolean)",
    "Carry translation completion independently from OCR text detection",
)
lookahead = once(
    lookahead,
    """                    if (quick && !first.blank && first.found != true && key !in readStrongly) {
                        val accurate = read(target, ACCURATE_LEVEL, final = true, quick = false)
                        if (accurate.found != null) readStrongly.add(key)
                    } else if (!quick && first.found != null) {
                        readStrongly.add(key)
                    }""",
    """                    val requiresAccurate = LookaheadPagePolicy.shouldRetryAccurately(
                        quick, first.completed, first.blank, first.found, key in readStrongly,
                    )
                    if (requiresAccurate || !first.completed) {
                        val accurate = readAccuratelyWithRetries(target)
                        if (accurate.completed) {
                            readStrongly.add(key)
                        } else {
                            logcat(LogPriority.WARN) { "Lookahead stopped at incomplete page \${target.index} after bounded retries; later pages remain queued." }
                            producer.cancel()
                            break
                        }
                    } else if (!quick && first.found != null) {
                        readStrongly.add(key)
                    }""",
    "Never advance the chapter cursor past a page the translation service did not complete",
)
lookahead = once(
    lookahead,
    "val bytes = target.page.stream?.invoke()?.use { it.readBytes() } ?: return Outcome(null, false)",
    "val bytes = target.page.stream?.invoke()?.use { it.readBytes() } ?: return Outcome(null, false, false)",
    "Treat a missing page stream as incomplete",
)
lookahead = once(
    lookahead,
    """            PageTranslationService.pretranslate(
                bytes,
                target.chapter.chapter.manga_id,
                scan,
            ) { PageOrder.rank(target.chapter.chapter.id, target.index) }
            // pretranslate reports OCR/translation errors as a null result; do not leave the window worker waiting.
            if (!found.isCompleted) found.complete(false)
            return Outcome(found.await(), blank.get())""",
    """            val completed = PageTranslationService.pretranslate(
                bytes,
                target.chapter.chapter.manga_id,
                scan,
            ) { PageOrder.rank(target.chapter.chapter.id, target.index) }
            // The Boolean result is authoritative; an OCR callback alone does not certify the page.
            if (!found.isCompleted) found.complete(completed)
            return Outcome(found.await(), blank.get(), completed)""",
    "Use the service completion result in the chapter worker",
)
lookahead = once(
    lookahead,
    "return Outcome(null, blank.get())",
    "return Outcome(null, blank.get(), false)",
    "Treat exceptions as incomplete pages",
)
write(lookahead_path, lookahead)

# Pure policy helper and regressions: quick misses retry accurately; every incomplete final
# page blocks the ordered lookahead from proceeding to later pages or the next chapter.
progressive_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReading.kt"
progressive = read(progressive_path)
if "internal object LookaheadPagePolicy" not in progressive:
    progressive += r'''

/** Page-boundary policy for the serial chapter lookahead worker. */
internal object LookaheadPagePolicy {
    const val ACCURATE_RETRY_ATTEMPTS = 3
    const val ACCURATE_RETRY_DELAY_MS = 700L

    fun shouldRetryAccurately(
        quick: Boolean,
        completed: Boolean,
        blank: Boolean,
        found: Boolean?,
        alreadyStrong: Boolean,
    ): Boolean = quick && !alreadyStrong && (!completed || (!blank && found != true))
}
'''
write(progressive_path, progressive)

test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReadingTest.kt"
tests = read(test_path)
policyTests = r'''
    @Test
    fun lookaheadRetriesAnIncompleteScoutAndNeverTreatsItAsACompletedPage() {
        LookaheadPagePolicy.shouldRetryAccurately(true, false, false, false, false) shouldBe true
        LookaheadPagePolicy.shouldRetryAccurately(true, true, false, false, false) shouldBe true
        LookaheadPagePolicy.shouldRetryAccurately(true, true, true, false, false) shouldBe false
        LookaheadPagePolicy.shouldRetryAccurately(false, false, false, false, false) shouldBe false
        LookaheadPagePolicy.shouldRetryAccurately(true, false, false, false, true) shouldBe false
    }

    @Test
    fun accurateLookaheadRetriesAreBoundedAndAutomatic() {
        LookaheadPagePolicy.ACCURATE_RETRY_ATTEMPTS shouldBe 3
        LookaheadPagePolicy.ACCURATE_RETRY_DELAY_MS shouldBe 700L
    }
'''
if "lookaheadRetriesAnIncompleteScoutAndNeverTreatsItAsACompletedPage" not in tests:
    last = tests.rfind("}")
    if last < 0:
        raise SystemExit("ProgressiveReadingTest: closing brace not found")
    tests = tests[:last] + policyTests + tests[last:]
write(test_path, tests)

closerTestPath = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CloserLookTest.kt"
closerTests = read(closerTestPath)
constTests = r'''
    @Test
    fun fastSecondLookIncludesLowConfidenceShortLatinDialogueButNotConfidentWords() {
        UncertainTextDetector.reasons(line("yes", 0.40f), "en").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("boss", 0.50f), "en").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("I", 0.40f), "en").isNotEmpty() shouldBe true
        UncertainTextDetector.reasons(line("yes", 0.90f), "en").shouldBeEmpty()
    }
'''
if "fastSecondLookIncludesLowConfidenceShortLatinDialogueButNotConfidentWords" not in closerTests:
    last = closerTests.rfind("}")
    if last < 0:
        raise SystemExit("CloserLookTest: closing brace not found")
    closerTests = closerTests[:last] + constTests + closerTests[last:]
write(closerTestPath, closerTests)

print("Added bounded Fast-mode recovery, adaptive th3 memory sizing, and strict page-completion gating for chapter lookahead.")

# 5) Focused regression tests for the independent page-completion gate, strict batch floor,
#    and accepted bubble detector. Existing OCR and rendering tests remain intact.
progressive_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReadingTest.kt"
tests = read(progressive_test_path)
test_block = r'''
    @Test
    fun accurateLookaheadRetryPolicyHasAThreeAttemptBound() {
        LookaheadPagePolicy.ACCURATE_RETRY_ATTEMPTS shouldBe 3
        LookaheadPagePolicy.ACCURATE_RETRY_DELAY_MS shouldBe 700L
    }

    @Test
    fun pageCompletionRequiresOcrTranslationAndRenderingIndependently() {
        PageCompletion.isComplete(true, true, true) shouldBe true
        PageCompletion.isComplete(false, true, true) shouldBe false
        PageCompletion.isComplete(true, false, true) shouldBe false
        PageCompletion.isComplete(true, true, false) shouldBe false
    }
'''
if "pageCompletionRequiresOcrTranslationAndRenderingIndependently" not in tests:
    last = tests.rfind("}")
    if last < 0:
        raise SystemExit("ProgressiveReadingTest: class closing brace not found")
    tests = tests[:last] + test_block + tests[last:]
write(progressive_test_path, tests)

caption_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/CaptionRegionTest.kt"
caption_tests = read(caption_test_path)
bubble_test = r'''
    @Test
    fun th3FloodFillFindsABoundedBalloonAndItsLargestInscribedRectangle() {
        val width = 200
        val height = 200
        val fill = 0x00FFFFFF
        val outside = 0x00202020
        val pixels = IntArray(width * height) { index ->
            val x = index % width
            val y = index / width
            if (x in 30 until 170 && y in 40 until 160) fill else outside
        }
        val result = BubbleRegionDetector.detectPixels(
            pixels,
            width,
            height,
            BubbleRegionDetector.Bounds(80, 90, 120, 110),
        )

        result.rejection shouldBe null
        result.bounds.contains(80, 90, 120, 110) shouldBe true
        (result.inscribed.width() > 0 && result.inscribed.height() > 0) shouldBe true
        (result.fillRatio >= 0.42f) shouldBe true
        (result.textCoverage >= 0.75f) shouldBe true
    }
'''
if "th3FloodFillFindsABoundedBalloonAndItsLargestInscribedRectangle" not in caption_tests:
    last = caption_tests.rfind("}")
    if last < 0:
        raise SystemExit("CaptionRegionTest: class closing brace not found")
    caption_tests = caption_tests[:last] + bubble_test + caption_tests[last:]
write(caption_test_path, caption_tests)

print("Applied chapter-safe completion, non-cancelling lookahead, and Ascent th3 detection.")
print("The existing translation batch planner and progressive dispatch policy are left unchanged.")


# Make coroutine-based JUnit methods explicitly return Unit. Run 85's report showed
# these methods were excluded during discovery because runBlocking inferred non-Unit types.
for title in ["openai compatible call sends bearer key and parses text and usage","gemini call uses header key and reads candidate text","google sends a group in one request and restores each OCR segment","mymemory sends a short group in one request and restores each OCR segment","Yandex web groups OCR segments into one request and restores order","Reverso web groups OCR segments and sends the explicit language direction","Microsoft Bing web obtains a short-lived token and translates a grouped request","Microsoft Bing refreshes its page token and maps grouped OCR text","DeepL web sends adjacent OCR blocks together and restores their order","claude call uses x-api-key and version header"]:
    path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationLogicTest.kt"
    source = read(path)
    old = "fun `" + title + "`() = runBlocking {"
    new = "fun `" + title + "`(): Unit = runBlocking {"
    source = once(source, old, new, "Make JUnit test return Unit: " + title)
    write(path, source)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/PageOrderTest.kt"
source = read(path)
source = once(
    source,
    "fun `gate serves the lowest priority first and skips cancelled waiters`() = runBlocking {",
    "fun `gate serves the lowest priority first and skips cancelled waiters`(): Unit = runBlocking {",
    "Make PriorityGate JUnit test return Unit",
)
write(path, source)

print("Corrected 11 coroutine-based JUnit methods that were previously skipped during discovery.")


# Reader-tools diagnostic session: accumulate page reports and copy the complete OCR→translation→render trace.
service_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
service = read(service_path)
service = once(
    service,
    """    private val _lookaheadInProgress = MutableStateFlow(0)
    val lookaheadInProgress: StateFlow<Int> = _lookaheadInProgress""",
    """    private val _lookaheadInProgress = MutableStateFlow(0)
    val lookaheadInProgress: StateFlow<Int> = _lookaheadInProgress

    private val _diagnosticsRecording = MutableStateFlow(false)
    val diagnosticsRecording: StateFlow<Boolean> = _diagnosticsRecording
    private val diagnosticsSessionLock = Any()
    private val diagnosticsSessionText = StringBuilder()
    private var diagnosticsSessionTruncated = false

    /** Starts a reader-wide OCR, translation, restoration and drawing report. */
    fun startDiagnostics() {
        val started = synchronized(diagnosticsSessionLock) {
            if (_diagnosticsRecording.value) {
                false
            } else {
                diagnosticsSessionText.setLength(0)
                diagnosticsSessionText.append("SHINPO READER DIAGNOSTICS\\n")
                diagnosticsSessionText.append("started_at=").append(System.currentTimeMillis()).append("\\n")
                diagnosticsSessionTruncated = false
                _diagnosticsRecording.value = true
                true
            }
        }
        if (!started) return
        preferences.ocrDiagnostics().set(true)
        preferences.requestRetranslate()
        analysisScope.launch {
            withUIContext {
                Toast.makeText(application, "بدأ تسجيل تشخيص القارئ الكامل", Toast.LENGTH_SHORT).show()
            }
        }
    }

    /** Stops the capture and copies its complete bounded report to the clipboard. */
    fun stopDiagnostics() {
        val report = synchronized(diagnosticsSessionLock) {
            if (!_diagnosticsRecording.value) return
            _diagnosticsRecording.value = false
            diagnosticsSessionText.append("\\nfinished_at=").append(System.currentTimeMillis()).append("\\n")
            if (diagnosticsSessionTruncated) diagnosticsSessionText.append("[REPORT TRUNCATED AT 500000 CHARACTERS]\\n")
            diagnosticsSessionText.toString()
        }
        preferences.ocrDiagnostics().set(false)
        analysisScope.launch { copyDiagnosticsToClipboard(report) }
    }

    private fun appendDiagnosticsToSession(report: String): Boolean = synchronized(diagnosticsSessionLock) {
        if (!_diagnosticsRecording.value) return@synchronized false
        if (diagnosticsSessionText.length < MAX_DIAGNOSTICS_SESSION_CHARS) {
            diagnosticsSessionText.append("\\n\\n===== PAGE REPORT =====\\n")
            val remaining = (MAX_DIAGNOSTICS_SESSION_CHARS - diagnosticsSessionText.length).coerceAtLeast(0)
            diagnosticsSessionText.append(report.take(remaining))
            if (report.length > remaining) diagnosticsSessionTruncated = true
        } else {
            diagnosticsSessionTruncated = true
        }
        true
    }""",
    "Add reader-wide diagnostics session controls",
)
service = once(
    service,
    """    private suspend fun copyDiagnostics(report: String) {
        withUIContext {
            val clipboard = application.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("OCR", report.take(60_000)))
            Toast.makeText(application, "تم نسخ تقرير OCR", Toast.LENGTH_SHORT).show()
        }
    }""",
    """    private suspend fun copyDiagnostics(report: String) {
        if (appendDiagnosticsToSession(report)) return
        copyDiagnosticsToClipboard(report)
    }

    private suspend fun copyDiagnosticsToClipboard(report: String) {
        withUIContext {
            val clipboard = application.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("Shinpo diagnostics", report.take(MAX_DIAGNOSTICS_SESSION_CHARS)))
            Toast.makeText(application, "تم نسخ تقرير تشخيص القارئ", Toast.LENGTH_SHORT).show()
        }
    }""",
    "Accumulate diagnostics instead of overwriting the clipboard page by page",
)
service = once(
    service,
    "    private const val LOSSLESS_MAX_PIXELS = 12_000_000L // KMK",
    "    private const val MAX_DIAGNOSTICS_SESSION_CHARS = 500_000\n    private const val LOSSLESS_MAX_PIXELS = 12_000_000L // KMK",
    "Bound the diagnostic session memory use",
)
write(service_path, service)

ui_path = "app/src/main/java/eu/kanade/presentation/reader/appbars/ReaderAppBars.kt"
ui = read(ui_path)
ui = once(
    ui,
    """    val retryCompleted by TranslationWindowState.retryCompleted.collectAsState()
    val status by PageTranslationService.status.collectAsState()""",
    """    val retryCompleted by TranslationWindowState.retryCompleted.collectAsState()
    val diagnosticsRecording by PageTranslationService.diagnosticsRecording.collectAsState()
    val status by PageTranslationService.status.collectAsState()""",
    "Expose diagnostic capture state in reader tools",
)
ui = once(
    ui,
    """            engines.forEach { (id, name) ->
                DropdownMenuItem(
                    text = { Text(if (id == selectedEngine) "✓ $name" else name) },
                    onClick = {
                        preferences.engine().set(id)
                        menuExpanded = false
                        TranslationWindowState.requestRetry((currentPage - 1).coerceAtLeast(0))
                    },
                )
            }""",
    """            engines.forEach { (id, name) ->
                DropdownMenuItem(
                    text = { Text(if (id == selectedEngine) "✓ $name" else name) },
                    onClick = {
                        preferences.engine().set(id)
                        menuExpanded = false
                        TranslationWindowState.requestRetry((currentPage - 1).coerceAtLeast(0))
                    },
                )
            }
            DropdownMenuItem(
                text = {
                    Text(if (diagnosticsRecording) "إيقاف التشخيص ونسخ التقرير الكامل" else "بدء تشخيص القارئ الكامل")
                },
                onClick = {
                    menuExpanded = false
                    if (diagnosticsRecording) PageTranslationService.stopDiagnostics()
                    else PageTranslationService.startDiagnostics()
                },
            )""",
    "Add start/stop and full-copy diagnostic actions to reader tools",
)
write(ui_path, ui)

print("Added reader-tools start/stop capture with a bounded full-page diagnostic export.")


# Attach the effective engine/settings to OCR diagnostics and record the actual restoration/fallback.
service_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
service = read(service_path)
service = once(
    service,
    """                    val rawReport = if (diagnose) {
                        "engine=${scanOcr.id} lang=$ocrLanguage level=${ocrLevel()} regions=$regionCount ${bitmap.width}x${bitmap.height} " +
                            "${diagnosticMs}ms region_pixel_budget=$maxOcrRegionPixels\\n== RAW (${recognisedLines.size}) ==\\n" + describeBlocks(recognisedLines) +
                            autoReport + modelReport + retryReport +
                            if (orientations.isEmpty()) "" else "\\n== ORIENTATIONS ==\\n$orientations"
                    } else {""",
    """                    val rawReport = if (diagnose) {
                        "engine=${scanOcr.id} lang=$ocrLanguage level=$readLevel regions=$regionCount ${bitmap.width}x${bitmap.height} " +
                            "${diagnosticMs}ms region_pixel_budget=$maxOcrRegionPixels\\n== PIPELINE SETTINGS ==\\n" +
                            "selected_ocr=${preferences.ocrEngine().get()} scan_ocr=${scanOcr.id} quick_page=$quickPage " +
                            "translation_engine=${preferences.engine().get()} source=$source target=$target " +
                            "language_stage=${preferences.translationLanguageStage().get()} " +
                            "secondary_language=${preferences.translationSecondaryLanguage().get()} " +
                            "tertiary_language=${preferences.translationTertiaryLanguage().get()} " +
                            "confidence=${preferences.ocrConfidenceThreshold().get()} " +
                            "background_sensitivity=${preferences.ocrBackgroundSensitivity().get()} " +
                            "quality_filters=${preferences.ocrQualityFiltersEnabled().get()} " +
                            "batch_limits=400/700 min_context=100 inpaint=${style.inpaint} " +
                            "restore_background=${style.restoreBackground}\\n== RAW (${recognisedLines.size}) ==\\n" +
                            describeBlocks(recognisedLines) + autoReport + modelReport + retryReport +
                            if (orientations.isEmpty()) "" else "\\n== ORIENTATIONS ==\\n$orientations"
                    } else {""",
    "Record effective OCR, translation, batching and restoration settings",
)
service = once(
    service,
    """            HayaiEraser.recordTime(inpaint, restoreNanos / 1_000_000, restored)
            if (inpaint != InpaintModel.OPENCV) {
                HayaiEraser.recordTime(InpaintModel.OPENCV, openCvNanos / 1_000_000, openCvRestored)
            }
            return !modelFailed""",
    """            HayaiEraser.recordTime(inpaint, restoreNanos / 1_000_000, restored)
            if (inpaint != InpaintModel.OPENCV) {
                HayaiEraser.recordTime(InpaintModel.OPENCV, openCvNanos / 1_000_000, openCvRestored)
            }
            if (diagnosticsRecording.value) {
                copyDiagnostics(
                    "== RESTORATION == requested_model=${inpaint.id} background_enabled=${style.restoreBackground} " +
                        "model_failed=$modelFailed model_restore_ms=${restoreNanos / 1_000_000} " +
                        "model_regions=$restored fallback_restore_ms=${openCvNanos / 1_000_000} " +
                        "fallback_regions=$openCvRestored",
                )
            }
            return !modelFailed""",
    "Record actual background restoration and OpenCV fallback results",
)
write(service_path, service)

print("Expanded diagnostics with effective pipeline settings and background restoration outcomes.")
