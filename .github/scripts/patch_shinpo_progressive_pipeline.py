#!/usr/bin/env python3
"""Apply progressive OCR, translation batching, cleanup and first-render improvements."""
from __future__ import annotations
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_progressive_pipeline.py <shinpo-source-root>")
root = Path(sys.argv[1]).resolve()
if not (root / "app/src/main/java").is_dir():
    raise SystemExit(f"Not a Shinpo source tree: {root}")

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"Required source file is missing: {relative}")
    return path.read_text(encoding="utf-8")

def write(relative: str, content: str) -> None:
    (root / relative).write_text(content, encoding="utf-8", newline="\n")

def replace_once(content: str, old: str, new: str, label: str) -> str:
    count = content.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return content.replace(old, new, 1)

def replace_function(content: str, start: str, end: str, replacement: str, label: str) -> str:
    first = content.find(start)
    if first < 0:
        raise SystemExit(f"{label}: start anchor not found")
    last = content.find(end, first + len(start))
    if last < 0:
        raise SystemExit(f"{label}: end anchor not found")
    return content[:first] + replacement.rstrip() + "\n\n" + content[last:]

# Exact tier limits: 400 for the first context, then 700 for later contexts.
batch_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlanner.kt"
batch = read(batch_path)
if "private val TIER_CHARS = listOf(400, 700, 1_500)" not in batch:
    raise SystemExit("Pinned source does not contain the expected base tier schedule.")
batch = replace_once(batch, "private val TIER_CHARS = listOf(400, 700, 1_500)",
                     "private val TIER_CHARS = listOf(400, 700)",
                     "Remove the unsupported 1500-character tier")
batch = replace_once(batch, "const val MAX_CHARS = 1_500", "const val MAX_CHARS = 700",
                     "Set the repeated upper batch limit to 700")
batch = replace_once(batch, "const val SLACK_CHARS = 20", "const val SLACK_CHARS = 0",
                     "Remove the old 20-character overrun")
new_plan = r'''    fun plan(texts: List<String>, startBatch: Int = 0): List<TranslationBatch> {
        val batches = ArrayList<TranslationBatch>()
        var current = ArrayList<TranslationPart>()
        var currentChars = 0
        val nextPartIndex = HashMap<Int, Int>()

        fun flush() {
            if (current.isEmpty()) return
            batches += TranslationBatch(current.toList())
            current = ArrayList()
            currentChars = 0
        }

        texts.forEachIndexed { blockIndex, text ->
            var offset = 0
            while (offset < text.length) {
                if (current.size >= MAX_ITEMS) flush()
                val limit = limitFor(startBatch + batches.size)
                val remainingCapacity = limit - currentChars
                val remainingLength = text.length - offset
                when {
                    remainingLength <= remainingCapacity -> {
                        val partIndex = nextPartIndex[blockIndex] ?: 0
                        current += TranslationPart(blockIndex, partIndex, 0, text.substring(offset))
                        nextPartIndex[blockIndex] = partIndex + 1
                        currentChars += remainingLength
                        offset = text.length
                    }
                    remainingLength <= limit -> flush()
                    current.isNotEmpty() -> flush()
                    else -> {
                        val (piece, nextOffset) = takePrefix(text, offset, limit)
                        if (piece.isNotEmpty()) {
                            val partIndex = nextPartIndex[blockIndex] ?: 0
                            current += TranslationPart(blockIndex, partIndex, 0, piece)
                            nextPartIndex[blockIndex] = partIndex + 1
                            currentChars += piece.length
                        }
                        offset = nextOffset
                        while (offset < text.length && text[offset].isWhitespace()) offset++
                        flush()
                    }
                }
            }
        }
        flush()

        val partCounts = HashMap<Int, Int>()
        batches.forEach { batch ->
            batch.parts.forEach { part ->
                partCounts[part.blockIndex] = (partCounts[part.blockIndex] ?: 0) + 1
            }
        }
        return batches.map { batch ->
            batch.copy(parts = batch.parts.map { part ->
                part.copy(partCount = partCounts.getValue(part.blockIndex))
            })
        }
    }
'''
batch = replace_function(batch, "    fun plan(texts: List<String>, startBatch: Int = 0): List<TranslationBatch> {",
                       "    fun join(parts: List<String>, target: String): String {",
                       new_plan, "Replace batch planner with strict tier packing")
new_prefix = r'''    private fun takePrefix(text: String, start: Int, limit: Int): Pair<String, Int> {
        var end = min(text.length, start + limit)
        if (end < text.length) {
            if (end > start && Character.isHighSurrogate(text[end - 1]) &&
                Character.isLowSurrogate(text[end])
            ) end--
            val preferredFrom = start + max(1, (end - start) * 2 / 3)
            var boundary = -1
            for (index in end - 1 downTo preferredFrom) {
                if (text[index] in SENTENCE_ENDINGS) {
                    boundary = index + 1
                    break
                }
            }
            if (boundary < 0) {
                for (index in end - 1 downTo preferredFrom) {
                    if (text[index].isWhitespace()) {
                        boundary = index
                        break
                    }
                }
            }
            if (boundary > start) end = boundary
        }
        if (end <= start) {
            end = min(text.length, start + limit)
            if (end < text.length && Character.isHighSurrogate(text[end - 1])) end--
        }
        return text.substring(start, end).trimEnd() to end
    }'''
batch = replace_function(batch, "    private fun split(text: String, limit: Int): List<String> {",
                         "    private const val SENTENCE_ENDINGS", new_prefix,
                         "Replace splitter with surrogate-safe tier prefix")
write(batch_path, batch)

ui_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ui/TranslationExperienceWindow.kt"
ui = read(ui_path)
ui = replace_once(ui, "الدفعات: 400 حرف، ثم 700، ثم 1500",
                  "الدفعات: 400 حرف، ثم 700 حرف",
                  "Show the actual two-stage batch limits")
write(ui_path, ui)

tick = chr(96)

