package com.hidcenter.phone

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

class HidAccessibilityService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())

    override fun onServiceConnected() {
        runCatching {
            super.onServiceConnected()
            instance = this
        }
    }

    override fun onDestroy() {
        runCatching { main.removeCallbacks(scanInbox) }
        if (instance === this) instance = null
        super.onDestroy()
    }

    internal val notices = WeChatNotices()
    internal val wechat by lazy { WeChatWorkflow(this) }
    private val scanInbox = Runnable {
        try {
            wechat.scanVisibleInbox()
        } catch (t: Throwable) {
            android.util.Log.w("HidA11y", "scanVisibleInbox err: ${t.message}")
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        try {
            if (event?.packageName?.toString() != "com.tencent.mm") return
            when (event.eventType) {
                AccessibilityEvent.TYPE_NOTIFICATION_STATE_CHANGED -> notices.add(event)
                AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED, AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED -> {
                    main.removeCallbacks(scanInbox)
                    main.postDelayed(scanInbox, 450)
                }
            }
        } catch (t: Throwable) {
            android.util.Log.w("HidA11y", "onAccessibilityEvent err: ${t.message}")
        }
    }

    override fun onInterrupt() = Unit

    fun focusedLength(): Int {
        val value = AtomicInteger(-1)
        val latch = CountDownLatch(1)
        main.post {
            try {
                val node = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
                value.set(node?.text?.length ?: -1)
            } finally {
                latch.countDown()
            }
        }
        latch.await(2, TimeUnit.SECONDS)
        return value.get()
    }

    fun tap(x: Double, y: Double): Boolean {
        val width = resources.displayMetrics.widthPixels.toFloat()
        val height = resources.displayMetrics.heightPixels.toFloat()
        return tapAt((x * width).toFloat(), (y * height).toFloat())
    }

    fun tapAt(x: Float, y: Float): Boolean = gesture(Path().apply { moveTo(x, y) }, 80)

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float): Boolean =
        gesture(Path().apply { moveTo(x1, y1); lineTo(x2, y2) }, 520)

    fun swipeNormalized(x1: Double, y1: Double, x2: Double, y2: Double, durationMs: Long = 380L): Boolean {
        val width = resources.displayMetrics.widthPixels.toFloat()
        val height = resources.displayMetrics.heightPixels.toFloat()
        val dur = durationMs.coerceIn(100L, 2000L)
        return gesture(
            Path().apply {
                moveTo((x1 * width).toFloat(), (y1 * height).toFloat())
                lineTo((x2 * width).toFloat(), (y2 * height).toFloat())
            },
            dur,
        )
    }

    fun pressBack(): Boolean = performGlobalAction(GLOBAL_ACTION_BACK)

    /** P9: Write text directly into the focused or visible EditText via ACTION_SET_TEXT (bypasses IME). */
    fun setTextDirect(text: String): Pair<Boolean, String> {
        val out = AtomicReference<Pair<Boolean, String>>(false to "未找到可输入文本框")
        val latch = CountDownLatch(1)
        main.post {
            try {
                val activeRoot = runCatching { rootInActiveWindow }.getOrNull()
                var target = runCatching { activeRoot?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) }.getOrNull()
                if (target == null || !target.isEditable) {
                    val roots = ArrayList<AccessibilityNodeInfo>()
                    if (activeRoot != null) roots.add(activeRoot)
                    runCatching {
                        windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION }
                            .mapNotNull { it.root }
                            .forEach { r -> if (roots.none { it == r }) roots.add(r) }
                    }
                    val stack = ArrayDeque<AccessibilityNodeInfo>()
                    roots.forEach { stack.addLast(it) }
                    var visited = 0
                    while (stack.isNotEmpty() && visited < 1200) {
                        val n = stack.removeLast()
                        visited++
                        val editable = runCatching { n.isEditable && n.isVisibleToUser }.getOrDefault(false)
                        if (editable) {
                            target = n
                            break
                        }
                        val cnt = runCatching { n.childCount }.getOrDefault(0).coerceIn(0, 150)
                        for (i in 0 until cnt) {
                            runCatching { n.getChild(i) }.getOrNull()?.let { stack.addLast(it) }
                        }
                    }
                }
                val node = target
                if (node == null) {
                    out.set(false to "未找到可输入文本框")
                } else {
                    runCatching { node.performAction(AccessibilityNodeInfo.ACTION_FOCUS) }
                    val args = android.os.Bundle().apply {
                        putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
                    }
                    val ok = runCatching { node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args) }.getOrDefault(false)
                    out.set(if (ok) true to "已无障碍写入 ${text.length} 字" else false to "ACTION_SET_TEXT 被拒绝")
                }
            } catch (e: Exception) {
                out.set(false to (e.message ?: "无障碍写入失败"))
            } finally {
                latch.countDown()
            }
        }
        latch.await(3, TimeUnit.SECONDS)
        return out.get()
    }

    /** P2: Recursively find all visible nodes whose text or contentDescription contains keyword. */
    fun listByText(keyword: String): List<AccessibilityNodeInfo> {
        val want = keyword.trim()
        if (want.isEmpty()) return emptyList()
        val roots = ArrayList<AccessibilityNodeInfo>()
        runCatching { rootInActiveWindow?.let { roots.add(it) } }
        runCatching {
            windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION }
                .mapNotNull { it.root }
                .forEach { r -> if (roots.none { it == r }) roots.add(r) }
        }
        val hits = ArrayList<Triple<AccessibilityNodeInfo, Int, Int>>()
        val stack = ArrayDeque<AccessibilityNodeInfo>()
        roots.forEach { stack.addLast(it) }
        var visited = 0
        while (stack.isNotEmpty() && visited < 2000) {
            val node = stack.removeLast()
            visited++
            runCatching {
                if (node.isVisibleToUser) {
                    val t = node.text?.toString()?.trim().orEmpty()
                    val d = node.contentDescription?.toString()?.trim().orEmpty()
                    if ((t.isNotEmpty() && t.contains(want, ignoreCase = true)) ||
                        (d.isNotEmpty() && d.contains(want, ignoreCase = true))
                    ) {
                        val b = Rect()
                        node.getBoundsInScreen(b)
                        hits.add(Triple(node, b.top, b.left))
                    }
                }
                val count = node.childCount.coerceIn(0, 200)
                for (i in 0 until count) {
                    node.getChild(i)?.let { stack.addLast(it) }
                }
            }
        }
        return hits.sortedWith(compareBy<Triple<AccessibilityNodeInfo, Int, Int>> { it.second }.thenBy { it.third })
            .map { it.first }
    }

    /**
     * P1: Node-level click by text (works inside WeChat X5 WebView where coordinate injection is dropped).
     * 1. Finds visible nodes matching keyword
     * 2. Tries performAction(ACTION_CLICK) on node / clickable parent first
     * 3. Falls back to gesture tapAt(centerX, centerY) if keyword is still on screen
     * 4. Re-reads screen after each click and returns true only when keyword disappears.
     */
    fun clickByText(keyword: String, timeoutMs: Long = 3000L): Boolean {
        val deadline = SystemClock.elapsedRealtime() + timeoutMs.coerceAtLeast(500L)
        var attempt = 0
        while (SystemClock.elapsedRealtime() < deadline) {
            val matches = listByText(keyword)
            if (matches.isEmpty()) {
                if (attempt > 0) return true
                SystemClock.sleep(180)
                continue
            }
            attempt++
            val target = matches.lastOrNull { it.isClickable } ?: matches.last()
            var clickableNode: AccessibilityNodeInfo? = target
            var hops = 0
            while (clickableNode != null && !clickableNode.isClickable && hops < 4) {
                clickableNode = clickableNode.parent
                hops++
            }
            val clickTarget = clickableNode ?: target
            clickTarget.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            if (clickTarget != target) {
                target.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
            SystemClock.sleep(450)
            if (listByText(keyword).isEmpty()) return true

            val box = Rect()
            target.getBoundsInScreen(box)
            if (!box.isEmpty) {
                tapAt(box.exactCenterX(), box.exactCenterY())
                SystemClock.sleep(450)
                if (listByText(keyword).isEmpty()) return true
            }
            SystemClock.sleep(200)
        }
        return listByText(keyword).isEmpty()
    }

    private fun gesture(path: Path, duration: Long): Boolean {
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, duration))
            .build()
        val latch = CountDownLatch(1)
        val ok = AtomicReference(false)
        val sent = dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                ok.set(true)
                latch.countDown()
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                ok.set(false)
                latch.countDown()
            }
        }, null)
        if (!sent) return false
        latch.await(3, TimeUnit.SECONDS)
        return ok.get()
    }

    fun screenshot(): ByteArray? {
        val latch = CountDownLatch(1)
        val out = AtomicReference<ByteArray?>(null)
        val started = runCatching {
            takeScreenshot(Display.DEFAULT_DISPLAY, mainExecutor, object : TakeScreenshotCallback {
                override fun onSuccess(screenshot: ScreenshotResult) {
                    val buffer = screenshot.hardwareBuffer
                    try {
                        val hardware = Bitmap.wrapHardwareBuffer(buffer, screenshot.colorSpace)
                        try {
                            val soft = hardware?.copy(Bitmap.Config.ARGB_8888, false)
                            try {
                                out.set(soft?.let(::jpeg))
                            } finally {
                                soft?.recycle()
                            }
                        } finally {
                            hardware?.recycle()
                        }
                    } catch (_: Throwable) {
                        out.set(null)
                    } finally {
                        runCatching { buffer.close() }
                        latch.countDown()
                    }
                }

                override fun onFailure(errorCode: Int) {
                    latch.countDown()
                }
            })
            true
        }.getOrDefault(false)
        if (!started) return null
        latch.await(8, TimeUnit.SECONDS)
        return out.get()
    }

    private fun jpeg(bitmap: Bitmap): ByteArray {
        var quality = 85
        var bytes: ByteArray
        do {
            val stream = ByteArrayOutputStream()
            bitmap.compress(Bitmap.CompressFormat.JPEG, quality, stream)
            bytes = stream.toByteArray()
            quality -= 15
        } while (bytes.size > 7_500_000 && quality >= 40)
        return bytes
    }

    fun launchApp(pkg: String): Boolean {
        val launch = packageManager.getLaunchIntentForPackage(pkg) ?: return false
        launch.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
        return runCatching {
            startActivity(launch)
            true
        }.getOrDefault(false)
    }

    data class TreeDumpResult(
        val xml: String,
        val bytes: Int,
        val nodeCount: Int,
        val rootPackage: String,
        val hits: List<String>,
        val savedPath: String,
    )

    fun dumpUiTreeXml(fileName: String, maxNodes: Int = 2500): TreeDumpResult {
        // P2: Always prioritize rootInActiveWindow() first; only fall back to windows traversal if null or empty.
        var root = runCatching { rootInActiveWindow }.getOrNull()
        val activeChildren = runCatching { root?.childCount ?: 0 }.getOrDefault(0)
        if (root == null || activeChildren <= 0) {
            val fallback = runCatching {
                windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION }
                    .mapNotNull { it.root }
                    .maxByOrNull { runCatching { it.childCount }.getOrDefault(0) }
            }.getOrNull()
            if (fallback != null && (root == null || runCatching { fallback.childCount }.getOrDefault(0) > activeChildren)) {
                root = fallback
            }
        }
        val sb = StringBuilder(16384)
        val rootPkg = root?.packageName?.toString().orEmpty()
        var count = 0
        val probeKeywords = listOf("发布", "相册", "搜索", "评论", "首页", "消息", "我", "发作品", "下一步", "发送")
        val hitSet = LinkedHashSet<String>()

        fun escXml(s: String?): String {
            if (s.isNullOrEmpty()) return ""
            val out = StringBuilder(s.length + 8)
            for (ch in s) {
                when (ch) {
                    '&' -> out.append("&amp;")
                    '<' -> out.append("&lt;")
                    '>' -> out.append("&gt;")
                    '"' -> out.append("&quot;")
                    '\'' -> out.append("&apos;")
                    else -> if (ch.code >= 0x20 || ch == '\n' || ch == '\r' || ch == '\t') out.append(ch)
                }
            }
            return out.toString()
        }

        fun walk(node: AccessibilityNodeInfo?, index: Int, depth: Int) {
            if (node == null || count >= maxNodes || depth > 48) return
            count++
            val r = Rect()
            runCatching { node.getBoundsInScreen(r) }
            val txt = runCatching { node.text?.toString() }.getOrNull().orEmpty()
            val desc = runCatching { node.contentDescription?.toString() }.getOrNull().orEmpty()
            val combined = "$txt $desc"
            for (kw in probeKeywords) {
                if (combined.contains(kw)) hitSet.add(kw)
            }
            val cls = runCatching { node.className?.toString() }.getOrNull().orEmpty()
            val pkg = runCatching { node.packageName?.toString() }.getOrNull().orEmpty()
            val resId = runCatching { node.viewIdResourceName }.getOrNull().orEmpty()
            val clickable = runCatching { node.isClickable }.getOrDefault(false)
            val enabled = runCatching { node.isEnabled }.getOrDefault(false)
            val visible = runCatching { node.isVisibleToUser }.getOrDefault(false)
            val editable = runCatching { node.isEditable }.getOrDefault(false)
            sb.append("<node index=\"").append(index)
                .append("\" text=\"").append(escXml(txt))
                .append("\" resource-id=\"").append(escXml(resId))
                .append("\" class=\"").append(escXml(cls))
                .append("\" package=\"").append(escXml(pkg))
                .append("\" content-desc=\"").append(escXml(desc))
                .append("\" clickable=\"").append(clickable)
                .append("\" enabled=\"").append(enabled)
                .append("\" editable=\"").append(editable)
                .append("\" visible-to-user=\"").append(visible)
                .append("\" bounds=\"[").append(r.left).append(',').append(r.top)
                .append("][").append(r.right).append(',').append(r.bottom).append("]\"")
            val childCount = runCatching { node.childCount }.getOrDefault(0).coerceAtMost(200)
            if (childCount <= 0) {
                sb.append("/>\n")
                return
            }
            sb.append(">\n")
            for (i in 0 until childCount) {
                if (count >= maxNodes) break
                val child = runCatching { node.getChild(i) }.getOrNull() ?: continue
                walk(child, i, depth + 1)
            }
            sb.append("</node>\n")
        }

        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n")
        sb.append("<hierarchy rotation=\"0\" package=\"").append(escXml(rootPkg)).append("\">\n")
        walk(root, 0, 0)
        sb.append("</hierarchy>\n")
        val xml = sb.toString()
        val xmlBytes = xml.toByteArray(Charsets.UTF_8)
        val savedPath = saveXmlFile(fileName, xmlBytes)
        return TreeDumpResult(
            xml = xml,
            bytes = xmlBytes.size,
            nodeCount = count,
            rootPackage = rootPkg,
            hits = hitSet.toList(),
            savedPath = savedPath,
        )
    }

    private fun saveXmlFile(fileName: String, bytes: ByteArray): String {
        val safeName = fileName.replace(Regex("[^a-zA-Z0-9._-]"), "_")
        val primaryDir = java.io.File("/sdcard/hid")
        val primary = runCatching {
            if (!primaryDir.exists()) primaryDir.mkdirs()
            val f = java.io.File(primaryDir, safeName)
            f.writeBytes(bytes)
            f.absolutePath
        }.getOrNull()
        if (primary != null) return primary

        val fallbackDir = java.io.File(getExternalFilesDir(null) ?: filesDir, "hid")
        return runCatching {
            if (!fallbackDir.exists()) fallbackDir.mkdirs()
            val f = java.io.File(fallbackDir, safeName)
            f.writeBytes(bytes)
            f.absolutePath
        }.getOrDefault("(write_failed)")
    }

    companion object {
        @Volatile
        var instance: HidAccessibilityService? = null
    }
}
