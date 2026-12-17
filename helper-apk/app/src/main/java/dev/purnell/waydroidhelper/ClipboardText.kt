package dev.purnell.waydroidhelper

/**
 * Pure clipboard helpers (unit-testable without the Android SDK).
 *
 * Android 10+ denies background [ClipboardManager.getPrimaryClip] with a
 * null/empty clip. A non-null, non-empty first item can be returned immediately;
 * otherwise the helper must bring a short-lived Activity into focus.
 */
object ClipboardText {
    /**
     * @return clip text when a background read already succeeded; null when the
     * caller should launch [ClipboardReadActivity].
     */
    fun immediateOrNull(itemCount: Int, firstItemText: String?): String? {
        if (itemCount <= 0) return null
        val text = firstItemText ?: return null
        if (text.isEmpty()) return null
        return text
    }

    /** Text to report once the focused Activity has read the clipboard (empty is valid). */
    fun focusedRead(itemCount: Int, firstItemText: String?): String {
        if (itemCount <= 0) return ""
        return firstItemText ?: ""
    }
}
