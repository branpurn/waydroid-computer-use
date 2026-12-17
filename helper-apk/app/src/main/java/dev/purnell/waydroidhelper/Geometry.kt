package dev.purnell.waydroidhelper

/** Pure geometry helpers (unit-testable without the Android SDK). */
object Geometry {
    fun center(left: Int, top: Int, right: Int, bottom: Int): Pair<Int, Int> {
        return Pair((left + right) / 2, (top + bottom) / 2)
    }

    fun isInteractive(
        clickable: Boolean,
        editable: Boolean,
        scrollable: Boolean,
        checkable: Boolean,
        longClickable: Boolean,
    ): Boolean {
        return clickable || editable || scrollable || checkable || longClickable
    }
}
