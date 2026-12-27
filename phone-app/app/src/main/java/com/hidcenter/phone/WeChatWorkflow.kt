package com.hidcenter.phone

import android.content.Intent
import android.content.ContentValues
import android.graphics.Rect
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.MediaStore
import android.view.accessibility.AccessibilityNodeInfo as Node
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

/** Implements the Simplified Chinese WeChat screens. The worker runs one command at a time. */
internal class WeChatWorkflow(private val service: HidAccessibilityService) {
    private val packageName = "com.tencent.mm"
    @Volatile private var recipient = ""
    @Volatile private var groupChat = false
    @Volatile private var workflow = -1L
    private val busy = AtomicBoolean(false)
    private var observedChat = ""
    private var lastVisible = ""
    private val seenIncomingInChat = HashSet<String>()
    @Volatile private var lastWorkflowEndAt = 0L
    private val activeHomeUnreads = HashSet<String>()
    private val lastHomeRowSnapshot = HashMap<String, String>()
    private var homeBaselineReady = false
    private var lastFullScanAt = 0L
    private var activeFriendBadge = false
    private var directoryWorkflow = -1L
    private var quickWorkflow = -1L
    private var directoryCursor = GroupDirectoryCursor()
    private var followGuard36 = -1L
    private var incoming36: List<String> = emptyList()
    private var contact36: WeChatNotice? = null
    private val handledGroupCards = HashMap<String, MutableSet<String>>()

    fun execute(command: Command): String {
        busy.set(true)
        try {
            return when (command.operation) {
                "open_inbox" -> openInbox(command)
                "transcribe_voice" -> transcribeVoice(command)
                "open_group" -> openGroup(command)
                "directory_next" -> openNextDirectoryGroup(command)
                "accept_friend" -> acceptFriend(command)
                "join_group_card" -> joinGroupCard(command)
                "scroll_home_top" -> {
                    selectChats(openHome())
                    "微信会话列表已回到顶部 W35"
                }
                "quick_prepare" -> {
                    val page = root() ?: error("请打开微信聊天并点一下输入框")
                    check(currentQuickContact(page) == command.contact) { "微信会话已切换，或输入框已有内容" }
                    remember(command, command.contact)
                    quickWorkflow = command.workflowId
                    focusComposer(command.workflowId)
                    "已确认快捷粘贴会话"
                }
                "quick_verify" -> {
                    await("输入框未收到完整文案，请核对") {
                        checkedChat(command.workflowId)?.let(::composer)?.takeIf { draft(it) == command.text }
                    }
                    workflow = -1L
                    "已确认文案粘贴到输入框"
                }
                "prepare", "restore_focus" -> {
                    ensureTurn36(command)
                    focusComposer(command.workflowId)
                    "已确认目标会话的空白输入框获得焦点"
                }
                "send_text" -> sendText(command)
                "send_note" -> sendNote(command)
                else -> error("未知微信操作")
            }
        } finally {
            busy.set(false)
        }
    }

    private fun exactRow(page: Node, name: String, prior: String? = null): Node? {
        val area = bounds(page)
        val list = nodes(page).firstOrNull {
            val type = it.className?.toString().orEmpty()
            it.isVisibleToUser && bounds(it).height() > area.height()/2 &&
                (type.endsWith("ListView") || type.endsWith("RecyclerView"))
        } ?: return null
        val candidates = (0 until list.childCount).mapNotNull { list.getChild(it) }.filter { row ->
            row.isVisibleToUser && nodes(row).any {
                it.isVisibleToUser && !it.isEditable && cleanLabel(it.text) == name
            }
        }
        val row = candidates.singleOrNull() ?: return null
        val fields = nodes(row).filter { it.isVisibleToUser }.toList()
        check(fields.none {
            val key = cleanLabel(it.contentDescription) + it.viewIdResourceName.orEmpty().lowercase()
            listOf("勿扰", "静音", "屏蔽", "黑名单", "mute", "silent").any { s -> key.contains(s) }
        }) { "会话静默，未打开" }
        if (prior != null) {
            check(prior.isNotBlank() && fields.any { cleanLabel(it.text) == prior } && fields.none {
                bounds(it).centerX() < area.left + area.width()/4 &&
                    (cleanLabel(it.text).matches(Regex("[0-9]+[+]?")) || cleanLabel(it.contentDescription).contains("未读"))
            }) { "未确认上一条回复，或已有新消息" }
        }
        return fields.singleOrNull { cleanLabel(it.text) == name }
    }

    // Use WeChat's own conversion on the newest incoming voice bubble only.
    // Do not play, record or forward any audio. Never press an approximate menu position.
    private fun transcribeVoice(command: Command): String {
        val n = service.notices.find(command.eventId) ?: error("语音来信已过期")
        val name = cleanLabel(command.contact)
        check(n.kind == "voice" && n.id.startsWith("v36_") && name.isNotBlank() &&
            n.contact == name && service.notices.latestFor(n) &&
            System.currentTimeMillis() - n.createdAt in 0..600_000L) { "语音来信身份或时效不符" }
        selectChats(openHome())
        val row = root()?.let { exactRow(it, name) } ?: error("语音联系人不唯一或不可见")
        val container = clickable(row) ?: error("未识别会话行")
        check(nodes(container).any { it.isVisibleToUser &&
            (cleanLabel(it.text).contains("[语音]") || cleanLabel(it.contentDescription).contains("语音消息")) }) {
            "会话列表末条并非可核实语音"
        }
        check(tapControl(row))
        try {
            val page = await("未核实语音私信") {
                root()?.takeIf { inChat(it, name, false) && composer(it)?.let(::draft)?.isEmpty() == true }
            }
            val top = chatTop(page) ?: error("无法核对标题")
            val bottom = composer(page)?.let(::bounds)?.top ?: error("找不到输入区")
            val width = bounds(page).width()
            val voice = Regex("^(?:[语音消息 ]*)?(?:[1-9]|[1-5][0-9]|60)[秒”″\"]$")
            fun visible(node: Node) = node.isVisibleToUser && !node.isEditable &&
                bounds(node).top > top && bounds(node).bottom <= bottom && incomingBounds(node, width)
            val prior = nodes(page).filter { it.isVisibleToUser }.map { cleanLabel(it.text) }.toSet()
            val bubble = nodes(page).filter { it ->
                visible(it) && (voice.matches(cleanLabel(it.text)) ||
                    cleanLabel(it.contentDescription).let { s -> s.contains("语音") && !s.contains("转文字") })
            }.distinctBy { bounds(it).centerY() / 28 }.maxByOrNull { bounds(it).bottom }
                ?: error("没有可验证的收到语音")
            val base = bounds(bubble)
            check(nodes(page).none { visible(it) && bounds(it).top > base.bottom + 8 &&
                (cleanLabel(it.text).isNotBlank() || cleanLabel(it.contentDescription).isNotBlank()) }) { "语音后已有其他内容" }
            check(service.notices.latestFor(n))
            var candidate: Node? = bubble
            var opened = false
            repeat(4) {
                val control = candidate ?: return@repeat
                if (!opened && control.isLongClickable && bounds(control).width() < width * 4 / 5 &&
                    bounds(control).height() < bounds(page).height() / 4) {
                    opened = control.performAction(Node.ACTION_LONG_CLICK)
                }
                candidate = control.parent
            }
            check(opened) { "语音未开放长按入口" }
            val convert = await("未找到唯一的转文字菜单") {
                root()?.let { unique(it, "转文字", "转文字（普通话）", "转换为文字") }
            }
            check(service.notices.latestFor(n) && pressControl(convert))
            val deadline = SystemClock.elapsedRealtime() + 13_000L
            var last = ""
            while (SystemClock.elapsedRealtime() < deadline) {
                SystemClock.sleep(420)
                val cur = root() ?: continue
                if (!inChat(cur, name, false) || !service.notices.latestFor(n)) error("转写期间会话发生变化")
                val marker = nodes(cur).filter { visible(it) && (voice.matches(cleanLabel(it.text)) ||
                    cleanLabel(it.contentDescription).contains("语音")) }.maxByOrNull { bounds(it).bottom } ?: continue
                val box = bounds(marker)
                val words = nodes(cur).filter {
                    visible(it) && bounds(it).top >= box.bottom - 4 && bounds(it).top < box.bottom + width / 5 &&
                    it.className?.toString()?.endsWith("TextView") == true
                }.map { cleanLabel(it.text) }.filter {
                    it.length in 1..235 && it !in prior && !it.contains("转文字") &&
                    !it.contains("转换中") && !it.contains("识别中") && !it.contains("无法识别") &&
                    !it.contains("转写失败") && !it.contains("转换失败") && !it.endsWith("…") &&
                    !it.contains("重新转换") && it != "收起" && it != "复制" && !it.contains("未能识别")
                }.distinct().toList()
                val text = words.singleOrNull().orEmpty()
                if (text.isNotBlank() && text == last) {
                    service.notices.verifiedTranscript(n, text)
                    return "W36V|" + text + "|END"
                }
                last = text
            }
            error("未取得唯一、稳定的语音转写")
        } finally {
            returnToHome()
        }
    }

