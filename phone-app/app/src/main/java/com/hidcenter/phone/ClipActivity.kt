package com.hidcenter.phone

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentValues
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicReference

class ClipActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private var request: WriteRequest? = null
    private var started = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        request = pending.get()?.takeIf { it.id == intent.getLongExtra(EXTRA_ID, -1) }
        if (request == null) finish()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        val current = request ?: return
        if (!hasFocus || started || current !== pending.get()) return
        started = true
        if (current.imagePath.isEmpty()) {
            finishWrite(current, runCatching {
                writeAndCheck(ClipData.newPlainText("hid", current.text))
            })
        } else {
            Thread {
                val file = runCatching { PhoneApi(current.base).downloadWithMeta(current.imagePath) }
                main.post {
                    if (current !== pending.get() || isFinishing) return@post
                    finishWrite(current, file.mapCatching { writeMedia(current.id, current.mediaKind, it) })
                }
            }.start()
        }
    }

    private fun resolveMediaSpec(kind: String, media: PhoneApi.DownloadedMedia): Triple<String, String, Boolean> {
        val b = media.bytes
        val isGifMagic = b.size >= 6 &&
            b[0] == 'G'.code.toByte() && b[1] == 'I'.code.toByte() && b[2] == 'F'.code.toByte() && b[3] == '8'.code.toByte()
        val isPngMagic = b.size >= 8 &&
            b[0] == 0x89.toByte() && b[1] == 0x50.toByte() && b[2] == 0x4E.toByte() && b[3] == 0x47.toByte()
        val isWebpMagic = b.size >= 12 &&
            b[0] == 'R'.code.toByte() && b[1] == 'I'.code.toByte() && b[2] == 'F'.code.toByte() && b[3] == 'F'.code.toByte() &&
            b[8] == 'W'.code.toByte() && b[9] == 'E'.code.toByte() && b[10] == 'B'.code.toByte() && b[11] == 'P'.code.toByte()
        val isMp4Magic = b.size >= 12 &&
            b[4] == 'f'.code.toByte() && b[5] == 't'.code.toByte() && b[6] == 'y'.code.toByte() && b[7] == 'p'.code.toByte()
        return when {
            kind == "gif" || isGifMagic || media.contentType == "image/gif" -> Triple("image/gif", "gif", false)
            kind == "live" && isMp4Magic -> Triple("video/mp4", "mp4", true)
            kind == "live" -> Triple(media.contentType.ifBlank { "image/jpeg" }, "jpg", false)
            isMp4Magic || media.contentType == "video/mp4" -> Triple("video/mp4", "mp4", true)
            isPngMagic || media.contentType == "image/png" -> Triple("image/png", "png", false)
            isWebpMagic || media.contentType == "image/webp" -> Triple("image/webp", "webp", false)
            else -> Triple("image/jpeg", "jpg", false)
        }
    }

    private fun writeMedia(id: Long, kind: String, media: PhoneApi.DownloadedMedia) {
        val (mime, ext, isVideo) = resolveMediaSpec(kind, media)
        val ts = System.currentTimeMillis()
        val prefix = if (kind == "live") "MVIMG" else "hid"
        val collection = if (isVideo) {
            MediaStore.Video.Media.EXTERNAL_CONTENT_URI
        } else {
            MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        }
        val relPath = if (kind == "live") "DCIM/Camera" else if (isVideo) "Movies/HID" else "Pictures/HID"
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, "${prefix}_${id}_${ts}.$ext")
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = contentResolver.insert(collection, values)
            ?: error("媒体没放进相册")
        try {
            // Write raw bytes untouched so GIF frames and Motion Photo (XMP+MP4 trailer) stay intact.
            contentResolver.openOutputStream(uri)?.use { it.write(media.bytes) } ?: error("媒体没写进去")
            contentResolver.update(uri, ContentValues().apply {
                put(MediaStore.MediaColumns.IS_PENDING, 0)
            }, null, null)
        } catch (exc: Exception) {
            runCatching { contentResolver.delete(uri, null, null) }
            throw exc
        }
        writeAndCheck(ClipData.newUri(contentResolver, "hid", uri))
    }

    private fun writeAndCheck(data: ClipData) {
        check(hasWindowFocus()) { "写剪贴板时手机窗口失去焦点" }
        val clipboard = getSystemService(ClipboardManager::class.java) ?: error("手机剪贴板不可用")
        clipboard.setPrimaryClip(data)
        val expected = data.getItemAt(0)
        val actual = clipboard.primaryClip?.getItemAt(0)
        check(actual != null && actual.text?.toString() == expected.text?.toString() &&
            actual.uri == expected.uri) { "手机剪贴板回读与原文不一致" }
    }

    private fun finishWrite(current: WriteRequest, result: Result<Unit>) {
        current.error = result.exceptionOrNull()?.message
        finish()
        // Wake the worker after Android starts restoring the previous window.
        main.postDelayed({ current.done.countDown() }, 300)
    }

    internal class WriteRequest(
        val id: Long,
        val text: String,
        val base: String,
        val imagePath: String,
        val mediaKind: String = "image",
    ) {
        val done = CountDownLatch(1)
        var error: String? = null
    }

    companion object {
        const val EXTRA_ID = "commandId"
        internal val pending = AtomicReference<WriteRequest?>(null)
    }
}