region_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlanner.kt"
region = read(region_path)
deduplicate = r'''    /** Removes near-identical detector boxes returned by adjacent overlapping strips. */
    fun deduplicateBoxes(lines: List<Rect>): List<Rect> {
        val unique = ArrayList<Rect>()
        val ordered = lines.filter { it.width() > 0 && it.height() > 0 }
            .sortedWith(compareBy({ it.top }, { it.left }, { it.bottom }, { it.right }))
        for (candidate in ordered) {
            val duplicate = unique.firstOrNull { existing ->
                val left = max(existing.left, candidate.left)
                val top = max(existing.top, candidate.top)
                val right = min(existing.right, candidate.right)
                val bottom = min(existing.bottom, candidate.bottom)
                val intersection = (right - left).coerceAtLeast(0).toLong() *
                    (bottom - top).coerceAtLeast(0).toLong()
                val smaller = min(
                    existing.width().toLong() * existing.height(),
                    candidate.width().toLong() * candidate.height(),
                )
                smaller > 0L && intersection.toDouble() / smaller.toDouble() >= 0.85
            }
            if (duplicate == null) unique += Rect(candidate) else duplicate.union(candidate)
        }
        return unique.sortedWith(compareBy({ it.top }, { it.left }))
    }

'''
region = replace_once(region, "    /**\n     * Joins [lines] into padded regions",
                      deduplicate + "    /**\n     * Joins [lines] into padded regions",
                      "Add strip-overlap detector deduplication")
write(region_path, region)

sanitizer_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/OcrTextSanitizer.kt"
sanitizer = r'''package eu.kanade.tachiyomi.ui.reader.translate

/** Removes common scan-site noise while preserving short dialogue and multilingual text. */
internal object OcrTextSanitizer {
    private val watermark = Regex(
        """(?i)\b(?:read\s+first\s+at|read\s+more\s+at|read\s+online\s+at)\b[^\r\n]*""",
    )
    private val urls = Regex(
        """(?i)(?:https?://|www\.)[^\s]+|\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|co|info|xyz|site|online|app|me)\b(?:/[^\s]*)?""",
    )
    private val whitespace = Regex("""\s+""")

    fun clean(text: String): String {
        val withoutZeroWidth = text.replace('\u200B', ' ').replace('\uFEFF', ' ')
        val withoutWatermark = watermark.replace(withoutZeroWidth, " ")
        val withoutUrl = urls.replace(withoutWatermark, " ")
        val cleaned = whitespace.replace(withoutUrl, " ").trim()
        return cleaned.takeIf { value -> value.any(Char::isLetterOrDigit) }.orEmpty()
    }

    fun filter(blocks: List<TextBlock>): List<TextBlock> =
        blocks.mapNotNull { block ->
            clean(block.text).takeIf(String::isNotBlank)?.let { value ->
                if (value == block.text) block else block.copy(text = value)
            }
        }
}
'''
write(sanitizer_path, sanitizer)

service_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
service = read(service_path)
service = replace_once(
    service,
    "ocr-layout-v17-progressive-batches-arabic-quality-v1-deskewed-region-ocr-v1-tight-columns-unified-text-region-consensus-v3-title-memory-v1",
    "ocr-layout-v18-slice-streaming-sanitized-v2-deskewed-region-ocr-v1-tight-columns-unified-text-region-consensus-v3-title-memory-v1",
    "Invalidate old OCR block cache after sanitization",
)
service = replace_once(service, "translation-scheduling=progressive-bounded-v1",
                       "translation-scheduling=bubble-context-100-400-700-slice-stream-v3",
                       "Invalidate previous translation schedule cache")
retry_callback = (
    "        onRead: (List<TextBlock>, Int) -> Unit = { _, _ -> }, // KMK\n"
    "        cuts: List<Int> = emptyList(), // KMK\n"
)
if service.count(retry_callback) != 2:
    raise SystemExit(
        f"Retry callback: expected two signatures (retry + region reader), found {service.count(retry_callback)}"
    )
service = service.replace(
    retry_callback,
    "        onSliceCompleted: (List<TextBlock>, Int, Boolean, Boolean) -> Unit = { _, _, _, _ -> }, // KMK\n"
    "        cuts: List<Int> = emptyList(), // KMK\n",
    1,
)
service = replace_once(service,
                       "recogniseTall(bitmap, source, engine, betweenStrips, onRead, cuts)",
                       "recogniseTall(bitmap, source, engine, betweenStrips, onSliceCompleted, cuts)",
                       "Forward slice events from retry OCR")
service = replace_once(
    service,
    "val onRead: (List<TextBlock>, Int) -> Unit = { read, readDownTo ->\n" +
    "                        // Copied: grouping may change the blocks it is given.\n" +
    "                        if (progressive) {\n" +
    "                            val lines = read.map { it.copy(box = Rect(it.box)) }\n" +
    "                            readings.trySend(Reading(lines, readDownTo, readDownTo in cuts))\n" +
    "                        }\n" +
    "                    }",
    "val onSliceCompleted: (List<TextBlock>, Int, Boolean, Boolean) -> Unit = { read, readDownTo, cleanCut, finalPage ->\n" +
    "                        metrics.sliceCompleted()\n" +
    "                        if (progressive) {\n" +
    "                            val lines = read.map { it.copy(box = Rect(it.box)) }\n" +
    "                            readings.trySend(Reading(lines, readDownTo, cleanCut, finalPage))\n" +
    "                        }\n" +
    "                    }",
    "Wire cumulative per-slice readings into the early channel",
)
service = replace_once(
    service,
    "recogniseByRegions(bitmap, ocrLanguage, readLevel, readEngine, sureThreshold, yieldGate, onRead)",
    "recogniseByRegions(\n" +
    "                                    bitmap, ocrLanguage, readLevel, readEngine, sureThreshold,\n" +
    "                                    betweenRegions = yieldGate, onSliceCompleted = onSliceCompleted,\n" +
    "                                )",
    "Stream OCR regions as they finish",
)
service = replace_once(service, "onRead = onRead,", "onSliceCompleted = onSliceCompleted,",
                       "Forward slice events to full-page OCR fallback")
