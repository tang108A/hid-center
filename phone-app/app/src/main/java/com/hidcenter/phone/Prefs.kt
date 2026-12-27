package com.hidcenter.phone

import android.content.Context

class Prefs(context: Context) {
    private val box = context.getSharedPreferences("hid-phone", Context.MODE_PRIVATE)

    var baseUrl: String
        get() = box.getString("base", "") ?: ""
        set(value) = box.edit().putString("base", value.trim().trimEnd('/')).apply()

    var token: String
        get() = box.getString("token", "") ?: ""
        set(value) = box.edit().putString("token", value.trim()).apply()

    var running: Boolean
        get() = box.getBoolean("running", false)
        set(value) = box.edit().putBoolean("running", value).apply()

    var lastError: String
        get() = box.getString("error", "") ?: ""
        set(value) = box.edit().putString("error", value.take(300)).apply()

    var lastAction: String
        get() = box.getString("action", "") ?: ""
        set(value) = box.edit().putString("action", value.take(300)).apply()

    var lastInbox: String
        get() = box.getString("inbox", "") ?: ""
        set(value) = box.edit().putString("inbox", value.take(300)).apply()

    var lastOutbound: String
        get() = box.getString("outbound", "") ?: ""
        set(value) = box.edit().putString("outbound", value.take(80)).apply()

    var consecutiveFailures: Int
        get() = box.getInt("consecutive_failures", 0)
        set(value) = box.edit().putInt("consecutive_failures", value.coerceAtLeast(0)).apply()

    var pauseReason: String
        get() = box.getString("pause_reason", "") ?: ""
        set(value) = box.edit().putString("pause_reason", value.take(300)).apply()

    var pauseUntilMs: Long
        get() = box.getLong("pause_until_ms", 0L)
        set(value) = box.edit().putLong("pause_until_ms", value.coerceAtLeast(0L)).apply()
}
