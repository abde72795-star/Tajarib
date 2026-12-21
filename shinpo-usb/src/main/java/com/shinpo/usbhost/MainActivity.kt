package com.shinpo.usbhost

import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbManager
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

class MainActivity : Activity() {
    private lateinit var usb: UsbManager
    private lateinit var output: TextView
    private var connection: UsbDeviceConnection? = null
    private val actionPermission = "com.shinpo.usbhost.USB_PERMISSION"

    private val permissionReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action != actionPermission) return
            val device = if (Build.VERSION.SDK_INT >= 33) {
                intent.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableExtra(UsbManager.EXTRA_DEVICE)
            }
            if (device == null) {
                report("لم يصل كائن USB بعد منح الإذن.")
                return
            }
            if (intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)) {
                inspectAndOpen(device)
            } else {
                report("رفض Android إذن USB. لم يتم إرسال أي بيانات.")
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        usb = getSystemService(Context.USB_SERVICE) as UsbManager
        window.statusBarColor = 0xFF0B0A14.toInt()
        window.navigationBarColor = 0xFF0B0A14.toInt()
        output = TextView(this).apply {
            textSize = 15f
            setTextColor(0xFFECE8FA.toInt())
            setPadding(20, 18, 20, 18)
            text = "Shinpo USB RAM Test\n\nهذا الإصدار يفحص اتصال USB فقط. لا يكتب NOR ولا يرسل FDL أو أوامر فلاش."
        }
        val scan = Button(this).apply {
            text = "فحص اتصال الهاتف"
            setOnClickListener { scanDevices() }
        }
        val close = Button(this).apply {
            text = "إغلاق اتصال USB"
            setOnClickListener {
                connection?.close()
                connection = null
                report("أُغلق اتصال USB. لم تُرسل أوامر إلى الهاتف.")
            }
        }
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(16, 24, 16, 16)
            setBackgroundColor(0xFF0B0A14.toInt())
            addView(scan)
            addView(close)
            addView(ScrollView(this@MainActivity).apply { addView(output) },
                LinearLayout.LayoutParams(-1, 0, 1f))
        }
        setContentView(content)
        val filter = IntentFilter(actionPermission)
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(permissionReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(permissionReceiver, filter)
        }
        scanDevices()
    }

    private fun scanDevices() {
        connection?.close()
        connection = null
        val devices = usb.deviceList.values.toList()
        if (devices.isEmpty()) {
            report("لم يُكتشف أي جهاز USB.\n\nاستخدم وصلة USB-C OTG في S21+، ثم صِل B310E في وضع Download Mode والبطارية منزوعـة وفق دليل الجهاز.")
            return
        }
        val target = devices.firstOrNull { it.vendorId == TARGET_VID && it.productId == TARGET_PID }
        if (target == null) {
            val list = devices.joinToString("\n\n") { describe(it) }
            report("اكتُشفت أجهزة USB، لكن لم يظهر جهاز Spreadtrum المتوقع 1782:4D00.\n\n$list\n\nلن يتم إرسال أي بيانات.")
            return
        }
        report("تم العثور على جهاز Spreadtrum المتوقع. نطلب إذن USB لقراءة واجهاته فقط.\n\n" + describe(target))
        if (usb.hasPermission(target)) inspectAndOpen(target) else {
            val pending = PendingIntent.getBroadcast(
                this, 0, Intent(actionPermission).setPackage(packageName),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            usb.requestPermission(target, pending)
        }
    }

    private fun inspectAndOpen(device: UsbDevice) {
        val conn = usb.openDevice(device)
        if (conn == null) {
            report("تم منح الإذن لكن تعذر فتح USB. افصل الكابل وأعد توصيله، ثم أعد الفحص.")
            return
        }
        var bulkIn = 0
        var bulkOut = 0
        val details = StringBuilder()
        for (i in 0 until device.interfaceCount) {
            val intf = device.getInterface(i)
            details.append("واجهة ").append(i).append(": class=0x")
                .append(intf.interfaceClass.toString(16))
                .append(", endpoints=").append(intf.endpointCount).append('\n')
            for (e in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(e)
                details.append("  endpoint ").append(ep.address.toString(16))
                    .append(if (ep.direction == UsbConstants.USB_DIR_IN) " IN" else " OUT")
                    .append(" type=").append(ep.type).append('\n')
                if (ep.type == UsbConstants.USB_ENDPOINT_XFER_BULK) {
                    if (ep.direction == UsbConstants.USB_DIR_IN) bulkIn++ else bulkOut++
                }
            }
        }
        connection = conn
        report(
            "اتصال USB فُتح بنجاح.\n\nVID:PID = %04X:%04X\nواجهات: %d\nBulk IN: %d\nBulk OUT: %d\n\n%s\n\nالنتيجة: اكتشاف وفتح USB فقط. لم يُرسل أي نقل bulk، ولم تُحمّل FDL، ولم تُكتب NOR."
                .format(device.vendorId, device.productId, device.interfaceCount, bulkIn, bulkOut, details)
        )
    }

    private fun describe(d: UsbDevice): String =
        "USB " + "%04X:%04X".format(d.vendorId, d.productId) +
            " — " + d.deviceName + ", interfaces=" + d.interfaceCount

    private fun report(message: String) {
        output.text = "Shinpo USB RAM Test\n\n$message"
    }

    override fun onDestroy() {
        connection?.close()
        connection = null
        try { unregisterReceiver(permissionReceiver) } catch (_: IllegalArgumentException) { }
        super.onDestroy()
    }

    companion object {
        private const val TARGET_VID = 0x1782
        private const val TARGET_PID = 0x4D00
    }
}
