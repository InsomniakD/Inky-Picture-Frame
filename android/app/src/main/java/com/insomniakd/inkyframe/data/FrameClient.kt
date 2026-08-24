package com.insomniakd.inkyframe.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * The typed command surface, one method per command the frame understands.
 *
 * Every call opens a connection, does its work and closes it. That sounds
 * wasteful, but the frame is only awake in short bursts and may vanish
 * mid-conversation when the Witty Pi cuts power; a long-lived connection would
 * spend most of its life broken. Reconnecting costs milliseconds on Wi-Fi.
 */
class FrameClient(
    private val frame: Frame,
    private val context: Context,
    private val connect: (Context, Frame) -> Transport = ::openTransport,
) {

    class RemoteException(message: String) : Exception(message)

    data class Reply(val result: Map<String, Any?>, val payload: ByteArray)

    private suspend fun call(
        cmd: String,
        args: Protocol.Json.Obj = Protocol.Json.Obj(emptyMap()),
        payload: ByteArray = ByteArray(0),
        signed: Boolean = true,
    ): Reply = withContext(Dispatchers.IO) {
        connect(context, frame).use { transport ->
            val request = Protocol.Request(cmd = cmd, args = args, payload = payload)
            Protocol.write(transport.output, Protocol.encode(request, if (signed) frame.secret else null))
            val response = Protocol.decode(transport.input)
                ?: throw RemoteException("the frame closed the connection without replying")
            if (!response.ok) {
                throw RemoteException(response.error ?: "the frame refused the request")
            }
            Reply(response.result, response.payload)
        }
    }

    /** Liveness probe. Unsigned, so it also works before pairing. */
    suspend fun ping(): Boolean =
        runCatching { call("ping", signed = false) }.isSuccess

    suspend fun status(): FrameStatus = FrameStatus.from(call("status.get").result)

    suspend fun listPhotos(): PhotoLibrary = PhotoLibrary.from(call("photo.list").result)

    suspend fun thumbnail(name: String): ByteArray =
        call("photo.thumb", Protocol.obj("name" to Protocol.str(name))).payload

    suspend fun photo(name: String): ByteArray =
        call("photo.get", Protocol.obj("name" to Protocol.str(name))).payload

    suspend fun addPhoto(
        name: String,
        jpeg: ByteArray,
        showNow: Boolean = false,
        position: Int? = null,
    ): String {
        val args = LinkedHashMap<String, Protocol.Json>()
        args["name"] = Protocol.str(name)
        if (showNow) args["show"] = Protocol.Json.Bool(true)
        if (position != null) args["position"] = Protocol.num(position)
        val reply = call("photo.add", Protocol.Json.Obj(args), jpeg)
        return reply.result["name"]?.toString() ?: name
    }

    suspend fun deletePhotos(names: List<String>): List<String> {
        val reply = call("photo.delete", Protocol.obj("names" to Protocol.arr(names)))
        @Suppress("UNCHECKED_CAST")
        return (reply.result["removed"] as? List<Any?>)?.map { it.toString() } ?: emptyList()
    }

    suspend fun reorder(names: List<String>): List<String> {
        val reply = call("photo.reorder", Protocol.obj("names" to Protocol.arr(names)))
        @Suppress("UNCHECKED_CAST")
        return (reply.result["order"] as? List<Any?>)?.map { it.toString() } ?: emptyList()
    }

    suspend fun show(name: String): String? =
        call("photo.show", Protocol.obj("name" to Protocol.str(name)))
            .result["current"]?.toString()

    suspend fun next(): String? = call("display.next").result["current"]?.toString()

    suspend fun previous(): String? = call("display.previous").result["current"]?.toString()

    suspend fun setMode(mode: String): String? =
        call("display.mode", Protocol.obj("mode" to Protocol.str(mode)))
            .result["mode"]?.toString()

    suspend fun clean() { call("display.clean") }

    suspend fun setSaturation(value: Double) {
        call("display.saturation", Protocol.obj("value" to Protocol.real(value)))
    }

    suspend fun stayAwake(minutes: Int = 10) {
        call("power.stay_awake", Protocol.obj("minutes" to Protocol.num(minutes)))
    }

    suspend fun reboot() { call("power.reboot") }
    suspend fun shutdown() { call("power.shutdown") }
    suspend fun sleepNow() { call("power.sleep") }
    suspend fun restartService() { call("power.restart_service") }

    suspend fun checkForUpdate(): UpdateInfo = UpdateInfo.from(call("update.check").result)

    suspend fun applyUpdate(version: String? = null): Map<String, Any?> {
        val args = if (version == null) Protocol.Json.Obj(emptyMap())
        else Protocol.obj("version" to Protocol.str(version))
        return call("update.apply", args).result
    }
}

/** Open whichever transport this frame is configured for, with a fallback. */
fun openTransport(context: Context, frame: Frame): Transport = when (frame.transport) {
    TransportKind.WIFI -> WifiTransport(frame.host ?: error("no address known"), frame.port)
    TransportKind.BLUETOOTH ->
        BluetoothTransport(context, frame.btMac ?: error("no Bluetooth address known"))
    TransportKind.AUTO -> {
        // Prefer Wi-Fi: far quicker, and it does not need the frame paired at
        // the OS level. Fall back to Bluetooth when it is not reachable, which
        // is the common case away from home.
        val host = frame.host
        if (host != null) {
            runCatching { WifiTransport(host, frame.port) as Transport }.getOrElse { wifiError ->
                val mac = frame.btMac
                    ?: throw wifiError
                BluetoothTransport(context, mac)
            }
        } else {
            BluetoothTransport(context, frame.btMac ?: error("this frame has no known address"))
        }
    }
}
