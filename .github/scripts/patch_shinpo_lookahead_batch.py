#!/usr/bin/env python3
"""Harden chapter lookahead lifetime and enforce Shinpo translation batch limits."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_lookahead_batch.py <shinpo-source-root>")
root = Path(sys.argv[1]).resolve()
if not (root / "app/src/main/java").is_dir():
    raise SystemExit(f"Not a Shinpo source tree: {root}")


def read(rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise SystemExit(f"Required source file is missing: {rel}")
    return path.read_text(encoding="utf-8")


def write(rel: str, content: str) -> None:
    (root / rel).write_text(content, encoding="utf-8", newline="\n")


def once(content: str, old: str, new: str, label: str) -> str:
    count = content.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return content.replace(old, new, 1)


# A page-turn changes priority, not the lifetime of the chapter scanner. The scanner
# keeps consuming the current chapter; a different chapter is queued after that pass.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationLookahead.kt"
value = read(path)
value = value.replace("import kotlinx.coroutines.cancelAndJoin\n", "")
value = value.replace("import kotlinx.coroutines.withTimeoutOrNull\n", "")
value = once(
    value,
    '''    init {
        scope.launch {
            for (request in requests) {
                activeJob?.cancelAndJoin()
                if (visible.value) {
                    activeJob = launch(Dispatchers.IO) { process(request) }
                } else {
                    activeJob = launch(Dispatchers.IO) {
                        visible.first { it }
                        process(request)
                    }
                }
            }
        }
    }''',
    '''    init {
        scope.launch {
            for (signal in requests) {
                // A page change is only a priority update. Never cancel an in-progress chapter scan.
                if (activeJob?.isActive == true) continue
                val request = latestRequest ?: signal
                activeJob = launch(Dispatchers.IO) {
                    try {
                        visible.first { it }
                        process(request)
                    } finally {
                        // If the reader entered another chapter during this pass, start its reserve next.
                        val newest = latestRequest
                        if (newest != null && newest.page.chapter.chapter.id != request.page.chapter.chapter.id) {
                            requests.trySend(newest)
                        }
                    }
                }
            }
        }
    }''',
    "Keep one chapter scan alive across page selection",
)
value = once(
    value,
    '''        latestRequest = request
        // Do not wait for a full page, a pair, or an old chapter to finish.
        activeJob?.cancel()
        requests.trySend(request)''',
    '''        latestRequest = request
        // Wake an idle scanner. If one is active, its chapter pass continues to the end.
        requests.trySend(request)''',
    "Do not cancel lookahead when the user turns a page",
)
value = once(
    value,
    '''                    if (next.state is ReaderChapter.State.Loading) {
                        val state = withTimeoutOrNull(CHAPTER_LOAD_TIMEOUT_MS) {
                            next.stateFlow.first {
                                it is ReaderChapter.State.Loaded || it is ReaderChapter.State.Error
                            }
                        }
                        if (state !is ReaderChapter.State.Loaded) return@launch
                    }''',
    '''                    if (next.state is ReaderChapter.State.Loading) {
                        // Chapter metadata/page list is still being prepared: wait for its real state.
                        next.stateFlow.first {
                            it is ReaderChapter.State.Loaded || it is ReaderChapter.State.Error
                        }
                    }
                    if (next.state is ReaderChapter.State.Error) {
                        logcat(LogPriority.WARN) { "Next chapter did not load; its first page remains pending" }
                        return@launch
                    }''',
    "Wait for the next chapter instead of timing out its preload",
)
value = once(
    value,
    '''        return try {
            if (inNext && chapter.state !is ReaderChapter.State.Loaded) return null
            chapter.pages?.getOrNull(index)?.takeIf { awaitReady(it) }?.let { Target(chapter, it, index) }''',
    '''        return try {
            chapter.pages?.getOrNull(index)?.takeIf { awaitReady(it) }?.let { Target(chapter, it, index) }''',
    "Do not discard a next-chapter page merely because loading is still underway",
)
value = once(
    value,
    '''    private suspend fun awaitReady(page: ReaderPage): Boolean {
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
    }''',
    '''    private suspend fun awaitReady(page: ReaderPage): Boolean {
        if (page.status == eu.kanade.tachiyomi.source.model.Page.State.Ready) return true
        val loader = page.chapter.pageLoader ?: return false
        return coroutineScope {
            val loading = launch {
                try {
                    loader.loadPage(page)
                } catch (error: CancellationException) {
                    throw error
                } catch (error: Throwable) {
                    logcat(LogPriority.WARN, error) { "Could not load page \${page.index}; it remains incomplete" }
                }
            }
            val state = try {
                // Do not turn a slow network/image decode into a skipped page.
                page.statusFlow.first {
                    it == eu.kanade.tachiyomi.source.model.Page.State.Ready ||
                        it is eu.kanade.tachiyomi.source.model.Page.State.Error
                }
            } finally {
                loading.cancel()
            }
            state == eu.kanade.tachiyomi.source.model.Page.State.Ready
        }
    }''',
    "Wait for actual page readiness without a fixed timeout",
)
value = once(value, "        const val LOAD_TIMEOUT_MS = 20_000L\n", "", "Remove page load timeout")
value = once(value, "        const val CHAPTER_LOAD_TIMEOUT_MS = 45_000L\n", "", "Remove chapter load timeout")
write(path, value)

# The requested caps are exact: first batch 400, second 700, all later batches 700.
path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlanner.kt"
value = read(path)
value = once(value, "private val TIER_CHARS = listOf(400, 700, 1_500)",
              "private val TIER_CHARS = listOf(400, 700, 700)", "Set the exact translation batch caps")
value = once(value, "const val MAX_CHARS = 1_500", "const val MAX_CHARS = 700", "Set the hard maximum batch size")
value = once(value, "const val SLACK_CHARS = 0", "const val SLACK_CHARS = 0", "Verify no batch overflow")
write(path, value)

path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReading.kt"
value = read(path)
value = once(
    value,
    '''    /** Leading texts that already fill batch [batchNumber]; 0 while there is not yet enough text. */
    fun readyCount(texts: List<String>, batchNumber: Int, flushPartial: Boolean = false): Int {
        if (texts.isEmpty()) return 0
        val batches = TranslationBatchPlanner.plan(texts, batchNumber)
        val first = batches.firstOrNull() ?: return 0
        val firstChars = first.parts.sumOf { it.text.length }
        val dispatch = firstChars >= TranslationBatchPlanner.limitFor(batchNumber) ||
            batches.size > 1 || flushPartial
        return if (dispatch) first.parts.maxOf { it.blockIndex } + 1 else 0
    }''',
    '''    /** Do not send a streaming request until 100 useful characters are available. */
    private const val MIN_DISPATCH_CHARS = 100

    /** Leading texts ready for dispatch; a real page/chapter boundary may flush a smaller remainder. */
    fun readyCount(texts: List<String>, batchNumber: Int, flushPartial: Boolean = false): Int {
        if (texts.isEmpty()) return 0
        val first = TranslationBatchPlanner.plan(texts, batchNumber).firstOrNull() ?: return 0
        val firstChars = first.parts.sumOf { it.text.length }
        val dispatch = firstChars >= MIN_DISPATCH_CHARS || (flushPartial && firstChars > 0)
        return if (dispatch) first.parts.maxOf { it.blockIndex } + 1 else 0
    }''',
    "Enforce the 100-character streaming minimum",
)
write(path, value)

# The last OCR slice may flush a remainder; ordinary slices must obey the 100-char gate.
path = ".github/scripts/patch_shinpo_progressive_pipeline.py"
value = read(path)
value = once(
    value,
    """                    val count = ProgressiveReading.readyCount(
                        texts, early.batches, flushPartial = true,
                    )""",
    """                    val count = ProgressiveReading.readyCount(
                        texts, early.batches, flushPartial = reading.finalPage,
                    )""",
    "Only flush a partial streaming batch at a real page boundary",
)
write(path, value)

# Keep the regression suite aligned with the exact tier schedule and dispatch threshold.
path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlannerTest.kt"
value = read(path)
value = once(
    value,
    "batches.map { it.chars() } shouldBe listOf(400, 700, 1_500, 1_500, 1_500, 400)",
    "batches.map { it.chars() } shouldBe listOf(400, 700, 700, 700, 700, 700, 700, 700, 700)",
    "Test exact 400/700/700 batch progression",
)
value = once(
    value,
    "batches.map { it.chars() } shouldBe listOf(700, 1_500)",
    "batches.map { it.chars() } shouldBe listOf(700, 700, 700, 100)",
    "Continue 700-character tiers across language runs",
)
write(path, value)

path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/ProgressiveReadingTest.kt"
value = read(path)
value = once(
    value,
    """        ProgressiveReading.readyCount(listOf(text(150), text(200)), 0) shouldBe 0
        ProgressiveReading.readyCount(listOf(text(150), text(200)), 0, flushPartial = true) shouldBe 2""",
    """        ProgressiveReading.readyCount(listOf(text(150), text(200)), 0) shouldBe 2
        ProgressiveReading.readyCount(listOf(text(40), text(50)), 0) shouldBe 0
        ProgressiveReading.readyCount(listOf(text(40), text(60)), 0) shouldBe 2
        ProgressiveReading.readyCount(listOf(text(40), text(50)), 0, flushPartial = true) shouldBe 2""",
    "Test the strict 100-character gate and explicit flush",
)
write(path, value)

print("Lookahead lifetime, page readiness, batch caps, and 100-character dispatch patched.")
