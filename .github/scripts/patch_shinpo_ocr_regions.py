#!/usr/bin/env python3
"""Apply OCR region accuracy changes to a pinned Shinpo tree.

This patch intentionally does not touch translation batching, page translation
order, background cleaning/inpainting, or model/runtime configuration.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: patch_shinpo_ocr_regions.py <shinpo-source-root>")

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


def sha256(relative: str) -> str:
    return hashlib.sha256((root / relative).read_bytes()).hexdigest()


protected = {
    "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlanner.kt": sha256(
        "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlanner.kt"
    ),
    "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CleanBackground.kt": sha256(
        "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/CleanBackground.kt"
    ),
}

batch_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/TranslationBatchPlanner.kt"
batch_source = read(batch_path)
expected_tiers = "private val TIER_CHARS = listOf(400, 700, 1_500)"
if expected_tiers not in batch_source:
    raise SystemExit("The pinned source does not match the expected reference batch-planner baseline.")

# 1) Add one tested scaling function to RegionPlanner. Geometry/grouping constants
#    and the existing bubble/line clustering algorithm remain unchanged.
planner_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlanner.kt"
planner = read(planner_path)
if "fun scaleFactor(" not in planner:
    planner = replace_once(
        planner,
        "import kotlin.math.min\n",
        "import kotlin.math.min\nimport kotlin.math.sqrt\n",
        "RegionPlanner sqrt import",
    )
    marker = "    /** Lines whose gap is within this many line heights belong to the same region. */\n"
    method = """    /**
     * Chooses the largest useful crop scale without exceeding the device's per-region pixel budget.
     *
     * targetMaxSide is a soft detail ceiling; maxEnlarge prevents extreme upscaling of tiny crops.
     * The memory budget remains the hard limit on the output OCR bitmap.
     */
    fun scaleFactor(
        width: Int,
        height: Int,
        pixelBudget: Long,
        targetMaxSide: Float = 5000f,
        maxEnlarge: Float = 3f,
    ): Float {
        require(width > 0 && height > 0 && pixelBudget > 0L)
        require(targetMaxSide > 0f && maxEnlarge > 0f)

        val area = width.toLong() * height.toLong()
        // Leave a small rounding margin because the caller rounds scaled bitmap dimensions to integers.
        val desiredScale = min(targetMaxSide / max(width, height).toFloat(), maxEnlarge)
        val budgetScale = sqrt(pixelBudget.toDouble() / area).toFloat()
        // Apply a rounding margin only when the memory budget is the active constraint.
        val safeBudgetScale = if (budgetScale <= desiredScale) budgetScale * 0.999f else budgetScale
        return min(desiredScale, safeBudgetScale).coerceAtLeast(0.05f)
    }

"""
    planner = replace_once(planner, marker, method + marker, "RegionPlanner scaleFactor insertion")
    write(planner_path, planner)

# 2) Change only the OCR crop-scale calculation in PageTranslationService.
#    Strip height/overlap, region count, reading levels, translation batches,
#    image cleanup, and render/erase code are not altered.
service_path = "app/src/main/java/eu/kanade/tachiyomi/ui/reader/translate/PageTranslationService.kt"
service = read(service_path)
old_scale = """            val longest = max(region.width(), region.height()).toFloat()
            // Small lettering is enlarged up to 3x, never past the pixel budget of one region.
            val budget = kotlin.math.sqrt(maxOcrRegionPixels.toDouble() / (region.width().toLong() * region.height())).toFloat()
            val factor = min(min(REGION_TARGET_SIDE / longest, REGION_MAX_ENLARGE), budget).coerceAtLeast(0.05f)
"""
new_scale = """            // Preserve small lettering detail; resize only when the region or device budget requires it.
            val factor = RegionPlanner.scaleFactor(
                region.width(),
                region.height(),
                maxOcrRegionPixels,
                REGION_TARGET_SIDE,
                REGION_MAX_ENLARGE,
            )