    private fun openInbox(command: Command): String {
        if (command.eventId.startsWith("w35-follow:")) {
            val name = cleanLabel(command.contact)
            val prior = cleanLabel(command.text)
            check(name.isNotBlank() && prior.isNotBlank())
            selectChats(openHome())
            val row = root()?.let { exactRow(it, name, prior) } ?: error("未定位唯一会话，取消跟进")
            check(tapControl(row))
            await("会话或上轮回复未核对，取消跟进") {
                root()?.takeIf { page ->
                    inChat(page, name, false) && composer(page)?.let(::draft)?.isEmpty() == true &&
                        nodes(page).any { it.isVisibleToUser && cleanLabel(it.text) == prior &&
                            bounds(it).centerX() > bounds(page).centerX() }
                }
            }
            remember(command, name)
            return "已核对私信会话"
        }
        val notice = service.notices.find(command.eventId) ?: error("来信通知已过期，请人工查看")
        check(notice.kind in setOf("text", "image", "note") && notice.contact == command.contact) { "来信与通知不匹配" }
        val needTextCheck = notice.kind == "text"
        fun verified(page: Node): Boolean =
            inChat(page, notice.contact, false) && (!needTextCheck || incomingText(page, notice.body))

        var entered = root()?.let { inChat(it, notice.contact, false) } == true
        if (!entered) {
            val intent = notice.intent
            if (intent != null) {
                runCatching {
                    if (android.os.Build.VERSION.SDK_INT >= 34) {
                        val options = android.app.ActivityOptions.makeBasic()
                            .setPendingIntentBackgroundActivityStartMode(android.app.ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED)
                        intent.send(service, 0, null, null, null, null, options.toBundle())
                    } else {
                        intent.send()
                    }
                }
                repeat(7) {
                    if (root()?.let { inChat(it, notice.contact, false) } == true) {
                        entered = true
                        return@repeat
                    }
                    SystemClock.sleep(180)
                }
            }
            if (!entered) {
                // Always fall back to WeChat Home chat list (PendingIntent.send can be silently blocked on Android 12 / Dual App).
                val home = openHome()
                val homeTabNode = homeTab(home, "微信")
                if (homeTabNode != null) {
                    pressControl(homeTabNode)
                    SystemClock.sleep(300)
                }
                val wantContact = cleanLabel(notice.contact)
                val chatRow = await("微信首页未找到唯一的同名会话") {
                    val page = root() ?: return@await null
                    exactRow(page, wantContact)
                }
                check(tapControl(chatRow)) { "无法打开微信会话 ${notice.contact}" }
                SystemClock.sleep(300)
            }
        }
        var openTicks = 0
        val openResult = await("微信会话或来信正文无法核对") {
            val cur = root() ?: return@await null
            if (verified(cur)) return@await "ok"
            if (composer(cur) != null) {
                val titleNow = chatTitle(cur).orEmpty()
                if (Regex("[（(]\\d+[）)]$").containsMatchIn(titleNow)) {
                    return@await "skip_group"
                }
            }
            openTicks++
            if (openTicks == 8 && homeTab(cur, "微信") != null) {
                exactRow(cur, cleanLabel(notice.contact))?.let { tapControl(it) }
            }
            null
        }
        if (openResult == "skip_group") {
            returnToHome()
            return "skip_group"
        }
        remember(command, notice.contact)
        contact36 = service.notices.latestNotice(notice.contact) ?: notice
        followGuard36 = -1L
        return "已核对私信会话"
    }

    private fun openGroup(command: Command): String {
        val name = command.contact
        if (root()?.let { inChat(it, name, true) } != true) {
            val home = openHome()
            val search = unique(home, "搜索") ?: error("微信首页没有可识别的搜索按钮")
            check(click(search)) { "无法打开微信搜索" }
            val input = await("微信搜索输入框未出现") { root()?.let(::composer) }
            check(setText(input, name)) { "微信拒绝输入群名" }
            val row = await("没有找到唯一同名群。群名须完整且不可重名") {
                val page = root() ?: return@await null
                val inputBottom = composer(page)?.let(::bounds)?.bottom ?: 0
                val groupHeader = nodes(page).filter {
                    it.isVisibleToUser && !it.isEditable && labelMatches(it, "群聊") &&
                        bounds(it).top >= inputBottom
                }.minByOrNull { bounds(it).top } ?: return@await null
                val headerBottom = bounds(groupHeader).bottom
                val sectionStops = setOf("聊天记录", "搜一搜", "联系人", "功能", "公众号", "小程序", "视频号", "文章", "更多群聊")
                val nextSectionTop = nodes(page).filter {
                    it.isVisibleToUser && !it.isEditable &&
                        cleanLabel(it.text) in sectionStops && bounds(it).top > headerBottom + 20
                }.minByOrNull { bounds(it).top }?.let { bounds(it).top } ?: bounds(page).bottom
                val list = nodes(page).filter {
                    val b = bounds(it)
                    it.isVisibleToUser && !it.isEditable && labelMatches(it, name) &&
                        b.top >= headerBottom && b.bottom <= nextSectionTop
                }.toList()
                list.map { clickable(it) ?: it }.distinct().singleOrNull()
            }
            check(tapControl(row)) { "无法打开群聊" }
            await("聊天标题与目标群名不一致") { root()?.takeIf { inChat(it, name, true) } }
        }
        remember(command, name, true)
        return "已核对微信目标群"
    }

    private data class DirectoryRow(val entry: GroupListEntry, val view: Node, val tapTarget: Node)
    private data class DirectoryPage(
        val list: Node?,
        val rows: List<DirectoryRow>,
        val empty: Boolean,
        val hasFooter: Boolean = false,
    ) {
        val entries get() = rows.map { it.entry }
    }

    private fun openNextDirectoryGroup(command: Command): String {
        if (command.sequence == 1 && command.workflowId != directoryWorkflow) {
            val home = openHome()
            check(pressControl(homeTab(home, "通讯录") ?: error("微信首页没有通讯录入口"))) { "无法打开通讯录" }
            val groupEntry = await("未识别微信按钮 群聊") { root()?.let { unique(it, "群聊") } }
            check(tapControl(groupEntry)) { "微信按钮点击失败 群聊" }
            SystemClock.sleep(350)
            directoryWorkflow = command.workflowId
            directoryCursor = GroupDirectoryCursor()
        } else {
            check(command.workflowId == directoryWorkflow && checkedChat(command.workflowId) != null) {
                "群发位置已丢失或微信会话已切走，请核对已发进度"
            }
            repeat(3) {
                if (readDirectory() == null) {
                    check(back()) { "无法返回通讯录群聊列表" }
                    SystemClock.sleep(550)
                }
            }
        }

        var page = await("无法识别微信通讯录的群聊列表") { readDirectory() }
        if (page.empty) {
            check(command.sequence == 1) { "群聊列表途中变空" }
            returnToHome()
            return "directory_end"
        }
        var unchanged = 0
        repeat(40) {
            val index = directoryCursor.select(page.entries, command.sequence)
            if (index != null) {
                val row = page.rows[index]
                val name = row.entry.name
                check(name.length <= 160) { "微信返回的群名称过长" }
                check(openDirectoryRow(row)) { "无法打开通讯录群聊 $name" }
                var dirTicks = 0
                var noComposerTicks = 0
                val outcome = await("未能进入通讯录群聊 $name") {
                    val chat = root() ?: return@await null
                    if (readDirectory() != null) {
                        dirTicks++
                        if (dirTicks == 7 || dirTicks == 14) {
                            openDirectoryRow(row)
                        }
                        return@await null
                    }
                    val rawTitle = chatHeader(chat)?.let { cleanLabel(it.text) }.orEmpty()
                    val groupSuffix = Regex("[（(]\\d+[）)]$")
                    val hasGroupTitle = rawTitle.isNotEmpty() && groupSuffix.containsMatchIn(rawTitle)
                    val inAnyChat = hasGroupTitle || has(chat, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")
                    if (!inAnyChat) return@await null
                    if (composer(chat) != null) {
                        val actualName = cleanLabel(rawTitle.replace(groupSuffix, ""))
                        check(actualName.isNotBlank() && actualName == cleanLabel(name)) { "群名不符或被截断，停止本机群发" }
                        return@await "ok:$actualName"
                    }
                    if (isAnyUnsendableGroupChat(chat)) return@await "skip"
                    noComposerTicks++
                    if (noComposerTicks >= 8) return@await "skip"
                    null
                }
                if (outcome == "skip") {
                    directoryCursor.skipped()
                    repeat(3) {
                        if (readDirectory() == null) {
                            check(back()) { "跳过无效群后无法返回通讯录群聊列表" }
                            SystemClock.sleep(500)
                        }
                    }
                    page = await("跳过无效群后无法读取微信通讯录群聊") { readDirectory() }
                    check(!page.empty) { "群聊列表途中变空" }
                    return@repeat
                }
                val openedName = outcome.removePrefix("ok:").ifBlank { name }
                remember(command, openedName, true)
                directoryCursor.opened()
                return "directory_group:$openedName"
            }
            if (page.hasFooter) {
                returnToHome()
                return "directory_end"
            }

            val bounds = bounds(page.list ?: error("微信未公开群聊滚动区域"))
            check(bounds.width() > 0 && bounds.height() > 0) { "微信未公开群聊滚动区域" }
            val beforeTop = page.rows.firstOrNull()?.tapTarget?.let(::bounds)?.top
            val x = bounds.centerX().toFloat()
            check(service.swipe(x, bounds.top + bounds.height() * 0.74f, x, bounds.top + bounds.height() * 0.29f)) {
                "群聊下滑被取消"
            }
            SystemClock.sleep(500)
            val after = await("下滑后无法读取微信通讯录群聊") { readDirectory() }
            check(!after.empty) { "群聊列表途中变空" }
            val sameRows = after.entries == page.entries
            val sameTop = after.rows.firstOrNull()?.tapTarget?.let(::bounds)?.top == beforeTop
            unchanged = if (sameRows && sameTop) unchanged + 1 else 0
            page = after
            if (unchanged >= 2) {
                val canScroll = page.list?.actionList?.any { it.id == Node.ACTION_SCROLL_FORWARD } == true
                check(page.hasFooter || !canScroll) { "微信仍显示可以下滑，请核对当前群聊列表" }
                returnToHome()
                return "directory_end"
            }
        }
        error("下滑后未确认下一群或列表底部")
    }

    private fun openDirectoryRow(row: DirectoryRow): Boolean {
        val box = bounds(row.tapTarget)
        if (!box.isEmpty && service.tapAt(box.exactCenterX(), box.exactCenterY())) return true
        return row.view.performAction(Node.ACTION_CLICK)
    }

    private fun readDirectory(): DirectoryPage? {
        val page = root() ?: return null
        if (composer(page) != null || has(page, "通讯录", "聊天信息", "聊天详情", "更多信息")) return null
        val toolbarTitle = nodes(page).firstOrNull {
            it.isVisibleToUser && labelMatches(it, "群聊") &&
                bounds(it).centerY() in 1..(bounds(page).bottom / 5)
        } ?: return null
        val list = nodes(page).firstOrNull {
            val type = it.className?.toString().orEmpty()
            it.isVisibleToUser && bounds(it).bottom > bounds(toolbarTitle).bottom &&
                (type.endsWith("RecyclerView") || type.endsWith("ListView") || it.collectionInfo != null)
        }
        if (has(page, "暂无群聊", "暂无保存的群聊", "没有群聊") ||
            (list != null && list.childCount == 0 && list.collectionInfo?.rowCount == 0)
        ) return DirectoryPage(list, emptyList(), true)
        if (list == null) return null

        val area = bounds(list)
        val minTitleLeft = area.left + area.width() / 10
        val footerRegex = Regex("^\\d+\\s*个群聊$")
        var hasFooter = false
        val rows = (0 until list.childCount).mapNotNull { list.getChild(it) }.mapNotNull { row ->
            if (!row.isVisibleToUser) return@mapNotNull null
            val rowTexts = nodes(row).filter { it.isVisibleToUser && !it.isEditable }
                .mapNotNull { n -> cleanLabel(n.text).takeIf(String::isNotEmpty)?.let { n to it } }
                .toList()
            if (rowTexts.any { footerRegex.matches(it.second) }) {
                hasFooter = true
                return@mapNotNull null
            }
            // Skip section headers (e.g. "群聊" at left=0) and pick the indented group title right of the avatar.
            val picked = rowTexts.lastOrNull { (n, _) -> bounds(n).left >= minTitleLeft }
                ?: rowTexts.lastOrNull { (_, t) -> t != "群聊" && t != "企业微信群聊" && !footerRegex.matches(t) }
                ?: return@mapNotNull null
            val (titleNode, title) = picked
            val titleBox = bounds(titleNode)
            val visibleHeight = minOf(titleBox.bottom, area.bottom) - maxOf(titleBox.top, area.top)
            if (visibleHeight < 60 || titleBox.centerY() !in (area.top + 1) until area.bottom) return@mapNotNull null
            val target = if (row.isClickable) row else nodes(row).firstOrNull { it.isClickable && it.isVisibleToUser }
                ?: titleNode
            val position = row.collectionItemInfo?.rowIndex?.takeIf { it >= 0 }
            DirectoryRow(GroupListEntry(title, position), target, titleNode)
        }.sortedBy { bounds(it.tapTarget).centerY() }
        return rows.takeIf { it.isNotEmpty() }?.let { DirectoryPage(list, it, false, hasFooter) }
    }

    private fun back() =
        service.performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK)