service = replace_once(
    service,
    "                        // The page is read: finish the batch in flight, start no other early one.\n" +
    "                        early.readingDone = true",
    "                        // Final cumulative snapshot after window and closer-look recovery too.\n" +
    "                        onSliceCompleted(read, bitmap.height, false, true)\n" +
    "                        // The page is read: finish the batch in flight, start no other early one.\n" +
    "                        early.readingDone = true",
    "Emit final post-recovery OCR snapshot",
)
service = replace_once(
    service,
    "private class Reading(val lines: List<TextBlock>, val readDownTo: Int, val cleanCut: Boolean)",
    "private class Reading(val lines: List<TextBlock>, val readDownTo: Int, val cleanCut: Boolean, val finalPage: Boolean)",
    "Carry final-page state in progressive OCR snapshots",
)
service = replace_once(
    service,
    "    private fun selectBlocks(bitmap: Bitmap, grouped: List<TextBlock>): List<TextBlock> =\n" +
    "        joinCaptionColumns(bitmap, joinTightColumns(filterOcr(bitmap, grouped)))",
    "    private fun selectBlocks(bitmap: Bitmap, grouped: List<TextBlock>): List<TextBlock> =\n" +
    "        OcrTextSanitizer.filter(joinCaptionColumns(bitmap, joinTightColumns(filterOcr(bitmap, grouped))))",
    "Filter scan-site noise before language routing and batch sizing",
)

bubble_context_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/BubbleContextPlanner.kt"
bubble_context = r'''package eu.kanade.tachiyomi.ui.reader.translate

import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Builds provider contexts from independently identified OCR bubbles.
 * Proximity is measured in page pixels and adapts to the detected text height.
 */
internal object BubbleContextPlanner {
    internal data class Bubble(
        val index: Int,
        val text: String,
        val textBounds: BubbleRegionDetector.Bounds,
        val regionBounds: BubbleRegionDetector.Bounds,
    )
    internal data class Context(val indices: List<Int>, val characterCount: Int)

    const val MIN_CONTEXT_CHARS = 100
    const val FALLBACK_CONTEXT_BUBBLES = 4
    private const val FIRST_CONTEXT_MAX_CHARS = 400
    private const val LATER_CONTEXT_MAX_CHARS = 700
    private const val MAX_CONTEXT_ITEMS = 40
    private const val MAX_COMPONENT_SPAN_GAPS = 4

    fun nextContext(
        bubbles: List<Bubble>,
        batchNumber: Int,
        flushPending: Boolean = false,
    ): Context? {
        if (bubbles.isEmpty()) return null
        val ordered = bubbles.filter { it.text.isNotBlank() }.sortedBy { it.index }
        if (ordered.isEmpty()) return null
        val gapLimit = spatialGapLimit(ordered)
        val parent = IntArray(ordered.size) { it }
        val componentLeft = IntArray(ordered.size) { ordered[it].regionBounds.left }
        val componentTop = IntArray(ordered.size) { ordered[it].regionBounds.top }
        val componentRight = IntArray(ordered.size) { ordered[it].regionBounds.right }
        val componentBottom = IntArray(ordered.size) { ordered[it].regionBounds.bottom }
        // Nearby bubbles may form a local dialogue context, but a chain must not bridge
        // distant parts of an entire page.
        val maxComponentSpan = gapLimit * MAX_COMPONENT_SPAN_GAPS

        fun root(value: Int): Int {
            var node = value
            while (parent[node] != node) {
                parent[node] = parent[parent[node]]
                node = parent[node]
            }
            return node
        }
        fun connect(first: Int, second: Int) {
            val a = root(first)
            val b = root(second)
            if (a == b) return
            val left = min(componentLeft[a], componentLeft[b])
            val top = min(componentTop[a], componentTop[b])
            val right = max(componentRight[a], componentRight[b])
            val bottom = max(componentBottom[a], componentBottom[b])
            if (right - left > maxComponentSpan || bottom - top > maxComponentSpan) return
            parent[b] = a
            componentLeft[a] = left
            componentTop[a] = top
            componentRight[a] = right
            componentBottom[a] = bottom
        }
        for (first in ordered.indices) {
            for (second in first + 1 until ordered.size) {
                if (isNearby(ordered[first].regionBounds, ordered[second].regionBounds, gapLimit)) {
                    connect(first, second)
                }
            }
        }

        val components = LinkedHashMap<Int, MutableList<Bubble>>()
        ordered.indices.forEach { index ->
            components.getOrPut(root(index)) { ArrayList() }.add(ordered[index])
        }
        val sortedComponents = components.values.sortedBy { component -> component.minOf { it.index } }
        val maxChars = if (batchNumber <= 0) FIRST_CONTEXT_MAX_CHARS else LATER_CONTEXT_MAX_CHARS

        // A 100+ character context always outranks a short four-bubble fallback elsewhere.
        val component = (
            sortedComponents.firstOrNull {
                it.sumOf { bubble -> bubble.text.length } >= MIN_CONTEXT_CHARS
            } ?: sortedComponents.firstOrNull {
                it.size >= FALLBACK_CONTEXT_BUBBLES
            } ?: if (flushPending) sortedComponents.firstOrNull() else null
        ) ?: return null
        val componentChars = component.sumOf { it.text.length }

        val selected = ArrayList<Bubble>()
        var selectedChars = 0
        val fallbackFour = !flushPending &&
            componentChars < MIN_CONTEXT_CHARS &&
            component.size >= FALLBACK_CONTEXT_BUBBLES
        val itemLimit = if (fallbackFour) FALLBACK_CONTEXT_BUBBLES else MAX_CONTEXT_ITEMS
        for (bubble in component) {
            if (selected.size >= itemLimit) break
            if (selected.isNotEmpty() && selectedChars + bubble.text.length > maxChars) break
            selected += bubble
            selectedChars += bubble.text.length
        }
        if (selected.isEmpty()) return null

        if (!flushPending && selectedChars < MIN_CONTEXT_CHARS &&
            selected.size < FALLBACK_CONTEXT_BUBBLES
        ) {
            val trigger = component.drop(selected.size).firstOrNull {
                it.text.length >= MIN_CONTEXT_CHARS
            }
            if (trigger != null) return Context(listOf(trigger.index), trigger.text.length)
            return null
        }
        return Context(selected.map { it.index }, selectedChars)
    }

    private fun spatialGapLimit(bubbles: List<Bubble>): Int {
        val spans = bubbles.map {
            min(it.textBounds.width().coerceAtLeast(1), it.textBounds.height().coerceAtLeast(1))
        }.sorted()
        return (spans[spans.size / 2] * 2.5f).roundToInt().coerceIn(24, 120)
    }

    private fun isNearby(
        first: BubbleRegionDetector.Bounds,
        second: BubbleRegionDetector.Bounds,
        limit: Int,
    ): Boolean {
        val dx = max(max(first.left - second.right, second.left - first.right), 0)
        val dy = max(max(first.top - second.bottom, second.top - first.bottom), 0)
        return hypot(dx.toDouble(), dy.toDouble()) <= limit
    }
}
'''
write(bubble_context_path, bubble_context)

