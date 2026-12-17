package dev.purnell.waydroidhelper

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Shared latch + result for a single GET /clipboard fallback read. */
class ClipboardReadRequest {
    private val latch = CountDownLatch(1)
    private val lock = Any()

    @Volatile
    private var result: String = ""

    @Volatile
    var completed: Boolean = false
        private set

    fun complete(text: String) {
        synchronized(lock) {
            if (completed) return
            result = text
            completed = true
        }
        latch.countDown()
    }

    fun await(timeoutMs: Long = ClipboardReadGate.TIMEOUT_MS): Boolean {
        return latch.await(timeoutMs, TimeUnit.MILLISECONDS)
    }

    val text: String
        get() = result
}

/**
 * One in-flight [ClipboardReadRequest] at a time. Timeouts and Activity
 * destroy must [disarm] so GET /clipboard never hangs.
 */
object ClipboardReadGate {
    const val TIMEOUT_MS: Long = 1500L

    private val lock = Any()

    @Volatile
    private var pending: ClipboardReadRequest? = null

    fun arm(): ClipboardReadRequest {
        synchronized(lock) {
            pending?.complete("")
            val req = ClipboardReadRequest()
            pending = req
            return req
        }
    }

    fun current(): ClipboardReadRequest? {
        synchronized(lock) {
            return pending
        }
    }

    fun complete(req: ClipboardReadRequest, text: String) {
        synchronized(lock) {
            req.complete(text)
            if (pending === req) pending = null
        }
    }

    fun disarm(req: ClipboardReadRequest) {
        synchronized(lock) {
            if (!req.completed) req.complete("")
            if (pending === req) pending = null
        }
    }

    fun reset() {
        synchronized(lock) {
            pending?.complete("")
            pending = null
        }
    }
}