    private fun acceptFriend(command: Command): String {
        val home = openHome()
        check(pressControl(homeTab(home, "通讯录") ?: error("微信首页没有通讯录入口"))) { "无法打开通讯录" }
        val newFriendsEntry = await("未识别微信按钮 新的朋友/朋友推荐") {
            val page = root() ?: return@await null
            unique(page, "新的朋友")?.let { return@await it }
            val rec = nodes(page).firstOrNull { it.isVisibleToUser && labelMatches(it, "朋友推荐") } ?: return@await null
            val recBox = bounds(rec)
            val area = bounds(page)
            val below = nodes(page).filter { node ->
                val b = bounds(node)
                node.isVisibleToUser && b.top >= recBox.bottom - 8 && b.top < recBox.bottom + 280 &&
                    b.height() >= 80 && b.width() >= area.width() / 2 &&
                    !labelMatches(node, "朋友推荐", "仅聊天的朋友", "群聊")
            }.minByOrNull { bounds(it).top }
            below?.let { clickable(it) ?: it }
        }
        check(tapControl(newFriendsEntry)) { "无法打开新的朋友" }
        SystemClock.sleep(350)
        var nfTicks = 0
        val page = await("新的朋友列表未出现") {
            val cur = root() ?: return@await null
            // Must actually leave the bottom-tab 通讯录 page before inspecting 新的朋友 rows!
            if (homeTab(cur, "通讯录") != null) {
                nfTicks++
                if (nfTicks == 6 || nfTicks == 12) {
                    unique(cur, "新的朋友")?.let { tapControl(it) }
                }
                return@await null
            }
            cur.takeIf { has(it, "新的朋友", "添加朋友") && !has(it, "朋友验证") }
        }
        SystemClock.sleep(350)
        val freshPage = root() ?: page
        val requested = cleanLabel(command.contact)
        check(requested.isNotBlank() && requested != "新的朋友") { "缺少申请人身份" }
        val candidates = nodes(freshPage).filter { it.isVisibleToUser && labelMatches(it, "接受", "通过验证", "查看") }
            .toList()
        if (candidates.isEmpty()) {
            returnToHome()
            return "no_friend"
        }
        val button = candidates.filter { cleanLabel(friendName(it)) == requested }.singleOrNull()
            ?: error("申请人不符或不唯一，未点击")
        val fromDetails = labelMatches(button, "查看")
        val name = friendName(button) ?: error("无法核对新朋友昵称")
        check(pressControl(button)) { "无法打开好友验证" }
        var next = await("好友验证详情未出现") {
            root()?.takeIf {
                inChat(it, name, false) ||
                    (has(it, "通过朋友验证") && has(it, "完成")) ||
                    (has(it, name) && has(it, "通过验证", "通过朋友验证", "前往验证", "完成", "发消息", "添加到通讯录"))
            }
        }
        if (fromDetails && !has(next, "通过验证", "通过朋友验证", "前往验证", "添加到通讯录", "完成")) {
            error("未找到待通过的好友验证")
        }
        if (!has(next, "完成") && has(next, "前往验证", "通过验证", "通过朋友验证", "添加到通讯录")) {
            check(pressControl(unique(next, "前往验证", "通过验证", "通过朋友验证", "添加到通讯录") ?: error("无法识别好友确认按钮")))
            next = await("好友验证确认页未出现") {
                root()?.takeIf { has(it, "完成", "发消息") || inChat(it, name, false) }
            }
        }
        if (has(next, "完成")) {
            check(pressControl(unique(next, "完成") ?: error("好友确认按钮不唯一")))
            next = await("通过后未进入联系人详情") {
                root()?.takeIf { has(it, "发消息") || inChat(it, name, false) }
            }
        }
        if (!inChat(next, name, false)) {
            check(has(next, name) || hasTextContaining(next, name)) { "好友资料昵称已变化" }
            check(pressControl(unique(next, "发消息") ?: error("没有找到新朋友的发消息按钮")))
        }
        await("好友通过后未打开对应会话") { root()?.takeIf { inChat(it, name, false) } }
        remember(command, name)
        return "已通过好友并核对会话"
    }

