package com.hidcenter.phone

import android.app.Notification
import android.app.PendingIntent
import android.view.accessibility.AccessibilityEvent
import java.util.UUID

internal data class WeChatNotice(
    val id: String,
    val contact: String,
    val body: String,
    val kind: String,
    val intent: PendingIntent?,
    val signature: String,
    val createdAt: Long = System.currentTimeMillis(),
)

internal class WeChatNotices {
    private val unread = ArrayDeque<WeChatNotice>()
    private val recent = ArrayDeque<WeChatNotice>()

    @Synchronized
    fun add(event: AccessibilityEvent) {
        val notification = event.parcelableData as? Notification ?: return
        if (notification.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
        val title = notification.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim().orEmpty()
        val rawBody = (notification.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()
            ?: event.text.lastOrNull()?.toString()).orEmpty().trim()
        if (rawBody.isBlank()) return
        val stripped = rawBody.replace(Regex("^\\[\\d+条\\]\\s*"), "").let { s ->
            when {
                title.isNotBlank() && s.startsWith("$title:") -> s.removePrefix("$title:").trim()
                title.isNotBlank() && s.startsWith("$title：") -> s.removePrefix("$title：").trim()
                else -> s
            }
        }
        val body = stripped.ifBlank { rawBody }
        val hasOtherSenderPrefix = Regex("^([^:：]{1,32})[:：]\\s").find(stripped)?.groupValues?.get(1)?.trim()
            ?.let { sender -> sender.isNotEmpty() && sender != title && !sender.startsWith("http") } == true
        val isSystemPrompt = isSystemNotice(body)
        val kind = when {
            title in listOf("新的朋友", "新朋友") || body.contains("请求添加你为朋友") ||
                body.contains("请求添加你为好友") || body.contains("好友验证请求") ||
                body.startsWith("我是群聊") -> "friend"
            title.isBlank() || title in listOf("微信", "WeChat", "公告") -> "unknown"
            isSystemPrompt -> "system"
            notification.extras.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION) ||
                Regex("[（(]\\d+[）)]$").containsMatchIn(title) ||
                hasOtherSenderPrefix || body.contains("@所有人") || body.contains("[有人@我]") -> "group"
            body in listOf("[语音]", "语音消息", "[Voice]") || body.startsWith("[语音]") -> "voice"
            body.startsWith("[笔记]") || body.startsWith("[收藏笔记]") || body.contains("[笔记]") -> "note"
            face(body) -> "text"
            sticker(body) || body in listOf("[图片]", "[照片]", "[视频]") -> "image"
            Regex("^\\[[^\\]]+\\]$").matches(body) || body.startsWith("[语音通话]") || body.startsWith("[视频通话]") ||
                body.startsWith("[链接]") || body.startsWith("[文件]") || body.startsWith("[转账]") ||
                body.startsWith("[红包]") || body.startsWith("[位置]") || body.startsWith("[名片]") ||
                body.startsWith("[聊天记录]") || body.startsWith("[小程序]") -> "unknown"
            else -> "text"
        }
        val sender = if (kind == "friend" && title in listOf("新的朋友", "新朋友")) {
            Regex("^(.{1,40}?)请求添加你为(朋友|好友)[。！!]?$").matchEntire(body)
                ?.groupValues?.get(1)?.trim()?.takeIf { it.isNotBlank() } ?: title
        } else title
        append(sender, body, kind, notification.contentIntent, notification.`when`.toString() + title + body)
    }

    @Synchronized
    fun addVisible(contact: String, body: String, kind: String, dedupKey: String = "") {
        val now = System.currentTimeMillis()
        val key = "$contact\n$body\n$dedupKey"
        if (unread.any { it.contact == contact && it.body == body && it.kind == kind }) return
        if (recent.any { it.signature == key && now - it.createdAt < 25_000L }) return
        val notice = WeChatNotice(makeId(kind), contact, body, kind, null, key, now)
        if (recent.size >= 96) recent.removeFirst()
        if (unread.size >= 96) unread.removeFirst()
        recent.addLast(notice)
        unread.addLast(notice)
    }

    private fun append(contact: String, body: String, kind: String, intent: PendingIntent?, signature: String) {
        if (recent.any { it.signature == signature }) return
        val notice = WeChatNotice(makeId(kind), contact, body, kind, intent, signature)
        if (recent.size >= 96) recent.removeFirst()
        if (unread.size >= 96) unread.removeFirst()
        recent.addLast(notice)
        unread.addLast(notice)
    }

    @Synchronized
    fun peek(): WeChatNotice? = unread.firstOrNull()

    @Synchronized
    fun delivered(id: String) {
        if (unread.firstOrNull()?.id == id) unread.removeFirst()
    }

    @Synchronized
    fun find(id: String): WeChatNotice? = recent.firstOrNull { it.id == id }

    @Synchronized
    fun latestNotice(name: String): WeChatNotice? = recent.lastOrNull { it.contact == name }

    @Synchronized
    fun latestFor(notice: WeChatNotice) =
        recent.lastOrNull { it.contact == notice.contact }?.id == notice.id

    @Synchronized
    fun verifiedTranscript(notice: WeChatNotice, words: String) {
        check(latestFor(notice)) { "转写期间对方有新来信" }
        val index = recent.indexOfFirst { it.id == notice.id }
        check(index >= 0)
        recent[index] = notice.copy(body = words, kind = "text", intent = null)
    }

    companion object {
        private fun makeId(kind: String) = if (kind == "voice") "v36_" + UUID.randomUUID().toString().replace("-", "") else UUID.randomUUID().toString()
        fun face(s: String): Boolean = s in setOf(
            "[微笑]", "[玫瑰]", "[呲牙]", "[害羞]", "[捂脸]", "[破涕为笑]", "[笑哭]", "[赞]", "[强]", "[合十]",
            "[握手]", "[OK]", "[爱心]", "[比心]", "[旺柴]", "[偷笑]", "[流泪]", "[疑问]", "[发呆]", "[苦涩]",
            "[叹气]", "[尴尬]", "[嘿哈]", "[鼓掌]", "[可怜]", "[愉快]", "[跳跳]", "[让我看看]", "[脸红]", "[大哭]",
            "[哭笑不得]", "[调皮]", "[转圈]", "[大笑]", "[耶]", "[机智]", "[拥抱]", "[加油]", "[摸头]"
        )
        fun sticker(s: String) = s in setOf("[表情]", "[表情包]", "[动画表情]", "[动态表情]")

        private val SYSTEM_MARKERS = listOf(
            "你已添加了", "我通过了你的朋友验证请求", "现在可以开始聊天了", "现在我们可以开始聊天了",
            "以上是打招呼的内容", "对方已通过你的朋友验证", "已添加为朋友", "开启了朋友验证",
            "你们已经成为朋友", "对方把你加入了黑名单", "消息已发出，但被对方拒收了",
            "撤回了一条消息", "拍了拍", "修改群名为", "邀请你加入了群聊",
        )

        fun isSystemNotice(body: String): Boolean {
            val t = body.trim()
            return t.isNotEmpty() && SYSTEM_MARKERS.any { t.contains(it) }
        }
    }
}
