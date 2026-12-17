package dev.purnell.waydroidhelper

import android.accessibilityservice.AccessibilityService
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.graphics.Rect
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class HelperService : AccessibilityService() {
    private var server: LoopbackServer? = null

    override fun onServiceConnected() {
        super.onServiceConnected()
        val port = LoopbackServer.DEFAULT_PORT
        server = LoopbackServer(port) { method, path, query, body ->
            handle(method, path, query, body)
        }
        server?.start()
        Log.i(TAG, "accessibility connected; loopback :$port")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Tree is pulled on demand from all TYPE_APPLICATION window roots.
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        server?.stop()
        server = null
        super.onDestroy()
    }

    private fun handle(
        method: String,
        path: String,
        query: Map<String, String>,
        body: String,
    ): Pair<Int, String> {
        return when {
            method == "GET" && path == "/health" -> 200 to healthJson().toString()
            method == "GET" && path == "/ui-tree" -> {
                val interactive = query["interactive_only"]?.equals("true", ignoreCase = true) != false
                200 to uiTreeJson(interactive).toString()
            }
            method == "POST" && path == "/type" -> typeJson(body)
            method == "GET" && path == "/clipboard" -> 200 to clipboardGet().toString()
            method == "POST" && path == "/clipboard" -> clipboardSet(body)
            else -> 404 to JSONObject().put("ok", false).put("error", "not_found").toString()
        }
    }

    private fun applicationRoots(): List<AccessibilityNodeInfo> {
        return UiWindows.collectRoots(
            windows = windows,
            rootInActiveWindow = rootInActiveWindow,
            typeOf = { it.type },
            rootOf = { it.root },
        )
    }

    private fun healthJson(): JSONObject {
        val roots = applicationRoots()
        return JSONObject()
            .put("ok", true)
            .put("service", "waydroid-helper")
            .put("package", HelperService::class.java.`package`?.name ?: PACKAGE)
            .put("hasRoot", roots.isNotEmpty())
            .put("listen", "${LoopbackServer.BIND_HOST}:${LoopbackServer.DEFAULT_PORT}")
    }

    private fun uiTreeJson(interactiveOnly: Boolean): JSONObject {
        val roots = applicationRoots()
        if (roots.isEmpty()) {
            return JSONObject()
                .put("ok", false)
                .put("error", "no_root")
                .put("message", "no application window roots; is the AccessibilityService enabled?")
        }
        val nodes = JSONArray()
        val index = intArrayOf(0)
        for (root in roots) {
            walk(root, nodes, index, interactiveOnly)
        }
        return JSONObject()
            .put("ok", true)
            .put("interactive_only", interactiveOnly)
            .put("nodes", nodes)
    }

    private fun walk(
        node: AccessibilityNodeInfo,
        out: JSONArray,
        index: IntArray,
        interactiveOnly: Boolean,
    ) {
        val bounds = Rect()
        node.getBoundsInScreen(bounds)
        val clickable = node.isClickable
        val editable = node.isEditable
        val scrollable = node.isScrollable
        val checkable = node.isCheckable
        val longClickable = node.isLongClickable
        val include = !interactiveOnly || Geometry.isInteractive(
            clickable, editable, scrollable, checkable, longClickable,
        )
        if (include) {
            val (cx, cy) = Geometry.center(bounds.left, bounds.top, bounds.right, bounds.bottom)
            val obj = JSONObject()
                .put("index", index[0])
                .put("text", node.text?.toString() ?: "")
                .put("contentDesc", node.contentDescription?.toString() ?: "")
                .put("resourceId", node.viewIdResourceName ?: "")
                .put("class", node.className?.toString() ?: "")
                .put("clickable", clickable)
                .put("editable", editable)
                .put("scrollable", scrollable)
                .put("checked", node.isChecked)
                .put("bounds", JSONObject()
                    .put("left", bounds.left)
                    .put("top", bounds.top)
                    .put("right", bounds.right)
                    .put("bottom", bounds.bottom))
                .put("cx", cx)
                .put("cy", cy)
                .put("center", JSONArray().put(cx).put(cy))
            out.put(obj)
            index[0] = index[0] + 1
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            walk(child, out, index, interactiveOnly)
        }
    }

    private fun typeJson(raw: String): Pair<Int, String> {
        val parsed = try {
            if (raw.isBlank()) JSONObject() else JSONObject(raw)
        } catch (_: Exception) {
            return 400 to JSONObject().put("ok", false).put("error", "invalid_json").toString()
        }
        val text = parsed.optString("text", "")
        val clear = parsed.optBoolean("clear", false)
        val submit = parsed.optBoolean("submit", false)
        val target = findEditable()
            ?: return 400 to JSONObject()
                .put("ok", false)
                .put("error", "no_editable")
                .put("message", "No focused/editable node")
                .toString()
        val value = if (clear) {
            text
        } else {
            (target.text?.toString() ?: "") + text
        }
        val args = Bundle()
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, value)
        val ok = target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
        if (submit && android.os.Build.VERSION.SDK_INT >= 30) {
            target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        }
        return 200 to JSONObject()
            .put("ok", ok)
            .put("clear", clear)
            .put("submit", submit)
            .toString()
    }

    private fun findEditable(): AccessibilityNodeInfo? {
        return UiWindows.findEditable(
            roots = applicationRoots(),
            inputFocus = { it.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) },
            isEditable = { it.isEditable },
            isFocused = { it.isFocused },
            walkEditable = { findEditableWalk(it) },
        )
    }

    private fun findEditableWalk(node: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        if (node.isEditable) return node
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            val found = findEditableWalk(child)
            if (found != null) return found
        }
        return null
    }

    /**
     * Read the clipboard. Direct [ClipboardManager.getPrimaryClip] is tried first
     * (works when we already have focus). Android 10+ otherwise denies background
     * reads — AccessibilityService is **not** exempt — so we launch
     * [ClipboardReadActivity] using the service's background-activity-start
     * exemption and wait off the main thread (the Activity needs it to gain focus).
     */
    private fun clipboardGet(): JSONObject {
        val launch = ClipboardLaunch()
        val started = CountDownLatch(1)
        Handler(Looper.getMainLooper()).post {
            try {
                val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
                val clip = cm.primaryClip
                val itemCount = clip?.itemCount ?: 0
                val first = if (clip != null && itemCount > 0) {
                    clip.getItemAt(0).coerceToText(this@HelperService)?.toString()
                } else {
                    null
                }
                val immediate = ClipboardText.immediateOrNull(itemCount, first)
                if (immediate != null) {
                    launch.immediate = immediate
                } else {
                    val req = ClipboardReadGate.arm()
                    launch.request = req
                    val intent = Intent(this@HelperService, ClipboardReadActivity::class.java)
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
                    startActivity(intent)
                }
            } catch (e: Exception) {
                Log.w(TAG, "clipboard launch", e)
            } finally {
                started.countDown()
            }
        }
        if (!started.await(ClipboardReadGate.TIMEOUT_MS, TimeUnit.MILLISECONDS)) {
            launch.request?.let { ClipboardReadGate.disarm(it) }
            return JSONObject().put("ok", true).put("text", "")
        }
        val immediate = launch.immediate
        if (immediate != null) {
            return JSONObject().put("ok", true).put("text", immediate)
        }
        val req = launch.request ?: return JSONObject().put("ok", true).put("text", "")
        val ok = req.await(ClipboardReadGate.TIMEOUT_MS)
        if (!ok) {
            ClipboardReadGate.disarm(req)
        }
        return JSONObject().put("ok", true).put("text", req.text)
    }

    private class ClipboardLaunch {
        var immediate: String? = null
        var request: ClipboardReadRequest? = null
    }

    private fun clipboardSet(raw: String): Pair<Int, String> {
        val parsed = try {
            if (raw.isBlank()) JSONObject() else JSONObject(raw)
        } catch (_: Exception) {
            return 400 to JSONObject().put("ok", false).put("error", "invalid_json").toString()
        }
        val text = parsed.optString("text", "")
        val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("waydroid-helper", text))
        return 200 to JSONObject().put("ok", true).toString()
    }

    companion object {
        const val PACKAGE = "dev.purnell.waydroidhelper"
        private const val TAG = "WaydroidHelper"
    }
}
