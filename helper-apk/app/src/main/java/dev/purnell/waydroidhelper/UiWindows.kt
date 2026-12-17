package dev.purnell.waydroidhelper

/**
 * Multi-window accessibility helpers (unit-testable without the Android SDK).
 *
 * Activity Embedding / split-screen apps expose each pane as a TYPE_APPLICATION
 * window. Walking only [android.accessibilityservice.AccessibilityService.rootInActiveWindow]
 * misses the unfocused pane (e.g. Android 13 Settings two-pane layout).
 */
object UiWindows {
    /** [android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION] (API 21+). */
    const val TYPE_APPLICATION = 1

    /**
     * Collect roots from application windows. If [windows] is empty/null or yields
     * no TYPE_APPLICATION roots, fall back to [rootInActiveWindow]. Does not append
     * [rootInActiveWindow] when application-window roots are already present, so the
     * focused pane is not walked twice.
     */
    fun <W, N : Any> collectRoots(
        windows: List<W>?,
        rootInActiveWindow: N?,
        typeOf: (W) -> Int,
        rootOf: (W) -> N?,
    ): List<N> {
        val fromWindows = windows
            ?.mapNotNull { w ->
                if (typeOf(w) == TYPE_APPLICATION) rootOf(w) else null
            }
            ?: emptyList()
        if (fromWindows.isNotEmpty()) return fromWindows
        return listOfNotNull(rootInActiveWindow)
    }

    /**
     * Find a focused/editable node across application-window roots. Input-focus is
     * tried on every root first so a Search field in an unfocused pane is found
     * even when [rootInActiveWindow] does not contain it.
     */
    fun <N : Any> findEditable(
        roots: List<N>,
        inputFocus: (N) -> N?,
        isEditable: (N) -> Boolean,
        isFocused: (N) -> Boolean,
        walkEditable: (N) -> N?,
    ): N? {
        for (root in roots) {
            val focused = inputFocus(root)
            if (focused != null && (isEditable(focused) || isFocused(focused))) {
                return focused
            }
        }
        for (root in roots) {
            val found = walkEditable(root)
            if (found != null) return found
        }
        return null
    }
}