context_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/BubbleContextPlannerTest.kt"
context_tests = r'''package eu.kanade.tachiyomi.ui.reader.translate

import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class BubbleContextPlannerTest {
    private fun bubble(index: Int, chars: Int, x: Int = 0, y: Int = index * 50) =
        BubbleContextPlanner.Bubble(
            index, "x".repeat(chars),
            BubbleRegionDetector.Bounds(x, y, x + 80, y + 24),
            BubbleRegionDetector.Bounds(x, y, x + 80, y + 24),
        )

    @Test fun aSingleHundredCharacterBubbleIsSentImmediately() {
        val result = BubbleContextPlanner.nextContext(listOf(bubble(0, 100)), 0)
        result?.indices shouldBe listOf(0)
        result?.characterCount shouldBe 100
    }

    @Test fun aSingleTwoHundredCharacterBubbleDoesNotWaitForLowerBubbles() {
        val result = BubbleContextPlanner.nextContext(listOf(bubble(0, 200)), 0)
        result?.indices shouldBe listOf(0)
        result?.characterCount shouldBe 200
    }

    @Test fun twoNearbyTwoHundredCharacterBubblesShareOneContext() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 200, 0, 0), bubble(1, 200, 100, 0)), 0,
        )
        result?.indices shouldBe listOf(0, 1)
        result?.characterCount shouldBe 400
    }

    @Test fun ninetyFiveEarlierCharactersJoinTheNearbyHundredCharacterTrigger() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 20, y = 0), bubble(1, 30, y = 50),
                bubble(2, 45, y = 100), bubble(3, 100, y = 150)), 0,
        )
        result?.indices shouldBe listOf(0, 1, 2, 3)
        result?.characterCount shouldBe 195
    }

    @Test fun nearbyEarlierSmallBubblesJoinALargeBubble() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 20, y = 0), bubble(1, 30, y = 50), bubble(2, 200, y = 100)), 0,
        )
        result?.indices shouldBe listOf(0, 1, 2)
        result?.characterCount shouldBe 250
    }
    @Test fun twoNearbySmallBubblesJoinAnEightyCharacterBubble() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 10, y = 0), bubble(1, 20, y = 50), bubble(2, 80, y = 100)), 0,
        )
        result?.indices shouldBe listOf(0, 1, 2)
        result?.characterCount shouldBe 110
    }

    @Test fun fourNearbySmallBubblesCanUseTheFallbackContext() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 10, y = 0), bubble(1, 12, y = 50),
                bubble(2, 14, y = 100), bubble(3, 16, y = 150)), 0,
        )
        result?.indices shouldBe listOf(0, 1, 2, 3)
        result?.characterCount shouldBe 52
    }

    @Test fun oneSmallBubbleRemainsPendingUntilMoreContextArrives() {
        BubbleContextPlanner.nextContext(listOf(bubble(0, 95)), 0) shouldBe null
    }

    @Test fun subHundredFallbackDoesNotSwallowMoreThanTheFirstFourBubbles() {
        val result = BubbleContextPlanner.nextContext(
            List(6) { bubble(it, 10, y = it * 50) }, 0,
        )
        result?.indices shouldBe listOf(0, 1, 2, 3)
        result?.characterCount shouldBe 40
    }

    @Test fun aDistantReadyBubbleDoesNotForceAnEarlierSmallComponentToDispatch() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 50, y = 0), bubble(1, 150, y = 300)), 0,
        )
        result?.indices shouldBe listOf(1)
        result?.characterCount shouldBe 150
    }

    @Test fun nearbyBubbleChainsCannotBridgeAcrossTheWholePage() {
        val result = BubbleContextPlanner.nextContext(
            List(8) { bubble(it, 10, y = it * 50) }, 0,
        )
        result?.indices shouldBe listOf(0, 1, 2, 3)
        result?.characterCount shouldBe 40
    }

    @Test fun aHundredCharacterContextOutranksAnEarlierFourBubbleFallback() {
        val bubbles = listOf(
            bubble(0, 10, y = 0),
            bubble(1, 10, y = 50),
            bubble(2, 10, y = 100),
            bubble(3, 10, y = 150),
            bubble(4, 200, y = 500),
        )
        val result = BubbleContextPlanner.nextContext(bubbles, 0)
        result?.indices shouldBe listOf(4)
        result?.characterCount shouldBe 200
    }

    @Test fun finalPageFlushesAContextBelowTheNormalMinimum() {
        val result = BubbleContextPlanner.nextContext(
            listOf(bubble(0, 35), bubble(1, 40, y = 50)), 0, flushPending = true,
        )
        result?.indices shouldBe listOf(0, 1)
        result?.characterCount shouldBe 75
    }

    @Test fun laterContextsUseSevenHundredCharacterUpperLimit() {
        val result = BubbleContextPlanner.nextContext(
            List(5) { bubble(it, 150, y = it * 50) }, 1,
        )
        result?.indices shouldBe listOf(0, 1, 2, 3)
        result?.characterCount shouldBe 600
    }
}
'''
write(context_test_path, context_tests)

