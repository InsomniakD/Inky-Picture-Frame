package com.insomniakd.inkyframe.data

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothSocket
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
    macAddress: String,
    channel: Int = DEFAULT_CHANNEL,
) : Transport {

    companion object {
        const val DEFAULT_CHANNEL = 3

        @SuppressLint("MissingPermission")
        fun isAvailable(): Boolean =
            runCatching { BluetoothAdapter.getDefaultAdapter()?.isEnabled == true }
                .getOrDefault(false)
    }

    private val socket: BluetoothSocket

    init {
        @SuppressLint("MissingPermission")
        val adapter = BluetoothAdapter.getDefaultAdapter()
            ?: throw IllegalStateException("this device has no Bluetooth adapter")
        val device = adapter.getRemoteDevice(macAddress)

        // createRfcommSocketToServiceRecord() resolves the channel via SDP, which
        // the frame does not reliably publish. The hidden createRfcommSocket()
        // takes the channel directly. It is not public API, so fall back to the
        // documented route if the reflective call is unavailable.
        socket = try {
            val factory: Method = device.javaClass
                .getMethod("createRfcommSocket", Int::class.javaPrimitiveType)
            factory.invoke(device, channel) as BluetoothSocket
        } catch (_: Exception) {
            device.createRfcommSocketToServiceRecord(SPP_UUID)
        }

        @SuppressLint("MissingPermission")
        runCatching { adapter.cancelDiscovery() }   // discovery cripples throughput
        socket.connect()
    }

    override val input: InputStream = BufferedInputStream(socket.inputStream)
    override val output: OutputStream = BufferedOutputStream(socket.outputStream)
    override val label: String = "bt:$macAddress"

    override fun close() {
        runCatching { socket.close() }
    }
}

private val SPP_UUID: java.util.UUID =
    java.util.UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