"""
service = replace_once(service, old_scale, new_scale, "PageTranslationService OCR region scale")
service = replace_once(
    service,
    "private const val REGION_TARGET_SIDE = 900f",
    "private const val REGION_TARGET_SIDE = 5000f",
    "PageTranslationService region target side",
)
for unchanged in (
    "private const val STRIP_HEIGHT = 1500",
    "private const val STRIP_OVERLAP = 200",
    "private const val MAX_READ_REGIONS = 90",
    "private const val REGION_MAX_ENLARGE = 3f",
):
    if unchanged not in service:
        raise SystemExit(f"Expected existing OCR behavior was not found: {unchanged}")
write(service_path, service)

# 3) Add focused regression tests. Existing RegionPlanner grouping tests stay intact.
test_path = "app/src/test/java/eu/kanade/tachiyomi/ui/reader/translate/RegionPlannerTest.kt"
tests = read(test_path)
if "import kotlin.math.roundToInt" not in tests:
    tests = replace_once(tests, "import io.kotest.matchers.shouldBe\n", "import io.kotest.matchers.shouldBe\nimport kotlin.math.roundToInt\n", "RegionPlanner roundToInt test import")
test_block = """
    @Test
    fun reference691By1536MangaPageCanUseAvailableHighResolutionBudget() {
        val factor = RegionPlanner.scaleFactor(691, 1536, 2_000_000L)
        (factor > 1f) shouldBe true
        (691.0 * factor * 1536.0 * factor <= 2_000_000.0) shouldBe true
        ((691f * factor).roundToInt().toLong() * (1536f * factor).roundToInt() <= 2_000_000L) shouldBe true
    }

    @Test
    fun tall800By1700RegionIsEnlargedWithoutExceedingTwoMillionPixels() {
        val factor = RegionPlanner.scaleFactor(800, 1700, 2_000_000L)
        (factor > 1f) shouldBe true
        (800.0 * factor * 1700.0 * factor <= 2_000_000.0) shouldBe true
        ((800f * factor).roundToInt().toLong() * (1700f * factor).roundToInt() <= 2_000_000L) shouldBe true
    }

    @Test
    fun region800By5000IsReducedOnlyAsMuchAsTheTwoMillionPixelBudgetRequires() {
        val factor = RegionPlanner.scaleFactor(800, 5000, 2_000_000L)
        (factor < 1f) shouldBe true
        (800.0 * factor * 5000.0 * factor <= 2_000_000.0) shouldBe true
        ((800f * factor).roundToInt().toLong() * (5000f * factor).roundToInt() <= 2_000_000L) shouldBe true
    }

    @Test
    fun lowMemoryRegionRemainsWithinSevenHundredThousandPixels() {
        val factor = RegionPlanner.scaleFactor(800, 1700, 700_000L)
        (factor < 1f) shouldBe true
        (800.0 * factor * 1700.0 * factor <= 700_000.0) shouldBe true
        ((800f * factor).roundToInt().toLong() * (1700f * factor).roundToInt() <= 700_000L) shouldBe true
    }

    @Test
    fun smallCropEnlargementRemainsCappedAtThreeTimes() {
        RegionPlanner.scaleFactor(100, 100, 2_000_000L) shouldBe 3f
    }
"""
if "reference691By1536MangaPageCanUseAvailableHighResolutionBudget" not in tests:
    closing = "\n}\n// KMK <--"
    tests = replace_once(tests, closing, "\n" + test_block + closing, "RegionPlanner test insertion")
    write(test_path, tests)

# 4) Verify that the batch tiers and background-cleaning source files are byte-for-byte untouched.
for relative, before in protected.items():
    after = sha256(relative)
    if after != before:
        raise SystemExit(f"Protected file was modified unexpectedly: {relative}")
    print(f"UNCHANGED sha256 {relative} {after}")

if expected_tiers not in read(batch_path):
    raise SystemExit("Translation batch tiers changed unexpectedly.")

print("OCR region accuracy patch applied.")
print("Updated files: RegionPlanner.kt, PageTranslationService.kt, RegionPlannerTest.kt")
print("Reference batch-planner baseline verified; the progressive stage applies the 400/700 bubble-context caps next.")
print("Preserved OCR strip dimensions, background cleaning/inpainting, and rendering pipeline.")
