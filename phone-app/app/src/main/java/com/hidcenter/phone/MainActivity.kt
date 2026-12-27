package com.hidcenter.phone

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

class MainActivity : AppCompatActivity() {
    private val refresher = object : Runnable {
        override fun run() {
            paint()
            window.decorView.postDelayed(this, 2000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        val ver = runCatching { packageManager.getPackageInfo(packageName, 0).versionName }.getOrNull().orEmpty()
        if (ver.isNotBlank()) {
            requireViewById<TextView>(R.id.title).text = "HID 手机端 v$ver"
        }
        val prefs = Prefs(this)
        requireViewById<EditText>(R.id.baseUrl).setText(prefs.baseUrl)
        requireViewById<EditText>(R.id.token).setText(prefs.token)
        if (Build.VERSION.SDK_INT >= 33) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        requireViewById<Button>(R.id.save).setOnClickListener {
            val address = requireViewById<EditText>(R.id.baseUrl)
            val rawAddress = address.text.toString().trim()
            val parsed = rawAddress.toHttpUrlOrNull()
            if (parsed == null || parsed.host in setOf("localhost", "127.0.0.1", "0.0.0.0", "::1") ||
                parsed.username.isNotEmpty() || parsed.password.isNotEmpty() || parsed.query != null ||
                parsed.fragment != null) {
                address.error = "请输入手机能访问的中控地址，含 http:// 或 https://"
                return@setOnClickListener
            }
            val token = requireViewById<EditText>(R.id.token)
            if (token.text.isBlank()) {
                token.error = "请填写设备的手机令牌"
                return@setOnClickListener
            }
            prefs.baseUrl = parsed.toString()
            prefs.token = token.text.toString()
            prefs.lastError = ""
            prefs.consecutiveFailures = 0
            prefs.pauseReason = ""
            prefs.pauseUntilMs = 0L
            runCatching {
                startForegroundService(Intent(this, WorkerService::class.java))
            }.onFailure { exc ->
                prefs.running = false
                prefs.lastError = "启动后台服务失败：${exc.message ?: exc.javaClass.simpleName}"
            }
            paint()
        }
        requireViewById<Button>(R.id.stop).setOnClickListener {
            prefs.running = false
            stopService(Intent(this, WorkerService::class.java))
            paint()
        }
        requireViewById<Button>(R.id.access).setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        requireViewById<Button>(R.id.battery).setOnClickListener {
            val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
            intent.data = Uri.parse("package:$packageName")
            runCatching { startActivity(intent) }.onFailure {
                runCatching { startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        window.decorView.post(refresher)
    }

    override fun onPause() {
        window.decorView.removeCallbacks(refresher)
        super.onPause()
    }

    private fun paint() {
        val prefs = Prefs(this)
        val power = getSystemService(PowerManager::class.java)
        val battery = if (power?.isIgnoringBatteryOptimizations(packageName) == true) "已忽略电池优化" else "仍受电池优化"
        val access = if (HidAccessibilityService.instance != null) "无障碍已开" else "无障碍未开"
        val remainSec = ((prefs.pauseUntilMs - System.currentTimeMillis()) / 1000L).coerceAtLeast(0L)
        val run = when {
            !prefs.running -> "未运行"
            prefs.pauseReason.isNotBlank() && remainSec > 0L -> "自动冷却中（约 ${remainSec}s 后自动恢复，点「保存并开始」可立即恢复）"
            prefs.pauseReason.isNotBlank() -> "正在自动恢复…"
            else -> "运行中"
        }
        requireViewById<TextView>(R.id.status).text = listOf(
            run,
            access,
            battery,
            prefs.pauseReason,
            prefs.lastAction,
            prefs.lastError,
        ).filter { it.isNotBlank() }.joinToString("\n")
    }
}
