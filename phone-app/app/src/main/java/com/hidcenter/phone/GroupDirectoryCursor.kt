package com.hidcenter.phone

internal data class GroupListEntry(val name: String, val position: Int?)

internal class GroupDirectoryCursor {
    private var page = emptyList<GroupListEntry>()
    private var offset = 0
    private var next = 0
    private var expectedSequence = 1

    fun select(entries: List<GroupListEntry>, sequence: Int): Int? {
        check(sequence == expectedSequence) { "中控与手机的通讯录进度不一致" }
        check(entries.isNotEmpty()) { "页面没有可读的群聊条目" }
        val indexed = entries.map { it.position }
        val indexedStart = indexed.first()?.takeIf {
            indexed.withIndex().all { (i, position) -> position == it + i }
        }
        val newOffset = when {
            page.isEmpty() -> {
                check(indexedStart == null || indexedStart == 0) { "群聊列表没有从顶部开始" }
                0
            }
            entries == page -> offset
            indexedStart != null && page.first().position == offset -> indexedStart
            else -> {
                val matches = (0 until page.size).filter { start ->
                    val size = minOf(entries.size, page.size - start)
                    size >= 2 && page.subList(start, start + size).map { it.name } ==
                        entries.take(size).map { it.name }
                }
                check(matches.size == 1) { "下滑后无法确认群聊顺序，请检查群名和当前页面" }
                offset + matches.single()
            }
        }
        check(newOffset >= offset && newOffset <= next) { "微信群聊列表位置发生变化" }
        val overlapStart = maxOf(offset, newOffset)
        val overlapEnd = minOf(offset + page.size, newOffset + entries.size)
        for (index in overlapStart until overlapEnd) {
            check(page[index - offset].name == entries[index - newOffset].name) { "群聊顺序已变化" }
        }
        page = entries
        offset = newOffset
        return (next - offset).takeIf { it in entries.indices }
    }

    fun opened() {
        next++
        expectedSequence++
    }

    fun skipped() {
        next++
    }
}
