package dev.purnell.waydroidhelper

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UiWindowsTest {
    data class FakeWindow(val type: Int, val root: String?)
    data class FakeNode(
        val id: String,
        val editable: Boolean = false,
        val focused: Boolean = false,
        val inputFocus: FakeNode? = null,
        val walkHit: FakeNode? = null,
    )

    @Test
    fun twoApplicationWindowsYieldBothRootsWithoutDuplicatingActive() {
        val left = "left-pane"
        val right = "right-pane"
        val roots = UiWindows.collectRoots(
            windows = listOf(
                FakeWindow(UiWindows.TYPE_APPLICATION, left),
                FakeWindow(UiWindows.TYPE_APPLICATION, right),
            ),
            rootInActiveWindow = right,
            typeOf = { it.type },
            rootOf = { it.root },
        )
        assertEquals(listOf(left, right), roots)
        assertEquals(1, roots.count { it == right })
    }

    @Test
    fun emptyOrNullWindowsFallBackToRootInActiveWindow() {
        val active = "active"
        assertEquals(
            listOf(active),
            UiWindows.collectRoots(
                windows = emptyList<FakeWindow>(),
                rootInActiveWindow = active,
                typeOf = { it.type },
                rootOf = { it.root },
            ),
        )
        assertEquals(
            listOf(active),
            UiWindows.collectRoots<FakeWindow, String>(
                windows = null,
                rootInActiveWindow = active,
                typeOf = { it.type },
                rootOf = { it.root },
            ),
        )
    }

    @Test
    fun nonApplicationAndNullRootsAreSkippedThenFallBack() {
        val active = "active"
        val roots = UiWindows.collectRoots(
            windows = listOf(
                FakeWindow(3, "system"),
                FakeWindow(UiWindows.TYPE_APPLICATION, null),
            ),
            rootInActiveWindow = active,
            typeOf = { it.type },
            rootOf = { it.root },
        )
        assertEquals(listOf(active), roots)
    }

    @Test
    fun emptyWindowsAndNullActiveYieldsEmpty() {
        val roots = UiWindows.collectRoots<FakeWindow, String>(
            windows = emptyList(),
            rootInActiveWindow = null,
            typeOf = { it.type },
            rootOf = { it.root },
        )
        assertTrue(roots.isEmpty())
    }

    @Test
    fun findEditableUsesFocusedNodeInOtherWindow() {
        val searchBar = FakeNode("search", editable = true, focused = true)
        val left = FakeNode("left", inputFocus = searchBar)
        val right = FakeNode("right")
        val found = UiWindows.findEditable(
            roots = listOf(right, left),
            inputFocus = { it.inputFocus },
            isEditable = { it.editable },
            isFocused = { it.focused },
            walkEditable = { it.walkHit },
        )
        assertEquals(searchBar, found)
    }

    @Test
    fun findEditableWalksWhenNoInputFocus() {
        val field = FakeNode("field", editable = true)
        val left = FakeNode("left", walkHit = field)
        val right = FakeNode("right")
        val found = UiWindows.findEditable(
            roots = listOf(right, left),
            inputFocus = { it.inputFocus },
            isEditable = { it.editable },
            isFocused = { it.focused },
            walkEditable = { it.walkHit },
        )
        assertEquals(field, found)
    }

    @Test
    fun findEditableReturnsNullWhenNothingMatches() {
        val found = UiWindows.findEditable(
            roots = listOf(FakeNode("a"), FakeNode("b")),
            inputFocus = { it.inputFocus },
            isEditable = { it.editable },
            isFocused = { it.focused },
            walkEditable = { it.walkHit },
        )
        assertNull(found)
    }
}