new_regions = r'''    private suspend fun recogniseByRegions(
        bitmap: Bitmap,
        source: String,
        level: Int,
        engine: OcrEngine,
        sureThreshold: Float = 0.97f,
        betweenRegions: suspend () -> Unit,
        onSliceCompleted: (List<TextBlock>, Int, Boolean, Boolean) -> Unit = { _, _, _, _ -> },
    ): Pair<List<TextBlock>, Int>? {
        val pending = ArrayList<Rect>()
        val lines = ArrayList<TextBlock>()
        var regionCount = 0
        var detectedAnyBox = false
        var y = 0

        while (y < bitmap.height) {
            val last = y + STRIP_HEIGHT + STRIP_OVERLAP >= bitmap.height
            val stripHeight = if (last) bitmap.height - y else STRIP_HEIGHT + STRIP_OVERLAP
            val strip = if (y == 0 && last) bitmap else Bitmap.createBitmap(bitmap, 0, y, bitmap.width, stripHeight)
            val detected = try {
                paddleOcr.locate(strip, source)
            } finally {
                if (strip !== bitmap) strip.recycle()
            } ?: return null

            val keepFrom = if (y > 0) STRIP_OVERLAP / 2 else 0
            val keepTo = if (last) stripHeight else stripHeight - STRIP_OVERLAP / 2
            detected.filter { it.centerY() in keepFrom until keepTo }.forEach { box ->
                if (box.width() > 0 && box.height() > 0) {
                    pending += Rect(box).apply { offset(0, y) }
                    detectedAnyBox = true
                }
            }
            if (pending.isNotEmpty()) {
                val unique = RegionPlanner.deduplicateBoxes(pending)
                pending.clear()
                pending.addAll(unique)
            }

            val safeDownTo = if (last) bitmap.height
                else (y + STRIP_HEIGHT + STRIP_OVERLAP / 2).coerceAtMost(bitmap.height)
            val stableBefore = if (last) bitmap.height else safeDownTo - REGION_SETTLE_GUARD

            while (pending.isNotEmpty()) {
                val candidate = RegionPlanner.regions(pending, bitmap.width, bitmap.height)
                    .firstOrNull { last || it.bottom <= stableBefore } ?: break
                if (regionCount >= MAX_READ_REGIONS) return null

                val base = Bitmap.createBitmap(
                    bitmap, candidate.left, candidate.top, candidate.width(), candidate.height(),
                )
                var input: Bitmap? = null
                try {
                    val factor = RegionPlanner.scaleFactor(
                        candidate.width(), candidate.height(), maxOcrRegionPixels,
                        REGION_TARGET_SIDE, REGION_MAX_ENLARGE,
                    )
                    input = if (kotlin.math.abs(factor - 1f) > 0.01f) {
                        Bitmap.createScaledBitmap(
                            base,
                            max(16, (candidate.width() * factor).roundToInt()),
                            max(16, (candidate.height() * factor).roundToInt()),
                            true,
                        )
                    } else {
                        base
                    }
                    val recognised = recogniseWithRetry(
                        input, source, level, engine, sureThreshold = sureThreshold,
                        betweenStrips = betweenRegions,
                    )
                    for (line in recognised) {
                        if (line.text.isBlank()) continue
                        val mapped = line.fromCrop(factor, candidate.left, candidate.top)
                        if (candidate.contains(mapped.box.centerX(), mapped.box.centerY())) lines += mapped
                    }
                } finally {
                    input?.takeIf { it !== base }?.recycle()
                    base.recycle()
                }

                regionCount++
                pending.removeAll { candidate.contains(it.centerX(), it.centerY()) }
                betweenRegions()
            }

            onSliceCompleted(PaddleOcrMath.orderBlocks(lines), safeDownTo, false, false)
            if (last) break
            betweenRegions()
            y += STRIP_HEIGHT
        }

        if (!detectedAnyBox || regionCount == 0) return null
        return PaddleOcrMath.orderBlocks(lines) to regionCount
    }'''
service = replace_function(
    service,
    "    private suspend fun recogniseByRegions(",
    "    /**\n     * Reads the page in bands (see [PageWindows])",
    new_regions,
    "Replace delayed full-page region OCR with per-slice recognition",
)

new_tall = r'''    private suspend fun recogniseTall(
        bitmap: Bitmap,
        source: String,
        engine: OcrEngine = ocr,
        betweenStrips: suspend () -> Unit = {},
        onSliceCompleted: (List<TextBlock>, Int, Boolean, Boolean) -> Unit = { _, _, _, _ -> }, // KMK
        cuts: List<Int> = emptyList(), // KMK
    ): List<TextBlock> {
        if (cuts.isNotEmpty()) {
            val lines = ArrayList<TextBlock>()
            var top = 0
            for (bottom in cuts + bitmap.height) {
                val band = Bitmap.createBitmap(bitmap, 0, top, bitmap.width, bottom - top)
                try {
                    engine.recognise(band, source).forEach { lines += it.offsetBy(0, top) }
                } finally {
                    band.recycle()
                }
                onSliceCompleted(lines.toList(), bottom, bottom in cuts, false)
                if (bottom < bitmap.height) betweenStrips()
                top = bottom
            }
            return lines
        }

        if (bitmap.height <= STRIP_HEIGHT + STRIP_OVERLAP) {
            val lines = engine.recognise(bitmap, source)
            onSliceCompleted(lines, bitmap.height, false, false)
            return lines
        }

        val all = ArrayList<TextBlock>()
        var y = 0
        while (y < bitmap.height) {
            val last = y + STRIP_HEIGHT + STRIP_OVERLAP >= bitmap.height
            val stripHeight = if (last) bitmap.height - y else STRIP_HEIGHT + STRIP_OVERLAP
            val strip = Bitmap.createBitmap(bitmap, 0, y, bitmap.width, stripHeight)
            try {
                for (block in engine.recognise(strip, source)) {
                    val center = block.box.centerY()
                    val keepFrom = if (y > 0) STRIP_OVERLAP / 2 else 0
                    val keepTo = if (last) stripHeight else stripHeight - STRIP_OVERLAP / 2
                    if (center in keepFrom until keepTo) all += block.offsetBy(0, y)
                }
            } finally {
                strip.recycle()
            }
            val readDownTo = if (last) bitmap.height
                else (y + STRIP_HEIGHT + STRIP_OVERLAP / 2).coerceAtMost(bitmap.height)
            onSliceCompleted(all.toList(), readDownTo, false, false)
            if (last) break
            betweenStrips()
            y += STRIP_HEIGHT
        }
        return all
    }'''
