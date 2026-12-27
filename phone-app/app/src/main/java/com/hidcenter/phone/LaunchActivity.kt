package com.hidcenter.phone

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/**
 * Transparent trampoline. Some ROMs (e.g. Motorola) block an accessibility service from
 * starting another app while the phone sits on the launcher, but allow it to start its own
 * activity. This activity is then in the foreground and may open WeChat itself.
 */
class LaunchActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val target = intent.getStringExtra(EXTRA_PACKAGE)
        val launch = target?.let { packageManager.getLaunchIntentForPackage(it) }
        if (launch != null) {
            startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED))
        }
        finish()
        overridePendingTransition(0, 0)
    }

    companion object {
        const val EXTRA_PACKAGE = "package"
    }
}
