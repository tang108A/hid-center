package com.hidcenter.phone

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ContentValues
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.provider.MediaStore
import android.util.Base64
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

class WorkerService : Service() {
    private val pool = Executors.newSingleThreadExecutor()
    private val alive = AtomicBoolean(true)
    private val started = AtomicBoolean(false)

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val action = intent?.action
        if (action == ACTION_PASTE || action == ACTION_PASTE_SEND) {
            requestPaste(action == ACTION_PASTE_SEND)
            if (started.get()) return START_STICKY
        }
        Prefs(this).running = true
        val notice = notification()
        val fgsStarted = runCatching {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(1, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(1, notice)
            }
        }
        if (fgsStarted.isFailure) {
            val exc = fgsStarted.exceptionOrNull()
            android.util.Log.e("HidDiag", "startForeground failed: ${exc?.javaClass?.simpleName}: ${exc?.message}")
            Prefs(this).apply {
                running = false
                lastError = "前台服务启动受限：${exc?.message ?: exc?.javaClass?.simpleName}"
            }
            stopSelf()
            return START_NOT_STICKY
        }
        if (!started.compareAndSet(false, true)) return START_STICKY
        pool.execute { loop() }
        return START_STICKY
    }

    override fun onDestroy() {
        alive.set(false)
        Prefs(this).running = false
        runCatching { pool.shutdownNow() }
        super.onDestroy()
    }

    private val wechatResults = LinkedHashMap<Triple<String, Long, String>, Pair<Boolean, String>>()
    private val inboxFailCounts = LinkedHashMap<String, Int>()
    private val requestingPaste = AtomicBoolean(false)

    private fun appVersionInfo(): Pair<String, Int> {
        return runCatching {
            val info = packageManager.getPackageInfo(packageName, 0)
            val code = if (Build.VERSION.SDK_INT >= 28) info.longVersionCode.toInt() else @Suppress("DEPRECATION") info.versionCode
            (info.versionName ?: "1.6.9") to code
        }.getOrDefault("1.6.9" to 45)
    }

    private fun recordCommandOutcome(prefs: Prefs, ok: Boolean, detail: String) {
        if (ok) {
            if (prefs.consecutiveFailures != 0) prefs.consecutiveFailures = 0
            if (prefs.pauseReason.isNotBlank()) prefs.pauseReason = ""
            if (prefs.pauseUntilMs != 0L) prefs.pauseUntilMs = 0L
            return
        }
        val count = prefs.consecutiveFailures + 1
        prefs.consecutiveFailures = count
        if (count >= MAX_CONSECUTIVE_FAILURES) {
            val multiplier = (count - MAX_CONSECUTIVE_FAILURES + 1).coerceIn(1, 3)
            val cooldownMs = PAUSE_COOLDOWN_MS * multiplier
            val cooldownSec = cooldownMs / 1000L
            val reason = "连续失败 $count 次，冷却 ${cooldownSec}s 后自动恢复：${detail.take(120)}"
            prefs.pauseReason = reason
            prefs.pauseUntilMs = System.currentTimeMillis() + cooldownMs
            prefs.lastError = reason
            runCatching {
                getSystemService(NotificationManager::class.java)?.notify(1, notification("报警：$reason"))
            }
        }
    }

    private fun loop() {
        var lastBeat = 0L
        var lastCommand = 0L
        var server = ""
        var connection: PhoneApi? = null
        val (verName, verCode) = appVersionInfo()
        while (alive.get()) {
            val prefs = Prefs(this)
            try {
                if (prefs.baseUrl.isBlank() || prefs.token.isBlank()) {
                    prefs.lastError = "先填写中控地址和手机令牌"
                } else {
                    if (prefs.baseUrl != server) {
                        server = prefs.baseUrl
                        connection = PhoneApi(server)
                    }
                    val api = checkNotNull(connection)
                    val now = System.currentTimeMillis()
                    if (prefs.pauseReason.isNotBlank()) {
                        val until = prefs.pauseUntilMs
                        // Auto-resume once timed cooldown expires (also clears legacy 1.6.5 permanent pause where until == 0).
                        if (until == 0L || now >= until) {
                            android.util.Log.i("HidDiag", "v=$verName auto_resume_after_cooldown prev_failures=${prefs.consecutiveFailures}")
                            prefs.pauseReason = ""
                            prefs.pauseUntilMs = 0L
                            prefs.consecutiveFailures = 0
                            runCatching {
                                getSystemService(NotificationManager::class.java)?.notify(1, notification("冷却结束，已自动恢复轮询"))
                            }
                        }
                    }
                    val isPaused = prefs.pauseReason.isNotBlank()
                    if (now - lastBeat > 15_000) {
                        api.heartbeat(
                            token = prefs.token,
                            appVersion = verName,
                            appVersionCode = verCode,
                            consecutiveFailures = prefs.consecutiveFailures,
                            paused = isPaused,
                            pauseReason = prefs.pauseReason,
                        )
                        lastBeat = now
                    }
                    if (!isPaused) {
                        HidAccessibilityService.instance?.let { svc ->
                            runCatching { svc.wechat.scanVisibleInbox() }
                            val notices = svc.notices
                            for (step in 0 until 8) {
                                val incoming = notices.peek() ?: break
                                val uploaded = runCatching {
                                    api.inbox(prefs.token, incoming)
                                    notices.delivered(incoming.id)
                                    inboxFailCounts.remove(incoming.id)
                                    prefs.lastAction = "已上报微信来信"
                                }
                                if (uploaded.isFailure) {
                                    val failCount = (inboxFailCounts[incoming.id] ?: 0) + 1
                                    if (inboxFailCounts.size >= 64) inboxFailCounts.remove(inboxFailCounts.keys.first())
                                    inboxFailCounts[incoming.id] = failCount
                                    val errCls = uploaded.exceptionOrNull()?.javaClass?.simpleName ?: "UnknownError"
                                    android.util.Log.w("HidDiag", "v=$verName inbox_upload_err=$errCls count=$failCount")
                                    // W31: Never let a failing inbox upload deadlock the queue or starve pending polling.
                                    // Only give up on a message the server itself refuses. A network drop must not lose a customer message.
                                    val exc = uploaded.exceptionOrNull()
                                    val limit = when {
                                        exc is java.io.IOException -> Int.MAX_VALUE
                                        Regex("^HTTP (400|404|409|413|422) ").containsMatchIn(exc?.message.orEmpty()) -> MAX_INBOX_RETRIES
                                        else -> MAX_INBOX_RETRIES_SERVER
                                    }
                                    if (failCount >= limit) {
                                        notices.delivered(incoming.id)
                                        inboxFailCounts.remove(incoming.id)
                                        android.util.Log.w("HidDiag", "v=$verName inbox_upload_dropped after=$failCount")
                                        continue
                                    }
                                    break
                                }
                            }
                        }
                        val pendingRes = runCatching { api.pending(prefs.token) }
                        if (pendingRes.isSuccess) {
                            val cmd = pendingRes.getOrNull()
                            if (cmd != null) {
                                android.util.Log.i("HidDiag", "v=$verName pending_claimed id=${cmd.id} action=${cmd.action}")
                                handlePending(api, prefs, cmd)
                                lastCommand = System.currentTimeMillis()
                            }
                        } else {
                            val errCls = pendingRes.exceptionOrNull()?.javaClass?.simpleName ?: "UnknownError"
                            android.util.Log.w("HidDiag", "v=$verName pending_poll_err=$errCls")
                            prefs.lastError = "领任务异常($errCls)"
                        }
                    } else {
                        val remainSec = ((prefs.pauseUntilMs - now) / 1000L).coerceAtLeast(0L)
                        android.util.Log.w("HidDiag", "v=$verName pending_skipped_cooldown remain_s=$remainSec failures=${prefs.consecutiveFailures}")
                    }
                    runCatching {
                        api.capture(prefs.token)?.let { handleCapture(api, prefs, it) }
                    }.onFailure { exc ->
                        android.util.Log.w("HidDiag", "v=$verName capture_poll_err=${exc.javaClass.simpleName}")
                    }
                    var viewing = false
                    runCatching {
                        if (api.viewing(prefs.token)) {
                            viewing = true
                            val shot = HidAccessibilityService.instance?.screenshot()
                            if (shot != null) api.frame(prefs.token, shot)
                        }
                    }.onFailure { exc ->
                        android.util.Log.w("HidDiag", "v=$verName viewing_err=${exc.javaClass.simpleName}")
                    }
                    if (prefs.lastError.startsWith("先填写")) prefs.lastError = ""
                    try {
                        val delay = when {
                            viewing -> 200L
                            System.currentTimeMillis() - lastCommand < 10_000 -> 750L
                            else -> 3000L
                        }
                        Thread.sleep(delay)
                    } catch (_: InterruptedException) {
                        return
                    }
                    continue
                }
            } catch (exc: Exception) {
                prefs.lastError = exc.message ?: "请求失败"
            }
            try {
                Thread.sleep(3000)
            } catch (_: InterruptedException) {
                return
            }
        }
    }

    private fun handlePending(api: PhoneApi, prefs: Prefs, command: Command) {
        when (command.action) {
            "deliver_text", "set_clipboard", "stage_image", "stage_media" -> writeClipboard(api, prefs, command)
            "push_media" -> handlePushMedia(api, prefs, command)
            "dump_ui" -> handleDumpUi(api, prefs, command)
            "probe_douyin" -> runProbe(api, prefs, command, "douyin", "com.ss.android.ugc.aweme")
            "probe_xhs" -> runProbe(api, prefs, command, "xhs", "com.xingin.xhs")
            "probe_app" -> {
                val pkg = command.targetPackage.ifBlank { "com.tencent.mm" }
                val tag = pkg.substringAfterLast('.').ifBlank { "app" }
                runProbe(api, prefs, command, tag, pkg)
            }
            "hid_click" -> {
                val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开")
                val tx = if (!command.x.isNaN()) command.x else command.x1
                val ty = if (!command.y.isNaN()) command.y else command.y1
                val ok = !tx.isNaN() && !ty.isNaN() && service.tap(tx, ty)
                val msg = if (ok) "已点击 ($tx, $ty)" else "点击失败或坐标缺失"
                api.result(prefs.token, command.id, ok, msg)
                prefs.lastAction = msg
                recordCommandOutcome(prefs, ok, msg)
            }
            "hid_swipe" -> {
                val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开")
                val ok = !command.x1.isNaN() && !command.y1.isNaN() && !command.x2.isNaN() && !command.y2.isNaN() &&
                    service.swipeNormalized(command.x1, command.y1, command.x2, command.y2, command.durationMs)
                val msg = if (ok) "已滑动" else "滑动失败或坐标缺失"
                api.result(prefs.token, command.id, ok, msg)
                prefs.lastAction = msg
                recordCommandOutcome(prefs, ok, msg)
            }
            "hid_back" -> {
                val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开")
                val ok = service.pressBack()
                val msg = if (ok) "已返回" else "返回失败"
                api.result(prefs.token, command.id, ok, msg)
                prefs.lastAction = msg
                recordCommandOutcome(prefs, ok, msg)
            }
            "hid_paste", "phone_paste" -> {
                val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开")
                val (ok, msg) = service.setTextDirect(command.text)
                api.result(prefs.token, command.id, ok, msg)
                prefs.lastAction = msg
                recordCommandOutcome(prefs, ok, msg)
            }
            "verify_text" -> {
                val length = HidAccessibilityService.instance?.focusedLength() ?: 0
                api.verify(prefs.token, command.id, if (length < 0) 0 else length)
                prefs.lastAction = "已回读输入框长度 $length"
                recordCommandOutcome(prefs, true, "verify_text")
            }
            "wechat" -> {
                val key = Triple("${prefs.baseUrl}/${prefs.token}", command.id, command.issuedAt)
                val result = wechatResults[key] ?: try {
                    val service = HidAccessibilityService.instance ?: error("请先启用无障碍功能")
                    if (command.operation == "send_image") {
                        val lockKey = "last-image-send:" + "${prefs.baseUrl}/${prefs.token}".hashCode()
                        val marker = "${command.id}/${command.issuedAt}"
                        val state = getSharedPreferences("hid-image-send", MODE_PRIVATE)
                        check(state.getString(lockKey, null) != marker) { "该图片已尝试发送，请核对微信群" }
                        val encTok = java.net.URLEncoder.encode(prefs.token, "UTF-8")
                        val bytes = api.download("/api/v1/phone/material/${command.materialId}?token=$encTok")
                        true to service.wechat.sendImage(command, bytes) {
                            check(api.commandActive(prefs.token, command.id)) { "图片群发指令已停止" }
                            check(state.edit().putString(lockKey, marker).commit()) { "无法记录本次图片发送" }
                        }
                    } else {
                        true to service.wechat.execute(command)
                    }
                } catch (exc: Exception) {
                    false to (exc.message ?: "微信操作失败")
                }.also {
                    if (wechatResults.size >= 100) wechatResults.remove(wechatResults.keys.first())
                    wechatResults[key] = it
                }
                api.result(prefs.token, command.id, result.first, result.second)
                prefs.lastAction = if (command.operation == "transcribe_voice") "语音转写已处理" else result.second
                recordCommandOutcome(prefs, result.first, result.second)
            }
            "inject_touch" -> {
                val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开")
                val ok = service.tap(command.x, command.y)
                val msg = if (ok) "已补点" else "补点被取消"
                api.result(prefs.token, command.id, ok, msg)
                prefs.lastAction = if (ok) "已补点" else "补点失败"
                recordCommandOutcome(prefs, ok, msg)
            }
            else -> api.result(prefs.token, command.id, false, "手机端不认识 ${command.action}")
        }
    }

    /** P1: Save image/video/gif directly to MediaStore DCIM/HID/ without requiring foreground focus. */
    private fun handlePushMedia(api: PhoneApi, prefs: Prefs, command: Command) {
        try {
            val bytes: ByteArray
            var detectedMime = command.mime
            when {
                command.base64.isNotBlank() -> {
                    val rawB64 = command.base64.substringAfter("base64,", command.base64)
                    bytes = Base64.decode(rawB64, Base64.DEFAULT)
                }
                command.url.isNotBlank() -> {
                    val dl = api.downloadWithMeta(command.url)
                    bytes = dl.bytes
                    if (detectedMime.isBlank()) detectedMime = dl.contentType
                }
                command.materialId > 0 -> {
                    val encTok = java.net.URLEncoder.encode(prefs.token, "UTF-8")
                    val dl = api.downloadWithMeta("/api/v1/phone/material/${command.materialId}?token=$encTok")
                    bytes = dl.bytes
                    if (detectedMime.isBlank()) detectedMime = dl.contentType
                }
                else -> error("push_media 缺少 base64 / url / material_id")
            }
            check(bytes.isNotEmpty()) { "push_media 媒体内容为空" }

            val isGif = bytes.size >= 6 &&
                bytes[0] == 'G'.code.toByte() && bytes[1] == 'I'.code.toByte() && bytes[2] == 'F'.code.toByte() && bytes[3] == '8'.code.toByte()
            val isPng = bytes.size >= 8 &&
                bytes[0] == 0x89.toByte() && bytes[1] == 0x50.toByte() && bytes[2] == 0x4E.toByte() && bytes[3] == 0x47.toByte()
            val isWebp = bytes.size >= 12 &&
                bytes[0] == 'R'.code.toByte() && bytes[1] == 'I'.code.toByte() && bytes[2] == 'F'.code.toByte() && bytes[3] == 'F'.code.toByte() &&
                bytes[8] == 'W'.code.toByte() && bytes[9] == 'E'.code.toByte() && bytes[10] == 'B'.code.toByte() && bytes[11] == 'P'.code.toByte()
            val isMp4 = bytes.size >= 12 &&
                bytes[4] == 'f'.code.toByte() && bytes[5] == 't'.code.toByte() && bytes[6] == 'y'.code.toByte() && bytes[7] == 'p'.code.toByte()

            val (mime, ext, isVideo) = when {
                isMp4 || detectedMime.startsWith("video/") || command.filename.endsWith(".mp4", true) ->
                    Triple(if (detectedMime.startsWith("video/")) detectedMime else "video/mp4", "mp4", true)
                isGif || detectedMime == "image/gif" || command.filename.endsWith(".gif", true) ->
                    Triple("image/gif", "gif", false)
                isPng || detectedMime == "image/png" || command.filename.endsWith(".png", true) ->
                    Triple("image/png", "png", false)
                isWebp || detectedMime == "image/webp" || command.filename.endsWith(".webp", true) ->
                    Triple("image/webp", "webp", false)
                else -> Triple("image/jpeg", "jpg", false)
            }
            val safeBase = command.filename.replace(Regex("[^a-zA-Z0-9._-]"), "_")
            val fileName = when {
                safeBase.isNotBlank() && safeBase.contains('.') -> safeBase
                safeBase.isNotBlank() -> "$safeBase.$ext"
                else -> "hid_${command.id}_${System.currentTimeMillis()}.$ext"
            }
            val collection = if (isVideo) {
                MediaStore.Video.Media.EXTERNAL_CONTENT_URI
            } else {
                MediaStore.Images.Media.EXTERNAL_CONTENT_URI
            }
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, fileName)
                put(MediaStore.MediaColumns.MIME_TYPE, mime)
                put(MediaStore.MediaColumns.RELATIVE_PATH, "DCIM/HID")
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = contentResolver.insert(collection, values) ?: error("相册写入失败(MediaStore insert null)")
            try {
                contentResolver.openOutputStream(uri)?.use { it.write(bytes) } ?: error("相册输出流打开失败")
                contentResolver.update(uri, ContentValues().apply {
                    put(MediaStore.MediaColumns.IS_PENDING, 0)
                }, null, null)
            } catch (e: Exception) {
                runCatching { contentResolver.delete(uri, null, null) }
                throw e
            }
            val msg = "已存相册 $fileName"
            api.result(prefs.token, command.id, true, msg)
            prefs.lastAction = msg
            recordCommandOutcome(prefs, true, msg)
        } catch (exc: Exception) {
            val msg = "push_media 失败：${exc.message ?: exc.javaClass.simpleName}"
            api.result(prefs.token, command.id, false, msg)
            prefs.lastError = msg
            recordCommandOutcome(prefs, false, msg)
        }
    }

    /** P2: Standalone dump_ui prioritizing getRootInActiveWindow() first. */
    private fun handleDumpUi(api: PhoneApi, prefs: Prefs, command: Command) {
        val service = HidAccessibilityService.instance
        if (service == null) {
            val msg = "dump_ui 失败：无障碍服务未开启"
            api.result(prefs.token, command.id, false, msg)
            prefs.lastError = msg
            return
        }
        try {
            val fname = command.filename.ifBlank { "ui.xml" }
            val dump = service.dumpUiTreeXml(fname)
            val ok = dump.nodeCount > 0 && dump.bytes > 80
            val detail = "dump_ui pkg=${dump.rootPackage} bytes=${dump.bytes} nodes=${dump.nodeCount} " +
                "hits=[${dump.hits.joinToString(",")}] path=${dump.savedPath}"
            api.result(prefs.token, command.id, ok, detail)
            prefs.lastAction = detail.take(260)
            recordCommandOutcome(prefs, ok, detail)
        } catch (exc: Exception) {
            val msg = "dump_ui 失败：${exc.message ?: exc.javaClass.simpleName}"
            api.result(prefs.token, command.id, false, msg)
            prefs.lastError = msg
            recordCommandOutcome(prefs, false, msg)
        }
    }

    private fun runProbe(api: PhoneApi, prefs: Prefs, command: Command, tag: String, pkg: String) {
        val service = HidAccessibilityService.instance
        if (service == null) {
            val msg = "probe_fail tag=$tag err=无障碍服务未开启"
            api.result(prefs.token, command.id, false, msg)
            prefs.lastError = msg
            return
        }
        try {
            val launched = service.launchApp(pkg)
            if (!launched) {
                val msg = "probe_fail tag=$tag pkg=$pkg err=未安装或无法拉起应用"
                api.result(prefs.token, command.id, false, msg)
                prefs.lastError = msg
                return
            }
            Thread.sleep(command.waitMs.coerceIn(1500L, 15_000L))
            val shot = service.screenshot()
            var shotSize = 0
            if (shot != null && shot.isNotEmpty()) {
                shotSize = shot.size
                runCatching {
                    api.upload(prefs.token, command.id, shot, "${tag}_probe.jpg", "image/jpeg", null)
                }
            }
            val dump = service.dumpUiTreeXml("$tag.xml")
            val detail = "probe_ok tag=$tag pkg=${dump.rootPackage.ifBlank { pkg }} " +
                "bytes=${dump.bytes} nodes=${dump.nodeCount} " +
                "hits=[${dump.hits.joinToString(",")}] shot=$shotSize path=${dump.savedPath}"
            api.result(prefs.token, command.id, true, detail)
            prefs.lastAction = detail.take(260)
            recordCommandOutcome(prefs, true, detail)
        } catch (exc: Exception) {
            val msg = "probe_fail tag=$tag err=${exc.message ?: exc.javaClass.simpleName}"
            api.result(prefs.token, command.id, false, msg)
            prefs.lastError = msg
            recordCommandOutcome(prefs, false, msg)
        }
    }

    private fun writeClipboard(api: PhoneApi, prefs: Prefs, command: Command) {
        val service = HidAccessibilityService.instance ?: error("无障碍服务没开，无法写剪贴板")
        val token = prefs.token
        val isMedia = command.action == "stage_image" || command.action == "stage_media"
        val mediaKind = when {
            command.action == "stage_media" && command.kind in setOf("image", "gif", "live") -> command.kind
            else -> "image"
        }
        val encTok = java.net.URLEncoder.encode(token, "UTF-8")
        val imagePath = if (isMedia) "/api/v1/phone/material/${command.materialId}?token=$encTok" else ""
        val request = ClipActivity.WriteRequest(command.id, command.text, prefs.baseUrl, imagePath, mediaKind)
        ClipActivity.pending.set(request)
        val intent = Intent(this, ClipActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS)
            putExtra(ClipActivity.EXTRA_ID, command.id)
        }
        val error = try {
            service.startActivity(intent)
            val waitSec = if (isMedia) 25L else 3L
            if (request.done.await(waitSec, TimeUnit.SECONDS)) {
                request.error
            } else if (!isMedia) {
                // Fallback for ROMs (e.g. MIUI) blocking background startActivity: write clipboard directly.
                val latch = java.util.concurrent.CountDownLatch(1)
                var directErr: String? = null
                android.os.Handler(android.os.Looper.getMainLooper()).post {
                    try {
                        val cb = getSystemService(android.content.ClipboardManager::class.java) ?: error("手机剪贴板不可用")
                        cb.setPrimaryClip(android.content.ClipData.newPlainText("hid", command.text))
                    } catch (e: Exception) {
                        directErr = e.message ?: "直接写入剪贴板失败"
                    } finally {
                        latch.countDown()
                    }
                }
                if (latch.await(3, TimeUnit.SECONDS)) directErr else "剪贴板窗口未取得焦点或写入超时"
            } else {
                "剪贴板窗口未取得焦点或写入超时"
            }
        } finally {
            ClipActivity.pending.compareAndSet(request, null)
        }
        if (error != null) {
            prefs.lastError = error
            api.result(token, command.id, false, error)
            recordCommandOutcome(prefs, false, error)
        } else if (isMedia) {
            val label = when (mediaKind) {
                "gif" -> "动图(GIF)已放入相册与剪贴板"
                "live" -> "实况图(Live)已放入相册与剪贴板"
                else -> "图片已放入剪贴板"
            }
            api.result(token, command.id, true, label)
            prefs.lastAction = label
            recordCommandOutcome(prefs, true, label)
        } else {
            prefs.lastOutbound = command.text
            api.textReady(token, command.id)
            prefs.lastAction = "已核对剪贴板并恢复窗口"
            recordCommandOutcome(prefs, true, "text_ready")
        }
    }

    private fun handleCapture(api: PhoneApi, prefs: Prefs, command: Command) {
        val service = HidAccessibilityService.instance ?: throw IllegalStateException("无障碍服务没开，不能截图")
        if (command.workflowId > 0 && !service.wechat.canCapture(command.workflowId)) {
            api.result(prefs.token, command.id, false, "截图前微信会话已改变")
            return
        }
        val bytes = service.screenshot() ?: throw IllegalStateException("截图失败")
        val matched = if (command.action == "verify_shot") {
            val length = service.focusedLength()
            length > 0 && command.expectedLen >= 0 && length == command.expectedLen
        } else {
            null
        }
        api.upload(prefs.token, command.id, bytes, "screen.jpg", "image/jpeg", matched)
        prefs.lastAction = "已上传截图 ${bytes.size} 字节"
    }

    private fun requestPaste(send: Boolean) {
        if (!requestingPaste.compareAndSet(false, true)) return
        // Close the notification shade so the chat input box gets focus back before the board pastes.
        if (Build.VERSION.SDK_INT >= 31) {
            HidAccessibilityService.instance?.performGlobalAction(
                android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_DISMISS_NOTIFICATION_SHADE)
        }
        Thread {
            val prefs = Prefs(this)
            val message = try {
                if (prefs.baseUrl.isBlank() || prefs.token.isBlank()) "先填写中控地址和手机令牌"
                else {
                    val service = HidAccessibilityService.instance ?: error("请先启用无障碍功能")
                    val contact = service.wechat.quickPasteContact()
                    PhoneApi(prefs.baseUrl).pasteNext(prefs.token, send, contact)
                }
            } catch (e: Exception) {
                "请求失败：" + (e.message ?: e.javaClass.simpleName).take(80)
            } finally {
                requestingPaste.set(false)
            }
            prefs.lastAction = message
            getSystemService(NotificationManager::class.java)?.notify(1, notification(message))
        }.start()
    }

    private fun notification(status: String? = null): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(CHANNEL, getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW)
        manager?.createNotificationChannel(channel)
        fun action(name: String, label: String, code: Int): Notification.Action {
            val pending = PendingIntent.getService(this, code, Intent(this, WorkerService::class.java).setAction(name),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            return Notification.Action.Builder(null, label, pending).build()
        }
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_launcher)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(status ?: "先点进聊天、点一下输入框，再点下面的按钮")
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(action(ACTION_PASTE, "粘贴下一条", 11))
            .addAction(action(ACTION_PASTE_SEND, "粘贴并发送", 12))
            .build()
    }

    companion object {
        private const val CHANNEL = "hid-phone"
        private const val MAX_CONSECUTIVE_FAILURES = 3
        private const val MAX_INBOX_RETRIES = 3
        private const val MAX_INBOX_RETRIES_SERVER = 60
        private const val PAUSE_COOLDOWN_MS = 60_000L
        const val ACTION_PASTE = "com.hidcenter.phone.PASTE_NEXT"
        const val ACTION_PASTE_SEND = "com.hidcenter.phone.PASTE_NEXT_SEND"
    }
}
