package com.hidcenter.phone

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        val prefs = Prefs(context)
        if (!prefs.running) return
        runCatching {
            context.startForegroundService(Intent(context, WorkerService::class.java))
        }.onFailure { exc ->
            Log.w("HidBoot", "boot startForegroundService blocked: ${exc.javaClass.simpleName}: ${exc.message}")
            prefs.lastError = "开机自启被系统拦截，请手动打开APP点击「保存并开始」"
        }
    }
}