service = replace_function(
    service,
    "    private suspend fun recogniseTall(",
    "    // KMK -->\n    /**\n     * Where a normal page can be cut into bands",
    new_tall,
    "Emit cumulative OCR results after each strip",
)

new_early = r'''    private suspend fun translateWhileReading(
        early: EarlyDraw,
        readings: ReceiveChannel<Reading>,
        bitmap: Bitmap,
        source: String,
        target: String,
        style: RenderStyle,
        imageHash: String,
        manual: List<StoredBlock>,
        priority: () -> Int,
        pageAnalysis: Deferred<CaptionRegion.Page>?,
        metrics: PageMetrics,
        onPartialImage: suspend (ByteArray) -> Unit,
    ) {
        try {
            for (incoming in readings) {
                var reading = incoming
                val firstDispatch = early.texts.isEmpty()
                if (!reading.cleanCut && !reading.finalPage) {
                    delay(if (firstDispatch) EARLY_FIRST_SETTLE_MS else EARLY_NEXT_SETTLE_MS)
                    while (true) {
                        val newer = readings.tryReceive().getOrNull() ?: break
                        reading = newer
                    }
                }

                val lineSizes = reading.lines.map { min(it.box.width(), it.box.height()) }
                val safeCut = if (reading.finalPage) bitmap.height
                    else ProgressiveReading.settledAbove(reading.readDownTo, lineSizes, reading.cleanCut)
                val settled = selectBlocks(bitmap, groupLines(bitmap, reading.lines)).filter { block ->
                    block.box.bottom <= safeCut &&
                        manual.none { Rect.intersects(Rect(it.left, it.top, it.right, it.bottom), block.box) }
                }

                while (true) {
                    val waiting = settled.filter { block ->
                        RetranslateScope.match(listOf(block.box.toScopeBox()), early.boxes()).single() < 0
                    }
                    val assignments = TranslationLanguageGate.assign(
                        blocks = waiting,
                        primaryLanguage = source,
                        stage = preferences.translationLanguageStage().get(),
                        secondaryLanguage = preferences.translationSecondaryLanguage().get(),
                        tertiaryLanguage = preferences.translationTertiaryLanguage().get(),
                    )
                    val allowed = assignments.keys.sorted()
                    if (allowed.isEmpty()) break

                    val blockSource = assignments.getValue(allowed.first())
                    val run = allowed.takeWhile { assignments.getValue(it) == blockSource }
                        .map { waiting[it] }
                    val texts = run.map {
                        LatinOcrFixer.fix(PaddleOcrMath.normalizeForTranslation(it.text), blockSource)
                    }
                    // Use the same page-scoped Ascent th3 flood-fill session as OCR line grouping.
                    // A rejected detector result safely falls back to the original OCR text bounds.
                    val candidates = run.mapIndexed { index, block ->
                        val detected = bubbleSession(bitmap).detectDetailed(block.box)
                        val textBounds = BubbleRegionDetector.Bounds(
                            block.box.left, block.box.top, block.box.right, block.box.bottom,
                        )
                        val regionBounds = if (
                            detected.rejection == null &&
                            detected.bounds.width() > 0 &&
                            detected.bounds.height() > 0
                        ) detected.bounds else textBounds
                        BubbleContextPlanner.Bubble(
                            index = index,
                            text = texts[index],
                            textBounds = textBounds,
                            regionBounds = regionBounds,
                        )
                    }
                    val context = BubbleContextPlanner.nextContext(
                        candidates,
                        early.batches,
                        flushPending = reading.finalPage,
                    ) ?: break
                    val selectedIndexes = context.indices
                    val selectedTexts = selectedIndexes.map { texts[it] }
                    val blocks = selectedIndexes.mapIndexed { index, runIndex ->
                        val block = run[runIndex]
                        block.copy(
                            id = "early:" + (early.texts.size + index),
                            readingOrder = early.texts.size + index,
                        )
                    }
                    var newlyRendered = 0
                    val outcome = translateAll(
                        bitmap = bitmap,
                        blocks = blocks,
                        texts = selectedTexts,
                        source = blockSource,
                        target = target,
                        priority = priority,
                        checkCurrentPage = { ensureVisiblePage(true, priority) },
                        startBatch = early.batches,
                        metrics = metrics,
                    ) { completed ->
                        val translatedBlocks = ArrayList<TextBlock>()
                        val translatedTexts = ArrayList<String>()
                        completed.toSortedMap().forEach { (localIndex, translated) ->
                            val block = blocks.getOrNull(localIndex) ?: return@forEach
                            if (translated.isBlank()) return@forEach
                            translatedBlocks += block
                            translatedTexts += translated
                        }
                        if (translatedBlocks.isNotEmpty()) {
                            val surface = early.surface
                                ?: bitmap.copy(Bitmap.Config.ARGB_8888, true)?.also { early.surface = it }
                                ?: return@translateAll
                            val analysed = pageAnalysis?.let { runCatching { it.await() }.getOrNull() }
                            ensureVisiblePage(true, priority)
                            val drawable = PageTranslationMapping.associate(translatedBlocks, translatedTexts)
                            val restored = renderBlocksInto(
                                bitmap = surface,
                                blocks = drawable,
                                style = style,
                                targetLanguage = target,
                                imageHash = imageHash,
                                priority = priority,
                                analysedPage = analysed,
                                publishStatus = true,
                            )
                            if (!restored) early.renderFailed = true
                            translatedBlocks.forEachIndexed { index, block ->
                                early.texts += EarlyText(
                                    block.box.toScopeBox(), block.text, translatedTexts[index],
                                )
                            }
                            newlyRendered += translatedBlocks.size
                            ensureVisiblePage(true, priority)
                            metrics.drawn()
                            onPartialImage(encode(surface))
                        }
                    }
                    early.batches += outcome.batches
                    early.usedVision = early.usedVision || outcome.usedVision
                    if (outcome.profileName.isNotBlank()) early.profileName = outcome.profileName
                    if (newlyRendered == 0) break
                }
            }
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            logcat(LogPriority.WARN, error) { "Early translation stopped; the page is finished after reading" }
        } catch (error: OutOfMemoryError) {
            logcat(LogPriority.WARN, error) { "Early translation stopped; the page is finished after reading" }
        }
    }'''
