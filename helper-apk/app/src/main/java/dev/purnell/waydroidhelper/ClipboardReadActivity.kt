package dev.purnell.waydroidhelper

import android.app.Activity
import android.content.ClipboardManager
import android.os.Bundle

/**
 * Short-lived focused Activity so Android 10+ will allow a clipboard read.
 * Launched from [HelperService] (AccessibilityService background-activity
 * exemption) with FLAG_ACTIVITY_NEW_TASK | FLAG_ACTIVITY_NO_ANIMATION.
 */
class ClipboardReadActivity : Activity() {
    private var request: ClipboardReadRequest? = null
    private var finishedRead = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        overridePendingTransition(0, 0)
        request = ClipboardReadGate.current()
        if (request == null) {
            finish()
            overridePendingTransition(0, 0)
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus || finishedRead) return
        finishedRead = true
        val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
        val clip = cm.primaryClip
        val itemCount = clip?.itemCount ?: 0
        val first = if (clip != null && itemCount > 0) {
            clip.getItemAt(0).coerceToText(this)?.toString()
        } else {
            null
        }
        val text = ClipboardText.focusedRead(itemCount, first)
        val req = request
        if (req != null) {
            ClipboardReadGate.complete(req, text)
        }
        finish()
        overridePendingTransition(0, 0)
    }

    override fun onDestroy() {
        if (!finishedRead) {
            val req = request
            if (req != null) {
                ClipboardReadGate.disarm(req)
            }
        }
        super.onDestroy()
    }
}