    /**
     * P3/P4/P5: Process ONE unhandled group invite card from command.contact.
     * Exact ok=true details:  "joined:<群名>", "already:<群名>", "no_more_cards"
     * Exact ok=false details: "chat_not_found", "card_expired", "webview_blocked", "switch_missing", "timeout"
     */
    private fun joinGroupCard(command: Command): String {
        val contact = cleanLabel(command.contact)
        if (contact.isBlank()) {
            returnToHome()
            error("chat_not_found")
        }
        val deadline = SystemClock.elapsedRealtime() + command.timeoutMs.coerceIn(15_000L, 300_000L)
        fun checkDeadline() {
            if (SystemClock.elapsedRealtime() > deadline) {
                returnToHome()
                error("timeout")
            }
        }
        val handledSet = handledGroupCards.getOrPut(contact) { LinkedHashSet() }

        // Step 1: Enter source contact's 1-on-1 chat
        if (!openContactChatForJoin(contact, deadline)) {
            returnToHome()
            error("chat_not_found")
        }
        SystemClock.sleep(350)
        checkDeadline()

        // Step 2: Find next unhandled group invite card ("邀请你加入群聊")
        val picked = findNextInviteCard(handledSet, deadline)
        if (picked == null) {
            returnToHome()
            return "no_more_cards"
        }
        val (cardSig, cardNode) = picked
        android.util.Log.i("HidJoin", "invite card verified")

        // Step 3: Tap card & wait for WeChat WebView invite page to load
        check(tapControl(cardNode)) {
            returnToHome()
            "card_expired"
        }
        val expiredKeywords = listOf(
            "已过期", "已失效", "已满", "人数已达上限", "已撤回", "无法加入", "二维码已过期",
            "该群聊邀请", "邀请已过期", "暂不支持", "已解散", "被移出", "操作过于频繁"
        )
        val inviteWaitEnd = minOf(deadline, SystemClock.elapsedRealtime() + 14_000L)
        var pageState = ""
        while (SystemClock.elapsedRealtime() < inviteWaitEnd) {
            val cur = root()
            if (cur != null && composer(cur) == null) {
                if (service.listByText("进入群聊").isNotEmpty()) {
                    pageState = "already"
                    break
                }
                if (service.listByText("加入群聊").isNotEmpty()) {
                    pageState = "joinable"
                    break
                }
                if (expiredKeywords.any { service.listByText(it).isNotEmpty() }) {
                    pageState = "expired"
                    break
                }
            }
            SystemClock.sleep(260)
        }
        checkDeadline()
        if (pageState == "expired" || pageState.isEmpty()) {
            handledSet.add(cardSig)
            returnToHome()
            error("card_expired")
        }

        // Step 4: Read group name from invite page
        var groupName = extractInviteGroupName()

        // Step 5: Already in group vs click "加入群聊" via node-level clickByText
        if (pageState == "already") {
            handledSet.add(cardSig)
            returnToHome()
            return "already:$groupName"
        }

        val clicked = service.clickByText("加入群聊", minOf(8_000L, (deadline - SystemClock.elapsedRealtime()).coerceAtLeast(1_500L)))
        if (!clicked) {
            returnToHome()
            error("webview_blocked")
        }

        // Wait for transition into the joined group chat (verify composer appears)
        val enterEnd = minOf(deadline, SystemClock.elapsedRealtime() + 12_000L)
        var inJoinedChat = false
        while (SystemClock.elapsedRealtime() < enterEnd) {
            val cur = root()
            if (cur != null) {
                if (composer(cur) != null) {
                    inJoinedChat = true
                    val actual = chatTitle(cur)?.replace(Regex("[（(]\\d+[）)]$"), "")?.trim().orEmpty()
                    if (actual.isNotEmpty() && actual != contact) {
                        groupName = actual
                    }
                    break
                }
                if (expiredKeywords.any { service.listByText(it).isNotEmpty() }) {
                    handledSet.add(cardSig)
                    returnToHome()
                    error("card_expired")
                }
            }
            SystemClock.sleep(280)
        }
        checkDeadline()
        if (!inJoinedChat) {
            returnToHome()
            error("webview_blocked")
        }

        // Step 6: Open group chat settings ("聊天信息" / "···" top-right)
        var openedInfo = false
        val infoBtn = root()?.let { cur ->
            unique(cur, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")
        }
        if (infoBtn != null && pressControl(infoBtn)) {
            val infoEnd = minOf(deadline, SystemClock.elapsedRealtime() + 6_000L)
            while (SystemClock.elapsedRealtime() < infoEnd) {
                val cur = root()
                if (cur != null && composer(cur) == null &&
                    (has(cur, "聊天信息", "群聊名称", "查找聊天记录", "消息免打扰") || service.listByText("消息免打扰").isNotEmpty())
                ) {
                    openedInfo = true
                    break
                }
                SystemClock.sleep(250)
            }
        }
        checkDeadline()
        if (!openedInfo) {
            handledSet.add(cardSig)
            returnToHome()
            error("switch_missing")
        }

        // Step 7-9: Toggle switches in strict order: 消息免打扰 -> (optional 折叠该聊天) -> 保存到通讯录
        if (command.mute) {
            if (!ensureChatInfoSwitchOn("消息免打扰", deadline)) {
                handledSet.add(cardSig)
                returnToHome()
                error("switch_missing")
            }
            SystemClock.sleep(350)
        }
        if (command.collapse) {
            var collapseOk = ensureChatInfoSwitchOn("折叠该聊天", deadline)
            if (!collapseOk && command.mute) {
                ensureChatInfoSwitchOn("消息免打扰", deadline)
                SystemClock.sleep(450)
                collapseOk = ensureChatInfoSwitchOn("折叠该聊天", deadline)
            }
            if (!collapseOk) {
                handledSet.add(cardSig)
                returnToHome()
                error("switch_missing")
            }
            SystemClock.sleep(250)
        }
        if (command.saveContacts) {
            if (!ensureChatInfoSwitchOn("保存到通讯录", deadline)) {
                handledSet.add(cardSig)
                returnToHome()
                error("switch_missing")
            }
        }

        // Step 10: Mark handled, return to WeChat Home, report joined:<groupName>
        handledSet.add(cardSig)
        returnToHome()
        return "joined:$groupName"
    }

    private fun openContactChatForJoin(contact: String, deadline: Long): Boolean {
        val curNow = root()
        if (curNow != null && inChat(curNow, contact, false)) return true

        val home = openHome()
        homeTab(home, "微信")?.let {
            pressControl(it)
            SystemClock.sleep(260)
        }
        scrollHomeListToTop()
        SystemClock.sleep(250)

        val stripped = contact.replace(Regex("\\[[^\\]]{1,6}\\]"), "").trim()
        repeat(3) { turn ->
            if (SystemClock.elapsedRealtime() > deadline) return false
            val page = root() ?: return@repeat
            val area = bounds(page)
            val row = nodes(page).firstOrNull { n ->
                val t = cleanLabel(n.text)
                val b = bounds(n)
                n.isVisibleToUser && !n.isEditable &&
                    b.centerY() in (area.top + area.height() / 10)..(area.bottom * 7 / 8) &&
                    (t == contact || (stripped.length >= 2 && t.replace(Regex("\\[[^\\]]{1,6}\\]"), "").trim() == stripped))
            }
            if (row != null) {
                tapControl(clickable(row) ?: row)
                val end = minOf(deadline, SystemClock.elapsedRealtime() + 5_000L)
                while (SystemClock.elapsedRealtime() < end) {
                    if (root()?.let { inChat(it, contact, false) } == true) return true
                    SystemClock.sleep(200)
                }
            }
            if (turn < 2) {
                val x = area.centerX().toFloat()
                service.swipe(x, area.top + area.height() * 0.72f, x, area.top + area.height() * 0.30f)
                SystemClock.sleep(380)
            }
        }

        val home2 = openHome()
        val searchBtn = unique(home2, "搜索", "查找") ?: return false
        if (!pressControl(searchBtn)) return false
        SystemClock.sleep(400)
        val edit = root()?.let { p -> nodes(p).firstOrNull { it.isVisibleToUser && it.isEditable } } ?: return false
        val args = android.os.Bundle().apply {
            putCharSequence(Node.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, contact)
        }
        edit.performAction(Node.ACTION_SET_TEXT, args)
        SystemClock.sleep(800)
        val resultPage = root() ?: return false
        val area = bounds(resultPage)
        val hit = nodes(resultPage).firstOrNull { n ->
            val b = bounds(n)
            n.isVisibleToUser && !n.isEditable &&
                cleanLabel(n.text) == contact &&
                b.top > area.top + area.height() / 6 && b.bottom < area.bottom * 7 / 8
        } ?: return false
        tapControl(clickable(hit) ?: hit)
        val end = minOf(deadline, SystemClock.elapsedRealtime() + 5_000L)
        while (SystemClock.elapsedRealtime() < end) {
            if (root()?.let { inChat(it, contact, false) } == true) return true
            SystemClock.sleep(220)
        }
        return false
    }

    private fun findNextInviteCard(handledSet: Set<String>, deadline: Long): Pair<String, Node>? {
        fun scanVisible(): Pair<String, Node>? {
            val page = root() ?: return null
            val top = chatTop(page) ?: bounds(page).top
            val bottom = composer(page)?.let(::bounds)?.top ?: bounds(page).bottom
            val hits = service.listByText("邀请你加入群聊").filter { n ->
                val b = bounds(n)
                b.top >= top && b.bottom <= bottom
            }
            for (hit in hits) {
                val container = clickable(hit) ?: hit.parent ?: hit
                val cTexts = nodes(container).filter { it.isVisibleToUser && !it.isEditable }
                    .mapNotNull { cleanLabel(it.text).takeIf(String::isNotEmpty) }
                    .distinct()
                    .toList()
                val sig = cTexts.joinToString("|").ifBlank { "card@${bounds(container).top}" }
                if (sig !in handledSet) {
                    return sig to container
                }
            }
            return null
        }

        scanVisible()?.let { return it }
        repeat(4) {
            if (SystemClock.elapsedRealtime() > deadline) return null
            val page = root() ?: return null
            val area = bounds(page)
            val x = area.centerX().toFloat()
            service.swipe(x, area.top + area.height() * 0.30f, x, area.top + area.height() * 0.72f)
            SystemClock.sleep(450)
            scanVisible()?.let { return it }
        }
        return null
    }

    private fun extractInviteGroupName(): String {
        val page = root() ?: return "未知群聊"
        val area = bounds(page)
        val ignore = setOf(
            "加入群聊", "进入群聊", "群聊邀请", "确认加入群聊", "关闭", "返回", "更多",
            "该群聊人数较多，为减少新消息给你带来的打扰，建议谨慎加入。"
        )
        val candidates = nodes(page).filter { n ->
            val t = cleanLabel(n.text)
            val b = bounds(n)
            n.isVisibleToUser && !n.isEditable && t.length in 2..60 &&
                b.top > area.top + area.height() / 10 && b.bottom < area.top + area.height() * 2 / 3 &&
                t !in ignore &&
                !t.contains("邀请你加入") &&
                !t.contains("微信号") &&
                !Regex("^\\(?\\d+人?\\)?$").matches(t)
        }.sortedBy { bounds(it).top }.map { cleanLabel(it.text) }.distinct().toList()
        val raw = candidates.firstOrNull() ?: return "未知群聊"
        return raw.replace(Regex("[（(]\\d+[）)]$"), "").trim().ifBlank { raw }
    }

    private fun ensureChatInfoSwitchOn(label: String, deadline: Long): Boolean {
        fun findRowAndSwitch(): Pair<Node, Node>? {
            val page = root() ?: return null
            val width = bounds(page).width()
            val labelNode = service.listByText(label).firstOrNull() ?: return null
            val labelBox = bounds(labelNode)
            var container: Node? = labelNode.parent
            var row: Node? = null
            repeat(4) {
                val cur = container ?: return@repeat
                val b = bounds(cur)
                if (b.width() >= width * 2 / 3 && b.height() in 60..320) {
                    row = cur
                    return@repeat
                }
                container = cur.parent
            }
            val rowNode = row ?: labelNode.parent ?: return null
            val sw = nodes(rowNode).firstOrNull { n ->
                val cls = n.className?.toString().orEmpty()
                n.isVisibleToUser && (n.isCheckable || cls.endsWith("CheckBox") || cls.endsWith("Switch"))
            } ?: nodes(rowNode).filter { n ->
                val b = bounds(n)
                n.isVisibleToUser && n != labelNode && b.left > labelBox.right && b.width() in 40..280
            }.maxByOrNull { bounds(it).right }
            return if (sw != null) rowNode to sw else null
        }

        fun isSwitchOn(sw: Node): Boolean {
            if (sw.isChecked) return true
            val desc = cleanLabel(sw.contentDescription)
            val txt = cleanLabel(sw.text)
            return desc.contains("已开启") || desc.contains("已打开") || desc == "开" || txt == "已开启"
        }

        var pair = findRowAndSwitch()
        var scrollTry = 0
        while (pair == null && scrollTry < 5) {
            if (SystemClock.elapsedRealtime() > deadline) return false
            val page = root() ?: return false
            val area = bounds(page)
            val x = area.centerX().toFloat()
            service.swipe(x, area.top + area.height() * 0.74f, x, area.top + area.height() * 0.30f)
            SystemClock.sleep(420)
            pair = findRowAndSwitch()
            scrollTry++
        }
        if (pair == null) return false

        repeat(3) {
            if (SystemClock.elapsedRealtime() > deadline) return false
            val fresh = findRowAndSwitch() ?: return false
            val (rowNode, sw) = fresh
            if (isSwitchOn(sw)) return true
            if (!sw.performAction(Node.ACTION_CLICK)) {
                if (!tapControl(sw)) {
                    pressControl(rowNode)
                }
            }
            SystemClock.sleep(450)
            val verify = findRowAndSwitch()
            if (verify != null && isSwitchOn(verify.second)) return true
        }
        return findRowAndSwitch()?.let { isSwitchOn(it.second) } == true
    }

    private fun focusComposer(workflowId: Long): Node {
        val input = await("微信未返回目标会话或输入框已有草稿") {
            checkedChat(workflowId)?.let(::composer)?.takeIf { draft(it).isEmpty() }
        }
        if (!input.isFocused) {
            val target = bounds(input)
            if (!target.isEmpty) service.tapAt(target.exactCenterX(), target.exactCenterY())
            SystemClock.sleep(250)
            val refreshed = checkedChat(workflowId)?.let(::composer)
            if (refreshed?.isFocused != true) {
                (refreshed ?: input).performAction(Node.ACTION_FOCUS)
                click(refreshed ?: input)
            }
        }
        var retries = 0
        return await("微信输入框未获得焦点") {
            val cur = checkedChat(workflowId)?.let(::composer) ?: return@await null
            if (!cur.isFocused) {
                if (retries++ % 3 == 0) {
                    val box = bounds(cur)
                    if (!box.isEmpty) service.tapAt(box.exactCenterX(), box.exactCenterY())
                }
                return@await null
            }
            cur.takeIf { draft(it).isEmpty() }
        }
    }

    private fun ensureTurn36(command: Command) {
        if (followGuard36 != command.workflowId || groupChat || workflow < 0) return
        val latest = root() ?: error("核对第二条时页面不可见")
        val old = contact36 ?: error("会话未绑定")
        check(inChat(latest, recipient, false) && old.contact == recipient && service.notices.latestFor(old)) {
            "会话已变或有新来信，第二条未发送"
        }
        val now = visibleIncomingLabels(latest)
        if (now.isNotEmpty() && (now.lastOrNull() != incoming36.lastOrNull() ||
            (now.size > incoming36.size && now.take(incoming36.size) == incoming36))) {
            service.notices.addVisible(recipient, now.last(), classifyVisibleBody(now.last()))
            error("对方已补话，第二条未发送")
        }
    }

    private fun sendText(command: Command): String {
        ensureTurn36(command)
        val initial = await("无法定位目标微信会话的输入框") {
            checkedChat(command.workflowId)?.let(::composer)
        }
        if (draft(initial).isEmpty()) {
            SystemClock.sleep(400)
            val input = checkedChat(command.workflowId)?.let(::composer)
                ?: error("板子粘贴后微信会话已改变")
            if (draft(input).isEmpty()) {
                check(focusComposer(command.workflowId).performAction(Node.ACTION_PASTE)) {
                    "板子粘贴后输入框仍为空，手机补粘贴也失败"
                }
            }
        }
        val send = await("待发送文字与原文不一致，或未找到输入栏的发送按钮") {
            val page = checkedChat(command.workflowId) ?: return@await null
            val input = composer(page) ?: return@await null
            if (draft(input) != command.text) return@await null
            val area = bounds(input)
            val controls = nodes(page).filter { node ->
                if (!node.isVisibleToUser || !node.isEnabled || !labelMatches(node, "发送", "发送消息")) {
                    return@filter false
                }
                val box = bounds(node)
                box.centerX() > area.centerX() && box.centerY() in area.top..area.bottom
            }.map { clickable(it) ?: it }.distinct().toList()
            controls.singleOrNull()
        }
        ensureTurn36(command)
        val seen = if (!groupChat && !command.returnHome && contact36?.contact == recipient)
            root()?.let { visibleIncomingLabels(it) } else null
        check(pressControl(send)) { "微信未接受发送操作" }
        if (seen != null) {
            incoming36 = seen
            followGuard36 = command.workflowId
        }
        await("未确认微信清空输入框，请核对是否已发送") {
            checkedChat(command.workflowId)?.takeIf { composer(it)?.let(::draft)?.isEmpty() == true }
        }
        if (command.returnHome) returnToHome()
        if (command.workflowId == quickWorkflow) workflow = -1L
        return "微信发送后已确认清空输入框"
    }

    private fun tapControl(node: Node): Boolean {
        val box = bounds(node)
        val area = root()?.let(::bounds) ?: return click(node)
        if (!box.isEmpty && box.height() <= area.height() / 3 && service.tapAt(box.exactCenterX(), box.exactCenterY())) {
            return true
        }
        return click(node)
    }

    private fun pressControl(node: Node): Boolean {
        if (click(node)) return true
        val box = bounds(node)
        val area = root()?.let(::bounds) ?: return false
        if (box.isEmpty || box.height() > area.height() / 3) return false
        return service.tapAt(box.exactCenterX(), box.exactCenterY())
    }

    fun sendImage(command: Command, bytes: ByteArray, beforeSend: () -> Unit): String {
        check(checkedChat(command.workflowId) != null) { "发图前无法核对目标会话" }
        val info = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, info)
        check(info.outWidth > 0 && info.outHeight > 0) { "图片素材无法识别" }
        val suffix = when (info.outMimeType) {
            "image/png" -> "png"
            "image/webp" -> "webp"
            "image/jpeg" -> "jpg"
            else -> error("图片仅支持 JPG、PNG、WebP")
        }
        val album = "HID-" + UUID.randomUUID().toString().take(12)
        val resolver = service.contentResolver
        val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, "$album.$suffix")
            put(MediaStore.Images.Media.MIME_TYPE, info.outMimeType)
            put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/$album")
            put(MediaStore.Images.Media.IS_PENDING, 1)
        }) ?: error("无法把图片放入临时相册")
        var sendAttempted = false
        try {
            resolver.openOutputStream(uri)?.use { it.write(bytes) } ?: error("无法写入临时相册")
            resolver.update(uri, ContentValues().apply { put(MediaStore.Images.Media.IS_PENDING, 0) }, null, null)
            val page = checkedChat(command.workflowId) ?: error("打开相册前微信会话已切换")
            if (unique(page, "相册") == null) {
                val more = unique(page, "更多功能按钮，已折叠", "更多功能按钮,已折叠", "更多功能按钮", "更多功能", "添加更多功能", "加号", "+")
                    ?: error("微信聊天中未找到加号")
                check(pressControl(more)) { "无法展开微信聊天菜单" }
            }
            clickRequired("相册")
            val picker = await("未识别微信相册或相册权限未开启") {
                root()?.takeIf { composer(it) == null }?.let {
                    unique(it, "图片和视频", "图片与视频", "所有图片和视频", "最近项目", "最近照片", "全部")
                }
            }
            check(pressControl(picker)) { "无法打开相册列表" }
            val folder = await("微信相册未显示本次上传的图片") {
                root()?.takeIf { composer(it) == null }?.let { unique(it, album) }
            }
            check(tapControl(folder)) { "无法选择本次上传的相册" }
            fun selectedAlbum(pageNow: Node): Boolean =
                composer(pageNow) == null && has(pageNow, album)
            val photo = await("临时相册里未识别到唯一图片，请检查微信照片权限") {
                val current = root()?.takeIf(::selectedAlbum) ?: return@await null
                if (has(current, "发送(1)", "发送（1）")) return@await null
                val area = bounds(current)
                val photos = nodes(current).filter { node ->
                    val box = bounds(node)
                    node.isVisibleToUser && node.isEnabled &&
                        box.centerY() in (area.top + area.height() / 10)..(area.bottom - area.height() / 10) &&
                        (node.isCheckable || labelMatches(node, "未选中", "未选择", "选择图片", "选择照片"))
                }.map { clickable(it) ?: it }.distinct().toList()
                photos.singleOrNull()
            }
            check(pressControl(photo)) { "无法选中相册图片" }
            val send = await("相册未确认选中一张图片") {
                root()?.takeIf(::selectedAlbum)?.let { unique(it, "发送(1)", "发送（1）") }
            }
            beforeSend()
            val confirmedSend = root()?.takeIf(::selectedAlbum)?.let { unique(it, "发送(1)", "发送（1）") }
            check(confirmedSend != null && confirmedSend == send) { "相册或图片选择已变化" }
            sendAttempted = true
            check(pressControl(confirmedSend)) { "微信未接受图片发送操作" }
            await("未确认图片发送后返回目标会话，请核对微信群") { checkedChat(command.workflowId) }
            if (command.returnHome) returnToHome()
            return "已提交图片并返回目标会话"
        } finally {
            val delete = { runCatching { resolver.delete(uri, null, null) }; Unit }
            if (sendAttempted) Handler(Looper.getMainLooper()).postDelayed({ delete() }, 120_000) else delete()
        }
    }

    private fun sendNote(command: Command): String {
        val page = checkedChat(command.workflowId) ?: error("发送笔记前会话已改变")
        fun panelNodes(cur: Node, vararg labels: String): List<Node> {
            val pTop = composer(cur)?.let(::bounds)?.bottom ?: (bounds(cur).top + bounds(cur).height() / 2)
            return nodes(cur).filter {
                it.isVisibleToUser && !it.isEditable && labelMatches(it, *labels) && bounds(it).top >= pTop
            }.map { clickable(it) ?: it }.distinct().toList()
        }
        fun findBelowComposer(cur: Node, vararg labels: String): Node? =
            panelNodes(cur, *labels).firstOrNull()
        fun panelAnchor(cur: Node): Node? =
            findBelowComposer(cur, "相册", "拍摄", "视频通话", "位置", "红包", "转账", "语音输入", "名片", "文件", "卡券")
        fun isPanelOpen(cur: Node): Boolean =
            findBelowComposer(cur, "收藏") != null ||
                panelAnchor(cur) != null ||
                has(cur, "更多功能按钮，已展开", "更多功能按钮,已展开")
        fun openMorePanel() {
            val cur = root() ?: return
            if (isPanelOpen(cur)) return
            val more = unique(cur, "更多功能按钮，已折叠", "更多功能按钮,已折叠", "更多功能按钮", "更多功能", "添加更多功能", "加号", "+")
                ?: error("微信聊天中未找到加号")
            check(pressControl(more)) { "无法展开微信聊天菜单" }
            SystemClock.sleep(400)
        }
        // After sending a previous note, WeChat may return to the chat with the "+" drawer already open on Page 2.
        // Wait briefly for the drawer state to settle and NEVER click "更多功能按钮，已展开" (which collapses it into the keyboard).
        var fav: Node? = null
        repeat(4) { idx ->
            val cur = root()
            if (cur != null) {
                fav = findBelowComposer(cur, "收藏")
                if (fav != null || isPanelOpen(cur)) return@repeat
            }
            if (idx < 3) SystemClock.sleep(180)
        }
        if (fav == null) {
            openMorePanel()
            repeat(3) { turn ->
                if (fav != null) return@repeat
                repeat(if (turn == 0) 6 else 10) {
                    if (fav != null) return@repeat
                    val found = root()?.let { findBelowComposer(it, "收藏") }
                    if (found != null) {
                        fav = found
                        return@repeat
                    }
                    SystemClock.sleep(180)
                }
                if (fav != null) return@repeat
                if (turn < 2) {
                    val cur = root() ?: return@repeat
                    if (!isPanelOpen(cur)) {
                        // Never swipe over the soft keyboard; re-open the "+" panel instead.
                        openMorePanel()
                        return@repeat
                    }
                    val area = bounds(cur)
                    val anchor = panelAnchor(cur)?.let(::bounds)
                    val y = anchor?.exactCenterY() ?: (area.top + area.height() * 0.78f)
                    service.swipe(area.left + area.width() * 0.82f, y, area.left + area.width() * 0.18f, y)
                    SystemClock.sleep(450)
                }
            }
        }
        check(tapControl(fav ?: error("未识别微信按钮 收藏"))) { "微信按钮点击失败 收藏" }
        var favTicks = 0
        val selection = await("收藏发送页未出现") {
            val cur = root() ?: return@await null
            val ok = composer(cur) == null && (
                has(cur, "发送收藏", "我的收藏", "选择收藏") ||
                    (has(cur, "收藏") && (has(cur, "笔记", "最近使用", "全部收藏", "图片与视频") || hasTextContaining(cur, command.text)))
            )
            if (ok) return@await cur
            favTicks++
            if (favTicks == 8 || favTicks == 15) {
                findBelowComposer(cur, "收藏")?.let { tapControl(it) }
            }
            null
        }
        unique(selection, "笔记")?.let { check(pressControl(it)) { "不能切换到收藏笔记" } }
        SystemClock.sleep(300)
        val wantTitle = cleanLabel(command.text)
        fun findNoteNode(pageNow: Node): Node? {
            val topCutoff = bounds(pageNow).top + bounds(pageNow).height() / 7
            val candidates = nodes(pageNow).filter {
                it.isVisibleToUser && !it.isEditable && bounds(it).top >= topCutoff
            }.toList()
            val exact = candidates.filter { cleanLabel(it.text) == wantTitle }
                .minByOrNull { bounds(it).top }
            if (exact != null) return clickable(exact) ?: exact
            val prefix = candidates.filter { cleanLabel(it.text).startsWith(wantTitle) }
                .minByOrNull { bounds(it).top }
            if (prefix != null) return clickable(prefix) ?: prefix
            val partial = candidates.filter { cleanLabel(it.text).contains(wantTitle) }
                .minByOrNull { bounds(it).top }
            return partial?.let { clickable(it) ?: it }
        }
        var note: Node? = null
        repeat(4) { scrollTurn ->
            repeat(if (scrollTurn == 0) 10 else 6) {
                val found = root()?.takeIf { composer(it) == null }?.let(::findNoteNode)
                if (found != null) {
                    note = found
                    return@repeat
                }
                SystemClock.sleep(180)
            }
            if (note != null) return@repeat
            if (scrollTurn < 3) {
                val area = root()?.let(::bounds) ?: return@repeat
                val x = area.centerX().toFloat()
                service.swipe(x, area.top + area.height() * 0.78f, x, area.top + area.height() * 0.28f)
                SystemClock.sleep(450)
            }
        }
        check(tapControl(note ?: error("收藏中找不到同名笔记「$wantTitle」，请核对标题"))) { "无法选择这条收藏笔记" }
        val shortTitle = wantTitle.take(8)
        val confirm = await("发送确认页无法同时核对收件人和笔记标题") {
            root()?.takeIf {
                has(it, "发送给", "发送给:", "发送给：") &&
                    (has(it, recipient) || hasTextContaining(it, recipient)) &&
                    (has(it, wantTitle) || hasTextContaining(it, shortTitle))
            }
        }
        check(pressControl(unique(confirm, "发送") ?: error("笔记确认页没有唯一发送按钮"))) { "微信未接受笔记发送动作" }
        await("笔记确认弹窗未关闭，请人工确认笔记") {
            root()?.takeUnless { has(it, "发送给", "发送给:", "发送给：") }
        }
        repeat(3) {
            if (checkedChat(command.workflowId) != null) {
                if (command.returnHome) returnToHome()
                return "已从微信收藏发送笔记"
            }
            SystemClock.sleep(350)
            if (checkedChat(command.workflowId) != null) {
                if (command.returnHome) returnToHome()
                return "已从微信收藏发送笔记"
            }
            if (root()?.let { has(it, "发送收藏", "我的收藏", "选择收藏") } == true) {
                back()
                SystemClock.sleep(450)
            }
        }
        await("未确认微信返回目标会话，请人工确认笔记") {
            checkedChat(command.workflowId)?.takeUnless { has(it, "发送给", "发送给:", "发送给：") }
        }
        if (command.returnHome) returnToHome()
        return "已从微信收藏发送笔记"
    }

    private fun selectChats(home: Node) {
        val tab = homeTab(home, "微信") ?: error("缺少微信会话入口")
        check(pressControl(tab)) { "未能选中微信会话列表" }
        SystemClock.sleep(350)
        scrollHomeListToTop()
        await("未核实微信会话列表，暂停本机任务") {
            val page = root() ?: return@await null
            val wx = homeTab(page, "微信") ?: return@await null
            val area = bounds(page)
            val title = nodes(page).any {
                it.isVisibleToUser && bounds(it).centerY() < area.top + area.height() / 7 &&
                    cleanLabel(it.text).matches(Regex("微信([（(][0-9]+[+]?[）)])?"))
            }
            page.takeIf {
                (wx.isSelected || title) && homeTab(page, "通讯录") != null &&
                listOf("通讯录", "发现", "我").none { name -> homeTab(page, name)?.isSelected == true } &&
                nodes(page).any { node ->
                    val type = node.className?.toString().orEmpty()
                    node.isVisibleToUser && bounds(node).height() > area.height()/2 &&
                        (type.endsWith("ListView") || type.endsWith("RecyclerView"))
                }
            }
        }
    }

    private fun returnToHome() {
        workflow = -1L
        lastWorkflowEndAt = SystemClock.elapsedRealtime()
        repeat(6) {
            val page = root() ?: error("未识别微信页面，无法恢复首页")
            val wxTab = homeTab(page, "微信")
            if (wxTab != null && homeTab(page, "通讯录") != null) {
                selectChats(page)
                lastWorkflowEndAt = SystemClock.elapsedRealtime()
                return
            }
            val area = bounds(page)
            val backButton = nodes(page).filter {
                val box = bounds(it)
                it.isVisibleToUser && labelMatches(it, "返回", "返回上一页", "返回按钮", "关闭") &&
                    box.centerX() < area.left + area.width() / 4 &&
                    box.centerY() < area.top + area.height() / 4
            }.map { clickable(it) ?: it }.distinct().singleOrNull()
            if (backButton == null || !pressControl(backButton)) {
                back()
            }
            SystemClock.sleep(500)
        }
        lastWorkflowEndAt = SystemClock.elapsedRealtime()
        error("未确认微信会话列表")
    }

    /** Scroll WeChat Home chat list cleanly back to top without pulling down Mini Programs. */
    private fun scrollHomeListToTop() {
        repeat(5) {
            val cur = root() ?: return
            if (homeTab(cur, "微信") == null || homeTab(cur, "通讯录") == null) return
            val area = bounds(cur)
            val list = nodes(cur).firstOrNull {
                val type = it.className?.toString().orEmpty()
                it.isVisibleToUser && bounds(it).height() > area.height() / 2 &&
                    (type.endsWith("ListView") || type.endsWith("RecyclerView"))
            } ?: return
            if (list.actionList.none { it.id == Node.ACTION_SCROLL_BACKWARD }) return
            if (!list.performAction(Node.ACTION_SCROLL_BACKWARD)) return
            SystemClock.sleep(260)
        }
    }

    /** When WeChat is already open, it may show no Android notification for that conversation. */
    fun scanVisibleInbox() {
        if (busy.get()) return
        val page = root() ?: return
        if (composer(page) != null && chatTop(page) != null) {
            // Never fire phantom duplicates from an open chat while our own workflow is active
            // (between hid_paste / send_text / send_note, keyboard popups hide the newest bubble and expose older ones).
            if (workflow != -1L || SystemClock.elapsedRealtime() - lastWorkflowEndAt < 3000L) return
            val title = chatTitle(page) ?: return
            if (Regex("[（(]\\d+[）)]$").containsMatchIn(title) || (groupChat && recipient == title)) return
            val allVisible = visibleIncomingLabels(page)
            val label = allVisible.lastOrNull() ?: return
            if (observedChat != title) {
                observedChat = title
                lastVisible = label
                seenIncomingInChat.clear()
                seenIncomingInChat.addAll(allVisible)
                return
            }
            if (label != lastVisible && label !in seenIncomingInChat) {
                val kind = classifyVisibleBody(label)
                service.notices.addVisible(title, label, kind)
            }
            seenIncomingInChat.addAll(allVisible)
            lastVisible = label
            return
        }
        observedChat = ""
        lastVisible = ""
        seenIncomingInChat.clear()
        scanHomeInbox(page)
    }

    private fun classifyVisibleBody(label: String): String = when {
        WeChatNotices.isSystemNotice(label) -> "system"
        label.startsWith("[笔记]") || label.startsWith("[收藏笔记]") || label.contains("[笔记]") -> "note"
        label == "[语音]" || label.startsWith("[语音]") -> "voice"
        WeChatNotices.face(label) -> "text"
        WeChatNotices.sticker(label) || label in listOf("[图片]", "[照片]", "[视频]") -> "image"
        Regex("^\\[[^\\]]+\\]$").matches(label) || label.startsWith("[语音通话]") || label.startsWith("[视频通话]") ||
            label.startsWith("[链接]") || label.startsWith("[文件]") || label.startsWith("[转账]") ||
            label.startsWith("[红包]") || label.startsWith("[位置]") || label.startsWith("[名片]") ||
            label.startsWith("[聊天记录]") || label.startsWith("[小程序]") -> "unknown"
        else -> "text"
    }

    private fun scanHomeInbox(page: Node) {
        val wxTab = homeTab(page, "微信") ?: return
        val contactsTab = homeTab(page, "通讯录") ?: return
        val area = bounds(page)
        val badgeRegex = Regex("^(\\d+|99\\+)$")
        // Detect pending friend requests via red numeric badge on the bottom "通讯录" tab.
        val cBox = bounds(contactsTab)
        val friendBadgeText = nodes(page).firstOrNull { n ->
            val b = bounds(n)
            val t = cleanLabel(n.text)
            n.isVisibleToUser && !n.isEditable && badgeRegex.matches(t) &&
                b.centerY() >= area.top + area.height() * 3 / 4 &&
                b.centerY() in cBox.top..cBox.bottom &&
                b.centerX() in cBox.centerX()..(cBox.centerX() + area.width() / 10)
        }?.let { cleanLabel(it.text) }
        if (friendBadgeText != null) {
            if (!activeFriendBadge) {
                activeFriendBadge = true
                android.util.Log.i("HidScan", "home contacts badge=$friendBadgeText -> friend request")
                service.notices.addVisible("新的朋友", "请求添加你为朋友", "friend", friendBadgeText)
            }
        } else {
            activeFriendBadge = false
        }
        val list = nodes(page).firstOrNull {
            val type = it.className?.toString().orEmpty()
            it.isVisibleToUser && bounds(it).height() > area.height() / 2 &&
                (type.endsWith("ListView") || type.endsWith("RecyclerView"))
        } ?: return
        val ignored = setOf("公众号", "服务号", "腾讯新闻", "折叠的聊天", "微信团队", "文件传输助手", "微信支付", "群发助手", "微信运动")
        val timeRegex = Regex("^(刚刚|昨天|前天|周[一二三四五六日天]|星期[一二三四五六日天]|(凌晨|早上|上午|中午|下午|晚上)?\\d{1,2}:\\d{2}|\\d+月\\d+日|\\d{4}年.*)$")
        val groupSenderPrefix = Regex("^.{1,32}[:：]\\s")
        val currentUnreads = HashSet<String>()
        val nowElapsed = SystemClock.elapsedRealtime()
        val doPeriodicFullScan = !homeBaselineReady || (nowElapsed - lastFullScanAt >= 60_000L)
        if (doPeriodicFullScan) lastFullScanAt = nowElapsed
        val lastOut = Prefs(service).lastOutbound.trim()
        for (i in 0 until list.childCount) {
            runCatching {
            val row = list.getChild(i) ?: return@runCatching
            if (!row.isVisibleToUser) return@runCatching
            val rowBox = bounds(row)
            if (rowBox.height() < 80 || rowBox.bottom <= area.top || rowBox.top >= area.bottom) return@runCatching
            val rowNodes = nodes(row).filter { it.isVisibleToUser && !it.isEditable }.toList()
            val texts = rowNodes
                .mapNotNull { n -> cleanLabel(n.text).takeIf(String::isNotEmpty)?.let { n to it } }
            val timeText = texts.firstOrNull { (_, t) -> timeRegex.matches(t) }?.second.orEmpty()
            val rightTexts = texts.filter { (n, t) ->
                bounds(n).left >= area.left + area.width() / 6 && !timeRegex.matches(t)
            }.sortedBy { bounds(it.first).top }
            if (rightTexts.size < 2) return@runCatching
            val contact = rightTexts.first().second
            val preview = rightTexts.last().second
            if (contact in ignored || Regex("[（(]\\d+[）)]$").containsMatchIn(contact)) return@runCatching
            if (Regex("^\\[\\d+条\\]").containsMatchIn(preview) || groupSenderPrefix.containsMatchIn(preview) ||
                preview.contains("@所有人") || preview.contains("[有人@我]") || preview.contains("[群公告]")) return@runCatching
            // W31-03: Detect visible mute-bell icon on WeChat home row and never trigger AI on muted rows.
            val rowMuted = rowNodes.any { n ->
                val desc = cleanLabel(n.contentDescription)
                val resId = n.viewIdResourceName.orEmpty().lowercase()
                desc.contains("免打扰") || desc.contains("静音") || desc.contains("勿扰") ||
                    resId.contains("mute") || resId.contains("silent")
            }
            if (rowMuted) {
                android.util.Log.i("HidDiag", "home_muted_row_skipped")
                return@runCatching
            }

            val numericBadge = texts.firstOrNull { (n, t) ->
                badgeRegex.matches(t) && bounds(n).centerX() < area.left + area.width() / 4
            }?.second
            // Only trust explicit accessibility unread descriptions (never match arbitrary unlabeled ImageView/View
            // near the avatar, which can false-trigger on muted-chat red dots or WeChat 8.0.x avatar badges).
            val hasExplicitUnread = numericBadge == null && rowNodes.any { n ->
                val desc = cleanLabel(n.contentDescription)
                (desc.contains("未读") || desc.contains("新消息")) && !desc.contains("免打扰")
            }
            val isTickle = preview.contains("拍了拍") && !preview.startsWith("你拍了拍") && !preview.startsWith("我拍了拍")
            val snapVal = "$timeText|$preview"
            val prevSnap = lastHomeRowSnapshot[contact]
            val changedInFullScan = homeBaselineReady && doPeriodicFullScan &&
                prevSnap != null && prevSnap != snapVal &&
                !WeChatNotices.isSystemNotice(preview) &&
                (lastOut.isEmpty() || !preview.startsWith(lastOut.take(16)))
            lastHomeRowSnapshot[contact] = snapVal

            val badgeText = when {
                numericBadge != null -> numericBadge
                hasExplicitUnread -> "unread"
                isTickle -> "tickle"
                changedInFullScan -> "scan"
                else -> return@runCatching
            }
            val rowKey = "$contact\n$badgeText\n$timeText\n$preview"
            currentUnreads.add(rowKey)
            if (rowKey !in activeHomeUnreads) {
                val kind = classifyVisibleBody(preview)
                android.util.Log.i("HidScan", "unread_item_detected")
                service.notices.addVisible(contact, preview, kind, "$badgeText|$timeText")
            }
            }
        }
        homeBaselineReady = true
        activeHomeUnreads.clear()
        activeHomeUnreads.addAll(currentUnreads)
    }

    private fun visibleIncomingLabels(page: Node): List<String> {
        val top = (chatTop(page) ?: return emptyList())
        val bottom = composer(page)?.let(::bounds)?.top ?: return emptyList()
        val width = bounds(page).right
        val voiceRegex = Regex("^\\d+[\"\u201d\u2033]$")
        return nodes(page).asSequence().filter { it.isVisibleToUser && !it.isEditable }
            .filter { node ->
                val box = bounds(node)
                box.top > top && box.bottom <= bottom && incomingBounds(node, width) &&
                    box.width() in 12..(width * 3 / 4) &&
                    (node.className?.toString() == "android.widget.TextView" ||
                        node.contentDescription?.toString()?.contains("语音") == true)
            }
            .mapNotNull { node ->
                val txt = cleanLabel(node.text)
                val desc = cleanLabel(node.contentDescription)
                when {
                    labelMatches(node, "收藏", "笔记") || txt == "笔记" || desc.contains("笔记") -> node to "[笔记]"
                    voiceRegex.matches(txt) || desc.contains("语音") -> node to "[语音]"
                    txt.isNotBlank() -> node to txt
                    else -> null
                }
            }
            .sortedBy { bounds(it.first).bottom }
            .map { it.second }
            .toList()
    }

    private fun newestIncoming(page: Node): String? =
        visibleIncomingLabels(page).lastOrNull()

    private fun homeTab(page: Node, name: String): Node? {
        val area = bounds(page)
        return nodes(page).filter { node ->
            node.isVisibleToUser && bounds(node).centerY() in (area.top + area.height() * 3 / 4)..area.bottom &&
                listOf(node.text, node.contentDescription).any { value ->
                    val label = value?.toString().orEmpty().trim()
                    label == name || label.startsWith("$name,") || label.startsWith("$name，") ||
                        label.startsWith("$name ") || label.startsWith("${name}(")
                }
        }.map { clickable(it) ?: it }.distinct().maxByOrNull { bounds(it).centerY() }
    }

    /** Short description of what the accessibility service sees, appended to errors for diagnosis. */
    private fun describeScreen(): String {
        val active = service.rootInActiveWindow
        val pkg = active?.packageName?.toString() ?: "无窗口"
        val page = root() ?: return "当前前台:$pkg"
        val area = bounds(page)
        val all = nodes(page).take(600).toList()
        return "前台:$pkg 窗口${area.width()}x${area.height()} 元素${all.size}"
    }

    private fun openHome(): Node {
        val launch = service.packageManager.getLaunchIntentForPackage(packageName) ?: error("手机未安装微信")
        var backs = 0
        repeat(10) {
            if (root() == null) {
                // Even attempts go through our own foreground trampoline, odd ones launch WeChat directly.
                if (it % 2 == 0) {
                    service.startActivity(Intent(service, LaunchActivity::class.java)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS)
                        .putExtra(LaunchActivity.EXTRA_PACKAGE, packageName))
                } else {
                    service.startActivity(Intent(launch).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
                SystemClock.sleep(1200)
            }
            val page = root()
            if (page == null) {
                SystemClock.sleep(400)
                return@repeat
            }
            val contacts = homeTab(page, "通讯录")
            if (contacts != null && (homeTab(page, "微信") != null || homeTab(page, "发现") != null)) return page
            val area = bounds(page)
            val backButton = nodes(page).filter {
                val box = bounds(it)
                it.isVisibleToUser && labelMatches(it, "返回", "返回上一页", "返回按钮", "关闭") &&
                    box.centerX() < area.left + area.width() / 4 &&
                    box.centerY() < area.top + area.height() / 4
            }.map { clickable(it) ?: it }.distinct().singleOrNull()
            if (backs >= 6) error("未识别微信首页，请将微信设为简体中文并打开首页（" + describeScreen() + "）")
            backs++
            if (backButton == null || !pressControl(backButton)) {
                // Unknown WeChat page: use the system Back key instead of giving up.
                check(back()) { "无法回到微信首页（" + describeScreen() + "）" }
            }
            SystemClock.sleep(500)
        }
        error("微信未处于前台，请先解锁并打开微信（" + describeScreen() + "）")
    }

    private fun friendName(button: Node): String? {
        var row = button.parent
        repeat(4) {
            val container = row ?: return null
            val own = bounds(button)
            val candidates = nodes(container).filter {
                it.isVisibleToUser && it.className?.toString() == "android.widget.TextView" &&
                    !it.text.isNullOrBlank() && !labelMatches(it, "接受", "通过验证", "查看") &&
                    bounds(it).right < own.left && bounds(it).top in (own.top - 75)..own.centerY()
            }.map { it.text.toString().trim() }.distinct().toList()
            if (candidates.isNotEmpty()) return candidates.first()
            row = container.parent
        }
        return null
    }

    private fun remember(command: Command, contact: String, group: Boolean = false) {
        recipient = contact
        groupChat = group
        workflow = command.workflowId
        observedChat = contact
        val labels = root()?.let(::visibleIncomingLabels).orEmpty()
        seenIncomingInChat.clear()
        seenIncomingInChat.addAll(labels)
        lastVisible = labels.lastOrNull().orEmpty()
    }

    fun canCapture(workflowId: Long): Boolean =
        checkedChat(workflowId) != null

    fun quickPasteContact(): String = await("请打开微信聊天并点一下空白输入框") {
        root()?.let(::currentQuickContact)
    }

    private fun currentQuickContact(page: Node): String? {
        val input = composer(page) ?: return null
        if (!input.isFocused || draft(input).isNotEmpty()) return null
        if (!has(page, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")) return null
        return chatTitle(page)?.takeIf { it.isNotBlank() }
    }

    private fun checkedChat(id: Long): Node? =
        root()?.takeIf { id == workflow && recipient.isNotBlank() &&
            (if (quickWorkflow == id) composer(it) != null && chatTitle(it) == recipient else inChat(it, recipient, groupChat, allowHiddenTitle = true)) }

    private fun cleanLabel(raw: CharSequence?): String =
        raw?.toString().orEmpty().replace('\u00a0', ' ').replace('\u2005', ' ').trim()

    private fun inChat(page: Node, expected: String, group: Boolean, allowHiddenTitle: Boolean = false): Boolean {
        if (composer(page) == null) return false
        if (has(page, "发送收藏", "我的收藏", "选择收藏")) return false
        val want = cleanLabel(expected)
        if (want.isBlank()) return false
        val title = chatTitle(page)
        val groupSuffix = Regex("[（(]\\d+[）)]$")
        if (group) {
            if (title == null) {
                return (directoryWorkflow < 0 || workflow != directoryWorkflow) && has(page, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")
            }
            val actual = cleanLabel(title.replace(groupSuffix, ""))
            val matches = actual == want ||
                (actual.endsWith("...") && want.startsWith(actual.removeSuffix("..."))) ||
                (actual.endsWith("…") && want.startsWith(actual.removeSuffix("…"))) ||
                (want.endsWith("...") && actual.startsWith(want.removeSuffix("..."))) ||
                (want.endsWith("…") && actual.startsWith(want.removeSuffix("…")))
            return if (directoryWorkflow >= 0 && workflow == directoryWorkflow) actual == want else matches
        }
        if (title == null && allowHiddenTitle) {
            // After sending multiple tall Favorite note cards on WeChat 8.0.70, incoming avatars may scroll off-screen.
            return has(page, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")
        }
        return title != null && title == want && !groupSuffix.containsMatchIn(title)
    }

    private fun isAnyUnsendableGroupChat(page: Node): Boolean {
        if (composer(page) != null) return false
        return nodes(page).any { node ->
            val t = cleanLabel(node.text)
            node.isVisibleToUser && (
                t.contains("已退出的群聊") || t.contains("无法在已退出") ||
                t.contains("全员禁言") || t.contains("已被禁言") ||
                t.contains("已被移出") || t.contains("已被移除") ||
                t.contains("群聊已解散") || t.contains("无法发送消息") ||
                t.contains("不再是群成员")
            )
        }
    }

    private fun chatTop(page: Node): Int? =
        chatHeader(page)?.let(::bounds)?.bottom
            ?: unique(page, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")?.let(::bounds)?.bottom

    private fun chatTitle(page: Node): String? {
        chatHeader(page)?.let { return cleanLabel(it.text).takeIf(String::isNotEmpty) }
        // WeChat 8.0.70 private chat toolbar hides the title TextView; infer from left incoming avatars or added banner.
        val top = chatTop(page) ?: return null
        val bottom = composer(page)?.let(::bounds)?.top ?: return null
        val width = bounds(page).right
        val avatars = nodes(page).filter { node ->
            val box = bounds(node)
            val desc = cleanLabel(node.contentDescription)
            node.isVisibleToUser && desc.endsWith("头像") && desc.length > 2 &&
                box.top >= top && box.bottom <= bottom && box.left < width / 4
        }.map { cleanLabel(it.contentDescription).removeSuffix("头像").trim() }
            .filter(String::isNotEmpty).distinct().toList()
        if (avatars.size == 1) return avatars.single()
        val added = nodes(page).mapNotNull { node ->
            val box = bounds(node)
            val txt = cleanLabel(node.text)
            if (node.isVisibleToUser && box.top >= top && box.bottom <= bottom) {
                Regex("^你已添加了(.+?)[，,]").find(txt)?.groupValues?.get(1)?.trim()
            } else null
        }.distinct().toList()
        return added.singleOrNull()
    }

    private fun chatHeader(page: Node): Node? {
        val area = bounds(page)
        val info = unique(page, "聊天信息", "聊天详情", "更多聊天信息", "更多信息")
        val toolbar = info?.let(::bounds)
        if (toolbar != null) {
            val candidates = nodes(page).filter {
                val box = bounds(it)
                it.isVisibleToUser && cleanLabel(it.text).isNotEmpty() && !it.isEditable &&
                    box.centerX() in (area.left + area.width() / 4)..(area.right - area.width() / 4) &&
                    box.centerY() in area.top..(area.top + area.height() / 6) &&
                    kotlin.math.abs(box.centerY() - toolbar.centerY()) <= toolbar.height().coerceAtLeast(16) / 2 &&
                    it.className?.toString() == "android.widget.TextView"
            }.distinctBy { cleanLabel(it.text) }.toList()
            return candidates.filter { Regex("[（(][0-9]+[）)]$").containsMatchIn(cleanLabel(it.text)) }
                .singleOrNull() ?: candidates.singleOrNull()
        }
        // Half-screen chat modal (WeChat 8.0.70 Quick Reply): close button at left, title centered on the same row.
        val modalClose = nodes(page).filter {
            val box = bounds(it)
            it.isVisibleToUser && it.isClickable &&
                box.centerX() in area.left..(area.left + area.width() / 5) &&
                box.centerY() in (area.top + area.height() / 6)..(area.top + area.height() / 2) &&
                box.width() in 30..(area.width() / 4) && box.height() in 30..(area.height() / 8)
        }.minByOrNull { bounds(it).top }?.let(::bounds)
        if (modalClose != null) {
            val modalCandidates = nodes(page).filter {
                val box = bounds(it)
                it.isVisibleToUser && cleanLabel(it.text).isNotEmpty() && !it.isEditable &&
                    box.centerX() in (area.left + area.width() / 4)..(area.right - area.width() / 4) &&
                    kotlin.math.abs(box.centerY() - modalClose.centerY()) <= modalClose.height().coerceAtLeast(48) &&
                    it.className?.toString() == "android.widget.TextView"
            }.distinctBy { cleanLabel(it.text) }.toList()
            if (modalCandidates.isNotEmpty()) {
                return modalCandidates.filter { Regex("[（(][0-9]+[）)]$").containsMatchIn(cleanLabel(it.text)) }
                    .singleOrNull() ?: modalCandidates.singleOrNull()
            }
        }
        val fallback = nodes(page).filter {
            val box = bounds(it)
            it.isVisibleToUser && cleanLabel(it.text).isNotEmpty() && !it.isEditable &&
                box.centerX() in (area.left + area.width() / 4)..(area.right - area.width() / 4) &&
                box.centerY() in area.top..(area.top + area.height() / 6) &&
                it.className?.toString() == "android.widget.TextView"
        }.distinctBy { cleanLabel(it.text) }.toList()
        return fallback.filter { Regex("[（(][0-9]+[）)]$").containsMatchIn(cleanLabel(it.text)) }
            .singleOrNull() ?: fallback.singleOrNull()
    }

    private fun incomingText(page: Node, body: String): Boolean {
        val width = bounds(page).right
        val top = chatTop(page) ?: return false
        val bottom = composer(page)?.let(::bounds)?.top ?: return false
        val want = cleanLabel(body)
        return nodes(page).any {
            val box = bounds(it)
            val txt = cleanLabel(it.text).ifBlank { cleanLabel(it.contentDescription) }
            val matches = txt == want ||
                (want.endsWith("...") && txt.startsWith(want.removeSuffix("..."))) ||
                (want.endsWith("…") && txt.startsWith(want.removeSuffix("…")))
            it.isVisibleToUser && !it.isEditable && matches &&
                incomingBounds(it, width) && box.top >= top && box.bottom <= bottom
        }
    }

    private fun incomingBounds(node: Node, width: Int): Boolean {
        var current: Node? = node
        repeat(4) {
            val item = current ?: return@repeat
            val box = bounds(item)
            if (box.width() in 12 until (width * 9 / 10) && box.right > width * 83 / 100) return false
            current = item.parent
        }
        return bounds(node).left in (width / 14)..(width / 4)
    }

    private fun root(): Node? {
        service.rootInActiveWindow?.takeIf { it.packageName?.toString() == packageName && hasContent(it) }?.let { return it }
        // Fall back to the largest WeChat application window (the active one may be a popup or overlay).
        return runCatching {
            service.windows.filter { it.type == android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION }
                .mapNotNull { it.root }
                .filter { it.packageName?.toString() == packageName }
                .maxByOrNull { val r = bounds(it); r.width().toLong() * r.height() }
        }.getOrNull() ?: service.rootInActiveWindow?.takeIf { it.packageName?.toString() == packageName }
    }

    private fun hasContent(page: Node): Boolean {
        val r = bounds(page)
        if (r.height() < 600) return false
        return nodes(page).take(400).any { !it.text.isNullOrBlank() || !it.contentDescription.isNullOrBlank() }
    }
    private fun bounds(node: Node): Rect = Rect().also(node::getBoundsInScreen)
    private fun composer(page: Node): Node? = nodes(page).filter { it.isVisibleToUser && it.isEditable }.singleOrNull()
    private fun draft(input: Node): String = if (input.isShowingHintText) "" else input.text?.toString().orEmpty()

    private fun setText(node: Node, value: String): Boolean =
        node.performAction(Node.ACTION_SET_TEXT, android.os.Bundle().apply {
            putCharSequence(Node.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, value)
        })

    private fun nodes(root: Node): Sequence<Node> = sequence {
        val queue = ArrayDeque<Node>()
        queue.add(root)
        var seen = 0
        while (queue.isNotEmpty() && seen++ < 2000) {
            val node = queue.removeFirst()
            yield(node)
            for (i in 0 until node.childCount) node.getChild(i)?.let { queue.addLast(it) }
        }
    }

    private fun labelMatches(node: Node, vararg labels: String): Boolean =
        node.text?.toString()?.trim() in labels || node.contentDescription?.toString()?.trim() in labels

    private fun has(page: Node, vararg names: String) =
        nodes(page).any { it.isVisibleToUser && labelMatches(it, *names) }

    private fun hasTextContaining(page: Node, needle: String): Boolean {
        val want = cleanLabel(needle)
        if (want.isEmpty()) return false
        return nodes(page).any {
            it.isVisibleToUser && (cleanLabel(it.text).contains(want) || cleanLabel(it.contentDescription).contains(want))
        }
    }

    private fun unique(page: Node, vararg names: String): Node? {
        val matching = nodes(page).filter { it.isVisibleToUser && labelMatches(it, *names) }.toList()
        return matching.mapNotNull(::clickable).distinct().singleOrNull()
            ?: matching.singleOrNull()
    }

    private fun clickable(node: Node): Node? {
        var current: Node? = node
        repeat(5) {
            val item = current ?: return null
            if (item.isClickable && item.isEnabled) return item
            current = item.parent
        }
        return null
    }

    private fun click(node: Node): Boolean = clickable(node)?.performAction(Node.ACTION_CLICK) == true

    private fun clickRequired(vararg names: String) {
        val node = await("未识别微信按钮 " + names.joinToString("/")) { root()?.let { unique(it, *names) } }
        check(pressControl(node)) { "微信按钮点击失败 " + names.first() }
    }

    private fun <T : Any> await(message: String, find: () -> T?): T {
        repeat(22) {
            find()?.let { return it }
            SystemClock.sleep(180)
        }
        error(message)
    }
}