service = replace_function(
    service,
    "    private suspend fun translateWhileReading(",
    "    // KMK <--\n\n    // KMK -->\n    private fun joinTightColumns",
    new_early,
    "Dispatch partial batches and render per completed translation",
)

service = replace_once(service, "    private const val STRIP_OVERLAP = 200",
                       "    private const val STRIP_OVERLAP = 100",
                       "Use 100 px detector and recognizer overlap")
service = replace_once(service, "    private const val MAX_READ_REGIONS = 90",
                       "    private const val MAX_READ_REGIONS = 90\n" +
                       "    private const val REGION_SETTLE_GUARD = 300\n" +
                       "    private const val EARLY_FIRST_SETTLE_MS = 200L\n" +
                       "    private const val EARLY_NEXT_SETTLE_MS = 150L",
                       "Add safe region and early-dispatch bounds")
service = replace_once(service, 'private const val CLEAN_PATCH_VERSION = "hayai-v3"',
                       'private const val CLEAN_PATCH_VERSION = "hayai-v4-progressive"',
                       "Invalidate old inpaint crop snapshots")
write(service_path, service)

# 6. Keep inpainting on the tight text crop and cap only the optional reusable pixel snapshot.
clean_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CleanBackground.kt"
clean = read(clean_path)
kotlin_name = '"' + chr(36) + '{grown.left}_${grown.top}_${grown.right}_${grown.bottom}_${around.left}_${around.top}.png"'
old_snapshot = '''        val before = IntArray(around.width() * around.height())
        bitmap.getPixels(before, 0, around.width(), around.left, around.top, around.width(), around.height())
        if (!run(grown)) return false
        runCatching {
            directory.mkdirs()
            val after = IntArray(before.size)
            bitmap.getPixels(after, 0, around.width(), around.left, around.top, around.width(), around.height())
            val patch = Bitmap.createBitmap(
                changesOnly(before, after),
                around.width(),
                around.height(),
                Bitmap.Config.ARGB_8888,
            )
            val name = ''' + kotlin_name + '''
            File(directory, name).outputStream().use {
                patch.compress(Bitmap.CompressFormat.PNG, 100, it)
            }
            patch.recycle()
            trim()
        }
        return true'''
new_snapshot = '''        val snapshotPixels = around.width().toLong() * around.height().toLong()
        if (snapshotPixels > MAX_PATCH_PIXELS) return run(grown)
        val before = try {
            IntArray(snapshotPixels.toInt())
        } catch (_: OutOfMemoryError) {
            return run(grown)
        }
        bitmap.getPixels(before, 0, around.width(), around.left, around.top, around.width(), around.height())
        if (!run(grown)) return false
        runCatching {
            directory.mkdirs()
            val after = IntArray(before.size)
            bitmap.getPixels(after, 0, around.width(), around.left, around.top, around.width(), around.height())
            val patch = Bitmap.createBitmap(
                changesOnly(before, after),
                around.width(),
                around.height(),
                Bitmap.Config.ARGB_8888,
            )
            try {
                val name = listOf(
                    grown.left, grown.top, grown.right, grown.bottom, around.left, around.top,
                ).joinToString("_") + ".png"
                File(directory, name).outputStream().use {
                    patch.compress(Bitmap.CompressFormat.PNG, 100, it)
                }
            } finally {
                patch.recycle()
            }
            trim()
        }
        return true'''
clean = replace_once(clean, old_snapshot, new_snapshot, "Bound inpaint cache memory and recycle the patch bitmap")
clean = replace_once(clean, "        private const val MARGIN = 8",
                     "        private const val MARGIN = 4\n        private const val MAX_PATCH_PIXELS = 512_000L",
                     "Keep crop margin tight and cap patch snapshot area")
write(clean_path, clean)

# 7. Record the first completed OCR slice and its count in the device report.
metrics_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageMetrics.kt"
metrics = read(metrics_path)
metrics = replace_once(metrics, "    private var readDone = -1L",
                       "    private var readDone = -1L\n    private var firstSlice = -1L\n    private var slices = 0",
                       "Add per-slice OCR timing state")
metrics = replace_once(
    metrics,
    "    fun read() {\n        readDone = now() - started\n    }",
    "    fun read() {\n        readDone = now() - started\n    }\n\n" +
    "    fun sliceCompleted() {\n        slices++\n        if (firstSlice < 0) firstSlice = now() - started\n    }",
    "Record each completed OCR slice",
)
metrics = replace_once(
    metrics,
    '"== TIMING ==\\nocr_done_ms=$readDone first_translation_ms=$firstTranslation " +',
    '"== TIMING ==\\nocr_first_slice_ms=$firstSlice ocr_slices=$slices ocr_done_ms=$readDone first_translation_ms=$firstTranslation " +',
    "Expose first-slice timing and count",
)
write(metrics_path, metrics)

# 8. Force rebuilt rendering after changing crop margins and incremental cleanup behavior.
renderer_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageRenderer.kt"
renderer = read(renderer_path)
renderer = replace_once(renderer, "const val VERSION = 35", "const val VERSION = 36",
                        "Invalidate old rendered page cache")
write(renderer_path, renderer)

# 9. Regression tests.
planner_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlannerTest.kt"
planner_tests = read(planner_test_path)
old_tiers = '''    @Test
    fun `batches grow from 400 to 700 to 1500 characters`() {
        val batches = TranslationBatchPlanner.plan(texts(count = 60, length = 100))
        batches.map { it.chars() } shouldBe listOf(400, 700, 1500, 1500, 1500, 400)
    }'''
new_tiers = '''    @Test
    fun `batches grow from 400 to 700 characters and keep the later cap`() {
        val batches = TranslationBatchPlanner.plan(texts(count = 60, length = 100))
        batches.map { it.chars() } shouldBe listOf(400, 700, 700, 700, 700, 700, 700, 700, 700)
    }'''
