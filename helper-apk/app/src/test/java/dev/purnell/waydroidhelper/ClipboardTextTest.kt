package dev.purnell.waydroidhelper

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ClipboardTextTest {
    @Test
    fun immediateReturnsNonEmptyClip() {
        assertEquals("hello", ClipboardText.immediateOrNull(1, "hello"))
    }

    @Test
    fun immediateNullWhenDeniedOrEmpty() {
        assertNull(ClipboardText.immediateOrNull(0, "hello"))
        assertNull(ClipboardText.immediateOrNull(1, ""))
        assertNull(ClipboardText.immediateOrNull(1, null))
        assertNull(ClipboardText.immediateOrNull(0, null))
    }

    @Test
    fun focusedReadAllowsEmptyClipboard() {
        assertEquals("", ClipboardText.focusedRead(0, null))
        assertEquals("", ClipboardText.focusedRead(1, ""))
        assertEquals("paste me", ClipboardText.focusedRead(1, "paste me"))
    }
}
