package dev.purnell.waydroidhelper

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GeometryTest {
    @Test
    fun centerIsMidpoint() {
        val (cx, cy) = Geometry.center(10, 20, 110, 80)
        assertEquals(60, cx)
        assertEquals(50, cy)
    }

    @Test
    fun interactiveFlags() {
        assertTrue(Geometry.isInteractive(true, false, false, false, false))
        assertTrue(Geometry.isInteractive(false, true, false, false, false))
        assertTrue(Geometry.isInteractive(false, false, true, false, false))
        assertFalse(Geometry.isInteractive(false, false, false, false, false))
    }
}
