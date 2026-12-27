package com.hidcenter.phone

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class PhoneApi(baseUrl: String) {
    private val root = baseUrl.trim().trimEnd('/')
    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(40, TimeUnit.SECONDS)
        .writeTimeout(40, TimeUnit.SECONDS)
        .build()

    private fun q(value: String): String = URLEncoder.encode(value, "UTF-8")

    /** Ask 中控 to paste the next copy-library entry into the chat the person has opened. */
    fun pasteNext(token: String, send: Boolean, contact: String): String {
        val request = Request.Builder()
            .url(root + "/api/v1/phone/paste-next")
            .post(JSONObject().put("token", token).put("send", send).put("contact", contact).toString()
                .toRequestBody("application/json; charset=utf-8".toMediaType()))
            .build()
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (!response.isSuccessful) {
                return json?.optString("detail")?.takeIf { it.isNotBlank() } ?: "HTTP ${response.code}"
            }
            val index = json?.optInt("index") ?: 0
            val total = json?.optInt("total") ?: 0
            return (if (send) "已排队粘贴并发送" else "已排队粘贴") + " 第 $index/$total 条"
        }
    }

    fun heartbeat(
        token: String,
        appVersion: String = "",
        appVersionCode: Int = 0,
        consecutiveFailures: Int = 0,
        paused: Boolean = false,
        pauseReason: String = "",
    ) {
        val body = JSONObject().put("token", token)
        if (appVersion.isNotBlank()) body.put("app_version", appVersion)
        if (appVersionCode > 0) body.put("app_version_code", appVersionCode)
        if (consecutiveFailures > 0) body.put("consecutive_failures", consecutiveFailures)
        if (paused) {
            body.put("paused", true)
            body.put("pause_reason", pauseReason.take(200))
        }
        postJson("/api/v1/phone/heartbeat", body)
    }

    internal fun inbox(token: String, notice: WeChatNotice) {
        postJson("/api/v1/phone/inbox", JSONObject()
            .put("token", token).put("event_id", notice.id).put("contact", notice.contact.take(120))
            .put("text", notice.body.take(4000)).put("kind", notice.kind))
    }

    fun viewing(token: String): Boolean {
        val request = Request.Builder().url(root + "/api/v1/phone/view?token=${q(token)}").get().build()
        return JSONObject(execute(request)).optBoolean("on")
    }

    fun frame(token: String, bytes: ByteArray) {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("token", token)
            .addFormDataPart("file", "live.jpg", bytes.toRequestBody("image/jpeg".toMediaType()))
            .build()
        execute(Request.Builder().url(root + "/api/v1/phone/frame").post(body).build())
    }

    data class DownloadedMedia(val bytes: ByteArray, val contentType: String)

    fun download(path: String): ByteArray = downloadWithMeta(path).bytes

    fun downloadWithMeta(path: String): DownloadedMedia {
        val fullUrl = if (path.startsWith("http://") || path.startsWith("https://")) path else root + path
        val request = Request.Builder().url(fullUrl).get().build()
        client.newCall(request).execute().use { response ->
            val bytes = response.body?.bytes() ?: ByteArray(0)
            if (!response.isSuccessful) throw IllegalStateException("HTTP ${response.code}")
            val contentType = response.header("Content-Type").orEmpty().substringBefore(';').trim().lowercase()
            return DownloadedMedia(bytes, contentType)
        }
    }

    fun pending(token: String): Command? = command("/api/v1/phone/pending?token=${q(token)}")

    fun commandActive(token: String, commandId: Long): Boolean {
        val path = "/api/v1/phone/command-active?token=${q(token)}&command_id=$commandId"
        val request = Request.Builder().url(root + path).get().build()
        return JSONObject(execute(request)).optBoolean("active")
    }

    fun capture(token: String): Command? = command("/api/v1/phone/capture?token=${q(token)}")

    fun textReady(token: String, commandId: Long) {
        postJson("/api/v1/phone/text-ready", JSONObject().put("token", token).put("command_id", commandId))
    }

    fun result(token: String, commandId: Long, ok: Boolean, detail: String) {
        postJson(
            "/api/v1/phone/result",
            JSONObject().put("token", token).put("command_id", commandId).put("ok", ok).put("detail", detail),
        )
    }

    fun verify(token: String, commandId: Long, length: Int) {
        postJson(
            "/api/v1/phone/verify",
            JSONObject().put("token", token).put("command_id", commandId).put("length", length),
        )
    }

    fun upload(token: String, commandId: Long, bytes: ByteArray, name: String, mime: String, matched: Boolean?) {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("token", token)
            .addFormDataPart("command_id", commandId.toString())
            .addFormDataPart("file", name, bytes.toRequestBody(mime.toMediaType()))
        if (matched != null) body.addFormDataPart("matched", if (matched) "true" else "false")
        val request = Request.Builder().url(root + "/api/v1/phone/image").post(body.build()).build()
        execute(request)
    }

    private fun command(path: String): Command? {
        val request = Request.Builder().url(root + path).get().build()
        val text = execute(request)
        val command = JSONObject(text).optJSONObject("command") ?: return null
        val payload = command.optJSONObject("payload") ?: JSONObject()
        val checkpoints = payload.optJSONArray("resume_names")
        return Command(
            issuedAt = command.optString("issued_at"),
            resumeNames = if (checkpoints == null) emptyList() else List(checkpoints.length()) { checkpoints.getString(it) },
            id = command.getLong("id"),
            action = command.optString("action"),
            text = payload.optString("text"),
            x = payload.optDouble("x", Double.NaN),
            y = payload.optDouble("y", Double.NaN),
            expectedLen = payload.optInt("expected_len", -1),
            materialId = payload.optInt("material_id", 0),
            operation = payload.optString("operation"),
            contact = payload.optString("contact"),
            eventId = payload.optString("event_id"),
            workflowId = payload.optLong("workflow_id", -1),
            sequence = payload.optInt("sequence"),
            returnHome = payload.optBoolean("return_home", false),
            mute = payload.optBoolean("mute", true),
            collapse = payload.optBoolean("collapse", false),
            saveContacts = payload.optBoolean("save_contacts", true),
            timeoutMs = payload.optLong("timeout_ms", 90_000L).coerceIn(15_000L, 300_000L),
            kind = payload.optString("kind").trim().lowercase(),
            waitMs = payload.optLong("wait_ms", 3000L).coerceIn(1000L, 15_000L),
            targetPackage = payload.optString("package").trim(),
            base64 = payload.optString("base64").trim(),
            url = payload.optString("url").trim(),
            filename = payload.optString("filename").trim(),
            mime = payload.optString("mime").trim().lowercase(),
            x1 = payload.optDouble("x1", Double.NaN),
            y1 = payload.optDouble("y1", Double.NaN),
            x2 = payload.optDouble("x2", Double.NaN),
            y2 = payload.optDouble("y2", Double.NaN),
            durationMs = payload.optLong("duration_ms", 380L).coerceIn(80L, 3000L),
        )
    }

    private fun postJson(path: String, body: JSONObject) {
        val request = Request.Builder()
            .url(root + path)
            .post(body.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
            .build()
        execute(request)
    }

    private fun execute(request: Request): String {
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IllegalStateException("HTTP ${response.code} ${text.take(180)}")
            }
            return text
        }
    }
}

data class Command(
    val issuedAt: String,
    val resumeNames: List<String>,
    val id: Long,
    val action: String,
    val text: String,
    val x: Double,
    val y: Double,
    val expectedLen: Int,
    val materialId: Int,
    val operation: String,
    val contact: String,
    val eventId: String,
    val workflowId: Long,
    val sequence: Int,
    val returnHome: Boolean = false,
    val mute: Boolean = true,
    val collapse: Boolean = false,
    val saveContacts: Boolean = true,
    val timeoutMs: Long = 90_000L,
    val kind: String = "",
    val waitMs: Long = 3000L,
    val targetPackage: String = "",
    val base64: String = "",
    val url: String = "",
    val filename: String = "",
    val mime: String = "",
    val x1: Double = Double.NaN,
    val y1: Double = Double.NaN,
    val x2: Double = Double.NaN,
    val y2: Double = Double.NaN,
    val durationMs: Long = 380L,
)
