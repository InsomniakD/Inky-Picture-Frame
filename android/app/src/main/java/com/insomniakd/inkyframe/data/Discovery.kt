package com.insomniakd.inkyframe.data

import android.content.Context
import android.net.wifi.WifiManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException

/**
 * Finds frames on the local network with a UDP broadcast.
 *
 * Not mDNS: Android's NSD implementation is inconsistent across vendors, and
 * timing matters here — the frame is awake for a couple of minutes at a time, so
 * discovery has to succeed in the first second or two, not eventually.
 *
 * The probe and the reply carry nothing secret. A reply only says "a frame
 * called X is at this address"; without the pairing secret that is useless.
 */
object Discovery {

    private const val PORT = 45454
    private val PROBE = "INKY-DISCOVER-1".toByteArray(Charsets.US_ASCII)

    suspend fun find(
        context: Context,
        timeoutMs: Int = 2_500,
        rounds: Int = 3,
    ): List<DiscoveredFrame> = withContext(Dispatchers.IO) {
        val wifi = context.applicationContext
            .getSystemService(Context.WIFI_SERVICE) as? WifiManager
        // Some devices drop inbound broadcast traffic unless a multicast lock
        // is held, even though this is a plain subnet broadcast.
        val lock = wifi?.createMulticastLock("inky-discovery")?.apply {
            setReferenceCounted(true)
            runCatching { acquire() }
        }

        val found = LinkedHashMap<String, DiscoveredFrame>()
        try {
            DatagramSocket().use { socket ->
                socket.broadcast = true
                socket.soTimeout = 400

                val broadcast = InetAddress.getByName("255.255.255.255")
                val deadline = System.currentTimeMillis() + timeoutMs

                repeat(rounds) {
                    runCatching {
                        socket.send(DatagramPacket(PROBE, PROBE.size, broadcast, PORT))
                    }
                    val buffer = ByteArray(1024)
                    while (System.currentTimeMillis() < deadline) {
                        val packet = DatagramPacket(buffer, buffer.size)
                        try {
                            socket.receive(packet)
                        } catch (_: SocketTimeoutException) {
                            break
                        }
                        parse(packet)?.let { found[it.host] = it }
                    }
                }
            }
        } finally {
            runCatching { lock?.release() }
        }
        found.values.toList()
    }

    private fun parse(packet: DatagramPacket): DiscoveredFrame? {
        val text = String(packet.data, 0, packet.length, Charsets.UTF_8)
        val map = runCatching { MiniJson.parseObject(text) }.getOrNull() ?: return null
        if (map["service"] != "inky-picture-frame") return null
        return DiscoveredFrame(
            name = map["name"]?.toString() ?: "Frame",
            host = packet.address.hostAddress ?: return null,
            port = (map["port"] as? Number)?.toInt() ?: 8765,
            version = map["version"]?.toString() ?: "?",
        )
    }
}