planner_tests = replace_once(planner_tests, old_tiers, new_tiers, "Update planner tests to remove the 1500 tier")
planner_tests = replace_once(planner_tests, "listOf(700, 1500)", "listOf(700, 700, 700, 100)",
                             "Update later language run expectations without a 1500 tier")
old_overflow_test = (
    "    @Test\n    fun " + tick + "a batch may pass its limit by twenty characters to finish a text" + tick + "() {\n"
    '        TranslationBatchPlanner.plan(listOf("a".repeat(200), "b".repeat(220), "c")).map { it.chars() } shouldBe\n'
    "            listOf(420, 1)\n"
    '        TranslationBatchPlanner.plan(listOf("a".repeat(200), "b".repeat(221))).map { it.chars() } shouldBe\n'
    "            listOf(200, 221)\n"
    "    }"
)
new_overflow_test = '''    @Test
    fun noBatchExceedsItsTierWhenTheNextWholeBubbleDoesNotFit() {
        TranslationBatchPlanner.plan(listOf("a".repeat(200), "b".repeat(220), "c")).map { it.chars() } shouldBe
            listOf(200, 221)
        TranslationBatchPlanner.plan(listOf("a".repeat(200), "b".repeat(221))).map { it.chars() } shouldBe
            listOf(200, 221)
    }'''
planner_tests = replace_once(planner_tests, old_overflow_test, new_overflow_test, "Replace batch overflow test")
old_long_test = (
    "    @Test\n    fun " + tick + "a text longer than the first batch is not cut" + tick + "() {\n"
    '        val batches = TranslationBatchPlanner.plan(listOf("x".repeat(900), "short."))\n'
    "        batches.first().parts.single().partCount shouldBe 1\n"
    "        batches.first().chars() shouldBe 900\n"
    "    }"
)
new_long_test = '''    @Test
    fun anOverSizedBubbleIsSplitAcrossExactTierLimits() {
        val batches = TranslationBatchPlanner.plan(listOf("x".repeat(900)))
        batches.map { it.chars() } shouldBe listOf(400, 500)
        batches.flatMap { it.parts }.map { it.partCount }.distinct() shouldBe listOf(2)
        batches.forEachIndexed { index, batch ->
            (batch.chars() <= TranslationBatchPlanner.limitFor(index)) shouldBe true
        }
    }'''
planner_tests = replace_once(planner_tests, old_long_test, new_long_test, "Test safe splitting of long OCR bubbles")
write(planner_test_path, planner_tests)

progressive_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReadingTest.kt"
progressive_tests = read(progressive_test_path)
old_first_test = (
    "    @Test\n    fun " + tick + "nothing is sent until the first batch is full" + tick + "() {\n"
    "        ProgressiveReading.readyCount(listOf(text(150), text(200)), 0) shouldBe 0\n"
    "        ProgressiveReading.readyCount(listOf(text(150), text(260)), 0) shouldBe 2\n"
    "    }"
)
new_first_test = '''    @Test
    fun characterOnlyReadinessDoesNotOverrideTheBubbleContextMinimum() {
        ProgressiveReading.readyCount(listOf(text(150), text(200)), 0) shouldBe 0
        ProgressiveReading.readyCount(listOf(text(150), text(260)), 0) shouldBe 1
    }'''
progressive_tests = replace_once(progressive_tests, old_first_test, new_first_test, "Keep the non-streaming readiness regression")
progressive_tests = replace_once(
    progressive_tests,
    "ProgressiveReading.readyCount(listOf(text(500), text(210)), 1) shouldBe 2",
    "ProgressiveReading.readyCount(listOf(text(500), text(200)), 1) shouldBe 2",
    "Test exact 700-character second tier",
)
write(progressive_test_path, progressive_tests)

region_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlannerTest.kt"
region_tests = read(region_test_path)
region_anchor = "    @Test\n    fun " + tick + "padded regions stay inside the page" + tick + "() {"
region_replacement = '''    @Test
    fun overlappingDetectorBoxesFromAdjacentStripsAreDeduplicated() {
        val boxes = RegionPlanner.deduplicateBoxes(
            listOf(
                Rect(100, 100, 200, 140),
                Rect(102, 101, 201, 141),
                Rect(300, 100, 400, 140),
            ),
        )
        boxes.size shouldBe 2
        boxes.first().contains(Rect(100, 100, 201, 141)) shouldBe true
    }

    @Test
    fun paddedRegionsStayInsideThePage() {'''
region_tests = replace_once(region_tests, region_anchor, region_replacement,
                            "Add detector overlap deduplication regression")
write(region_test_path, region_tests)

sanitizer_test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/OcrTextSanitizerTest.kt"
sanitizer_tests = r'''package eu.kanade.tachiyomi.ui.reader.translate

import android.graphics.Rect
import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class OcrTextSanitizerTest {
    @Test
    fun knownReadFirstWatermarkIsRemoved() {
        OcrTextSanitizer.clean("READ FIRST AT MANHUAPLUS.COM") shouldBe ""
    }

    @Test
    fun urlIsRemovedWithoutLosingDialogue() {
        OcrTextSanitizer.clean("WELCOME TO THE CITY https://example.com/chapter") shouldBe
            "WELCOME TO THE CITY"
    }

    @Test
    fun symbolNoiseIsRemovedButShortDialogueIsPreserved() {
        OcrTextSanitizer.clean("!!!") shouldBe ""
        OcrTextSanitizer.clean("NO!") shouldBe "NO!"
    }

    @Test
    fun sanitisedTextIsTheTextKeptForTranslation() {
        val block = TextBlock(Rect(10, 10, 100, 40), "READ FIRST AT example.com")
        OcrTextSanitizer.filter(listOf(block)) shouldBe emptyList()
    }
}
'''
write(sanitizer_test_path, sanitizer_tests)

print("Progressive OCR/translation patch applied.")
print("Added slice streaming, 100-character spatial bubble contexts, 400/700 batch caps,")
print("Ascent th3 geometry routing, watermark filtering, safe inpaint snapshots and timing reports.")
