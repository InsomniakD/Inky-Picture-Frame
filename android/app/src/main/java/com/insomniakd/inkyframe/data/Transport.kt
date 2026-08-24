package com.insomniakd.inkyframe.data

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothSocket
import android.content.Context
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.InputStream
import java.io.OutputStream
import java.lang.reflect.Method
import java.net.InetSocketAddress
import java.net.Socket

/**
 * A connection to the frame. Wi-Fi and Bluetooth differ only in how the byte
 * stream is opened; everything above this interface is identical, which is what
 * makes "Bluetooth only" a real choice rather than a degraded one.
 */
interface Transport : Closeable {
    val input: InputStream
    val output: OutputStream
    val label: String
}

/** Which way the app should reach a frame. */
enum class TransportKind { WIFI, BLUETOOTH, AUTO }

class WifiTransport(
    host: String,
    port: Int,
    connectTimeoutMs: Int = 5_000,
    readTimeoutMs: Int = 30_000,
) : Transport {

    private val socket = Socket().apply {
        tcpNoDelay = true
        soTimeout = readTimeoutMs
        connect(InetSocketAddress(host, port), connectTimeoutMs)
    }

    override val input: InputStream = BufferedInputStream(socket.getInputStream())
    override val output: OutputStream = BufferedOutputStream(socket.getOutputStream())
    override val label: String = "wifi:$host:$port"

    override fun close() {
        runCatching { socket.close() }
    }
}

/**
 * RFCOMM over classic Bluetooth.
 *
 * Not BLE: a GATT link would take minutes to move a 100 KB photo, whereas
 * RFCOMM manages it in seconds. The frame listens on a fixed channel rather
 * than advertising an SDP record, because a Pi Zero's BlueZ SDP registration is
 * fragile enough that pinning the channel is the more reliable of the two.
 */
class BluetoothTransport(
    context: Context,
    macAddress: String,
    channel: Int = DEFAULT_CHANNEL,
) : Transport {

    companion object {
        const val DEFAULT_CHANNEL = 3

        /**
         * The adapter, via BluetoothManager.
         *
         * BluetoothAdapter.getDefaultAdapter() has been deprecated since API 31;
         * going through the system service is the supported route and is why
         * these calls need a Context at all.
         */
        fun adapterFor(context: Context): BluetoothAdapter? =
            runCatching {
                context.getSystemService(BluetoothManager::class.java)?.adapter
            }.getOrNull()

        @SuppressLint("MissingPermission")
        fun isAvailable(context: Context): Boolean =
            runCatching { adapterFor(context)?.isEnabled == true }.getOrDefault(false)
    }

    private val socket: BluetoothSocket = openSocket(context, macAddress, channel)

    override val input: InputStream = BufferedInputStream(socket.inputStream)
    override val output: OutputStream = BufferedOutputStream(socket.outputStream)
    override val label: String = "bt:$macAddress"

    override fun close() {
        runCatching { socket.close() }
    }
}

private val SPP_UUID: java.util.UUID =
    java.util.UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")

/**
 * Open and connect an RFCOMM socket to [macAddress] on [channel].
 *
 * A function rather than an init block so the permission suppression has
 * somewhere to attach: the caller is responsible for holding BLUETOOTH_CONNECT,
 * which the UI checks before it ever gets here.
 */
@SuppressLint("MissingPermission")
private fun openSocket(context: Context, macAddress: String, channel: Int): BluetoothSocket {
    val adapter = BluetoothTransport.adapterFor(context)
        ?: throw IllegalStateException("this device has no Bluetooth adapter")
    val device = adapter.getRemoteDevice(macAddress)

    // createRfcommSocketToServiceRecord() resolves the channel through SDP,
    // which the frame does not reliably publish. The hidden createRfcommSocket()
    // takes the channel directly. It is not public API, so fall back to the
    // documented route when the reflective call is unavailable.
    val socket = try {
        val factory: Method = device.javaClass
            .getMethod("createRfcommSocket", Int::class.javaPrimitiveType)
        factory.invoke(device, channel) as BluetoothSocket
    } catch (_: Exception) {
        device.createRfcommSocketToServiceRecord(SPP_UUID)
    }

    runCatching { adapter.cancelDiscovery() }   // discovery cripples throughput
    socket.connect()
    return socket
}
