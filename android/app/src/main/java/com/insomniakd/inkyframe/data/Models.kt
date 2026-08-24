package com.insomniakd.inkyframe.data

import android.net.Uri
import kotlinx.serialization.Serializable

/** A frame this phone has been paired with. */
@Serializable
data class Frame(
    val id: String,
    val name: String,
    val secret: String,
    val host: String? = null,
    val port: Int = 8765,
    val btMac: String? = null,
    val transport: TransportKind = TransportKind.AUTO,
    val lastSeen: Long = 0L,
) {
    companion object {
        /**
         * Parse the QR shown on the frame:
         * `inky://pair?n=<name>&h=<host>&p=<port>&b=<mac>&s=<secret>`
         *
         * Returns null for anything that is not one of our pairing links, so a
         * stray QR in the camera's view is ignored rather than half-accepted.
         */
        fun fromPairingUri(raw: String): Frame? {
            val uri = runCatching { Uri.parse(raw) }.getOrNull() ?: return null
            if (uri.scheme != "inky" || uri.host != "pair") return null
            val secret = uri.getQueryParameter("s")?.takeIf { it.isNotBlank() } ?: return null
            val name = uri.getQueryParameter("n")?.takeIf { it.isNotBlank() } ?: "Frame"
            val host = uri.getQueryParameter("h")?.takeIf { it.isNotBlank() }
            val mac = uri.getQueryParameter("b")?.takeIf { it.isNotBlank() }
            val port = uri.getQueryParameter("p")?.toIntOrNull() ?: 8765
            if (host == null && mac == null) return null
            return Frame(
                // The secret identifies the frame uniquely; hashing it avoids
                // keeping a second copy around as an id.
                id = Protocol.sha256Hex(secret.toByteArray()).take(16),
                name = name,
                secret = secret,
                host = host,
                port = port,
                btMac = mac,
            )
        }
    }
}

/** One photo on the frame. */
data class Photo(
    val name: String,
    val index: Int,
    val width: Int,
    val height: Int,
    val bytes: Long,
    val added: Long,
) {
    companion object {
        fun from(map: Map<String, Any?>) = Photo(
            name = map["name"]?.toString().orEmpty(),
            index = (map["index"] as? Number)?.toInt() ?: 0,
            width = (map["w"] as? Number)?.toInt() ?: 0,
            height = (map["h"] as? Number)?.toInt() ?: 0,
            bytes = (map["bytes"] as? Number)?.toLong() ?: 0L,
            added = (map["added"] as? Number)?.toLong() ?: 0L,
        )
    }
}

data class PhotoLibrary(
    val mode: String,
    val current: String?,
    val count: Int,
    val photos: List<Photo>,
) {
    companion object {
        fun from(map: Map<String, Any?>): PhotoLibrary {
            @Suppress("UNCHECKED_CAST")
            val raw = map["photos"] as? List<Map<String, Any?>> ?: emptyList()
            return PhotoLibrary(
                mode = map["mode"]?.toString() ?: "sequential",
                current = map["current"]?.toString()?.takeIf { it != "null" },
                count = (map["count"] as? Number)?.toInt() ?: raw.size,
                photos = raw.map { Photo.from(it) },
            )
        }
    }
}

data class FrameStatus(
    val version: String,
    val photos: Int,
    val current: String?,
    val mode: String,
    val saturation: Double?,
    val freeBytes: Long,
    val totalBytes: Long,
    val uptimeSeconds: Long?,
    val wifiSignalDbm: Int?,
    val nextWake: String?,
    val nextSleep: String?,
    val awakeUntil: Long,
) {
    companion object {
        fun from(map: Map<String, Any?>): FrameStatus {
            @Suppress("UNCHECKED_CAST")
            val storage = map["storage"] as? Map<String, Any?> ?: emptyMap()
            @Suppress("UNCHECKED_CAST")
            val power = map["power"] as? Map<String, Any?> ?: emptyMap()
            return FrameStatus(
                version = map["version"]?.toString() ?: "?",
                photos = (map["photos"] as? Number)?.toInt() ?: 0,
                current = map["current"]?.toString()?.takeIf { it != "null" },
                mode = map["mode"]?.toString() ?: "sequential",
                saturation = (map["saturation"] as? Number)?.toDouble(),
                freeBytes = (storage["free"] as? Number)?.toLong() ?: 0L,
                totalBytes = (storage["total"] as? Number)?.toLong() ?: 0L,
                uptimeSeconds = (map["uptime_seconds"] as? Number)?.toLong(),
                wifiSignalDbm = (map["wifi_signal_dbm"] as? Number)?.toInt(),
                nextWake = power["startup"]?.toString()?.takeIf { it != "null" },
                nextSleep = power["shutdown"]?.toString()?.takeIf { it != "null" },
                awakeUntil = (map["awake_until"] as? Number)?.toLong() ?: 0L,
            )
        }
    }
}

data class UpdateInfo(
    val installed: String,
    val latest: String,
    val updateAvailable: Boolean,
    val notes: String,
) {
    companion object {
        fun from(map: Map<String, Any?>) = UpdateInfo(
            installed = map["installed"]?.toString() ?: "?",
            latest = map["latest"]?.toString() ?: "?",
            updateAvailable = map["update_available"] == true,
            notes = map["notes"]?.toString().orEmpty(),
        )
    }
}

/** A frame found by the discovery beacon but not necessarily paired yet. */
data class DiscoveredFrame(
    val name: String,
    val host: String,
    val port: Int,
    val version: String,
)

/** Work waiting for the frame to wake up. */
@Serializable
data class QueuedAction(
    val id: String,
    val frameId: String,
    val kind: Kind,
    val photoUri: String? = null,
    val photoName: String? = null,
    val names: List<String> = emptyList(),
    val createdAt: Long = 0L,
    var attempts: Int = 0,
    var lastError: String? = null,
) {
    @Serializable
    enum class Kind { ADD_PHOTO, DELETE_PHOTOS, REORDER, SHOW }
}
