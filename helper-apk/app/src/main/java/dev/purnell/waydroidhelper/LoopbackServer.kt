package dev.purnell.waydroidhelper

import android.os.Handler
import android.os.Looper
import android.util.Log
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.nio.charset.StandardCharsets
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.Executors

/**
 * Minimal HTTP/1.1 server bound to 127.0.0.1 only.
 * Host access is via `adb forward tcp:<host> tcp:<remote>`.
 */
class LoopbackServer(
    private val port: Int,
    private val handler: RequestHandler,
) {
    fun interface RequestHandler {
        fun handle(method: String, path: String, query: Map<String, String>, body: String): Pair<Int, String>
    }

    private val running = AtomicBoolean(false)
    private var server: ServerSocket? = null
    private val pool = Executors.newCachedThreadPool()
    private val main = Handler(Looper.getMainLooper())

    fun start() {
        if (!running.compareAndSet(false, true)) return
        pool.execute {
            try {
                val sock = ServerSocket(port, 8, InetAddress.getByName(BIND_HOST))
                server = sock
                Log.i(TAG, "listening on $BIND_HOST:$port")
                while (running.get()) {
                    val client = try {
                        sock.accept()
                    } catch (_: SocketException) {
                        break
                    }
                    pool.execute { serve(client) }
                }
            } catch (e: Exception) {
                Log.e(TAG, "server failed", e)
            }
        }
    }

    fun stop() {
        running.set(false)
        try {
            server?.close()
        } catch (_: Exception) {
        }
        server = null
    }

    private fun serve(socket: Socket) {
        socket.soTimeout = 8_000
        try {
            val input = BufferedInputStream(socket.getInputStream())
            val output = BufferedOutputStream(socket.getOutputStream())
            val headerBytes = readUntilHeaders(input) ?: return
            val headerText = String(headerBytes, StandardCharsets.ISO_8859_1)
            val lines = headerText.split("\r\n")
            if (lines.isEmpty()) return
            val requestLine = lines[0].split(" ")
            if (requestLine.size < 2) {
                write(output, 400, """{"ok":false,"error":"bad_request"}""")
                return
            }
            val method = requestLine[0].uppercase()
            val rawPath = requestLine[1]
            val qIndex = rawPath.indexOf('?')
            val path = if (qIndex >= 0) rawPath.substring(0, qIndex) else rawPath
            val query = parseQuery(if (qIndex >= 0) rawPath.substring(qIndex + 1) else "")
            var contentLength = 0
            for (line in lines.drop(1)) {
                val idx = line.indexOf(':')
                if (idx < 0) continue
                val name = line.substring(0, idx).trim().lowercase()
                val value = line.substring(idx + 1).trim()
                if (name == "content-length") {
                    contentLength = value.toIntOrNull() ?: 0
                }
            }
            val body = if (contentLength > 0) {
                val buf = ByteArray(contentLength)
                var off = 0
                while (off < contentLength) {
                    val n = input.read(buf, off, contentLength - off)
                    if (n < 0) break
                    off += n
                }
                String(buf, 0, off, StandardCharsets.UTF_8)
            } else {
                ""
            }

            // GET /clipboard may wait on a focused Activity; that needs the main
            // thread, so invoke the handler on this HTTP worker instead of waitOnMain.
            val result = if (method == "GET" && path == "/clipboard") {
                invokeHandler(method, path, query, body)
            } else {
                waitOnMain(method, path, query, body)
            }
            write(output, result.first, result.second)
        } catch (e: Exception) {
            Log.w(TAG, "client error: ${e.message}")
        } finally {
            try {
                socket.close()
            } catch (_: Exception) {
            }
        }
    }

    private fun invokeHandler(
        method: String,
        path: String,
        query: Map<String, String>,
        body: String,
    ): Pair<Int, String> {
        return try {
            handler.handle(method, path, query, body)
        } catch (e: Exception) {
            Log.e(TAG, "handler", e)
            500 to JSONObject()
                .put("ok", false)
                .put("error", "handler")
                .put("detail", e.message ?: "error")
                .toString()
        }
    }

    private fun waitOnMain(
        method: String,
        path: String,
        query: Map<String, String>,
        body: String,
    ): Pair<Int, String> {
        val lock = Object()
        var result: Pair<Int, String>? = null
        main.post {
            result = invokeHandler(method, path, query, body)
            synchronized(lock) { lock.notifyAll() }
        }
        synchronized(lock) {
            val deadline = System.currentTimeMillis() + 6_000
            while (result == null && System.currentTimeMillis() < deadline) {
                val remain = deadline - System.currentTimeMillis()
                if (remain > 0) lock.wait(remain)
            }
        }
        return result ?: (504 to """{"ok":false,"error":"timeout"}""")
    }

    companion object {
        const val BIND_HOST = "127.0.0.1"
        const val DEFAULT_PORT = 8768
        private const val TAG = "WaydroidHelper"

        private fun parseQuery(raw: String): Map<String, String> {
            if (raw.isEmpty()) return emptyMap()
            val out = linkedMapOf<String, String>()
            for (part in raw.split("&")) {
                if (part.isEmpty()) continue
                val eq = part.indexOf('=')
                if (eq < 0) {
                    out[java.net.URLDecoder.decode(part, "UTF-8")] = ""
                } else {
                    val k = java.net.URLDecoder.decode(part.substring(0, eq), "UTF-8")
                    val v = java.net.URLDecoder.decode(part.substring(eq + 1), "UTF-8")
                    out[k] = v
                }
            }
            return out
        }

        private fun readUntilHeaders(input: BufferedInputStream): ByteArray? {
            val buf = ByteArrayOutputStream()
            val window = ByteArray(4)
            var filled = 0
            while (true) {
                val b = input.read()
                if (b < 0) return if (buf.size() == 0) null else buf.toByteArray()
                buf.write(b)
                if (filled < 4) {
                    window[filled] = b.toByte()
                    filled++
                } else {
                    window[0] = window[1]
                    window[1] = window[2]
                    window[2] = window[3]
                    window[3] = b.toByte()
                }
                if (filled == 4 &&
                    window[0] == '\r'.code.toByte() &&
                    window[1] == '\n'.code.toByte() &&
                    window[2] == '\r'.code.toByte() &&
                    window[3] == '\n'.code.toByte()
                ) {
                    return buf.toByteArray()
                }
                if (buf.size() > 64_000) return buf.toByteArray()
            }
        }

        private fun write(output: BufferedOutputStream, status: Int, json: String) {
            val payload = json.toByteArray(StandardCharsets.UTF_8)
            val reason = when (status) {
                200 -> "OK"
                400 -> "Bad Request"
                404 -> "Not Found"
                500 -> "Internal Server Error"
                504 -> "Gateway Timeout"
                else -> "OK"
            }
            val header = buildString {
                append("HTTP/1.1 $status $reason\r\n")
                append("Content-Type: application/json; charset=utf-8\r\n")
                append("Content-Length: ${payload.size}\r\n")
                append("Connection: close\r\n")
                append("\r\n")
            }.toByteArray(StandardCharsets.US_ASCII)
            output.write(header)
            output.write(payload)
            output.flush()
        }
    }
}
