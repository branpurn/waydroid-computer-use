package dev.purnell.waydroidhelper

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class ClipboardReadRequestTest {
    @After
    fun tearDown() {
        ClipboardReadGate.reset()
    }

    @Test
    fun timeoutIsBounded() {
        assertEquals(1500L, ClipboardReadGate.TIMEOUT_MS)
    }

    @Test
    fun completeThenAwait() {
        val req = ClipboardReadRequest()
        req.complete("copied")
        assertTrue(req.await(20))
        assertEquals("copied", req.text)
        req.complete("ignored")
        assertEquals("copied", req.text)
    }

    @Test
    fun awaitTimesOutWhenNotCompleted() {
        val req = ClipboardReadRequest()
        assertFalse(req.await(20))
        assertFalse(req.completed)
        assertEquals("", req.text)
    }

    @Test
    fun disarmOnTimeoutClearsHolder() {
        val req = ClipboardReadGate.arm()
        assertSame(req, ClipboardReadGate.current())
        assertFalse(req.await(10))
        ClipboardReadGate.disarm(req)
        assertTrue(req.completed)
        assertEquals("", req.text)
        assertNull(ClipboardReadGate.current())
    }

    @Test
    fun completeWinsOverLaterDisarm() {
        val req = ClipboardReadGate.arm()
        ClipboardReadGate.complete(req, "copied")
        ClipboardReadGate.disarm(req)
        assertEquals("copied", req.text)
        assertNull(ClipboardReadGate.current())
    }

    @Test
    fun armAbandonsPreviousRequest() {
        val first = ClipboardReadGate.arm()
        val second = ClipboardReadGate.arm()
        assertTrue(first.completed)
        assertEquals("", first.text)
        assertSame(second, ClipboardReadGate.current())
        ClipboardReadGate.disarm(second)
    }

    @Test
    fun emptyStringIsValidFocusedResult() {
        val req = ClipboardReadGate.arm()
        ClipboardReadGate.complete(req, "")
        assertTrue(req.await(20))
        assertEquals("", req.text)
        assertTrue(req.completed)
    }
}
