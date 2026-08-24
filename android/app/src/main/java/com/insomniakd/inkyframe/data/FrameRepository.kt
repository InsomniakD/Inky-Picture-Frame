package com.insomniakd.inkyframe.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import androidx.exifinterface.media.ExifInterface
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.ByteArrayOutputStream
import java.util.UUID

private val Context.dataStore by preferencesDataStore(name = "inky")

/**
 * Paired frames, and the queue of work waiting for one to wake up.
 *
 * The queue is the whole reason the app feels usable: the frame is powered off
 * roughly seven minutes in eight, so "send these photos" almost never happens
 * immediately. Actions are recorded, then drained the moment a frame answers.
 */
class FrameRepository(private val context: Context) {

    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    private val framesKey = stringPreferencesKey("frames")
    private val queueKey = stringPreferencesKey("queue")

    val frames: Flow<List<Frame>> = context.dataStore.data.map { prefs ->
        prefs[framesKey]?.let { runCatching { json.decodeFromString<List<Frame>>(it) }.getOrNull() }
            ?: emptyList()
    }

    val queue: Flow<List<QueuedAction>> = context.dataStore.data.map { prefs ->
        prefs[queueKey]?.let {
            runCatching { json.decodeFromString<List<QueuedAction>>(it) }.getOrNull()
        } ?: emptyList()
    }

    suspend fun currentFrames(): List<Frame> = frames.first()

    suspend fun currentQueue(): List<QueuedAction> = queue.first()

    suspend fun saveFrame(frame: Frame) = withContext(Dispatchers.IO) {
        context.dataStore.edit { prefs ->
            val existing = prefs[framesKey]
                ?.let { runCatching { json.decodeFromString<List<Frame>>(it) }.getOrNull() }
                ?: emptyList()
            // Re-pairing a frame replaces its entry rather than adding a second.
            val merged = existing.filterNot { it.id == frame.id } + frame
            prefs[framesKey] = json.encodeToString(merged)
        }
    }

    suspend fun forgetFrame(id: String) = withContext(Dispatchers.IO) {
        context.dataStore.edit { prefs ->
            val existing = prefs[framesKey]
                ?.let { runCatching { json.decodeFromString<List<Frame>>(it) }.getOrNull() }
                ?: emptyList()
            prefs[framesKey] = json.encodeToString(existing.filterNot { it.id == id })
        }
    }

    // ------------------------------------------------------------- queue ----

    suspend fun enqueue(action: QueuedAction) = withContext(Dispatchers.IO) {
        context.dataStore.edit { prefs ->
            val existing = prefs[queueKey]
                ?.let { runCatching { json.decodeFromString<List<QueuedAction>>(it) }.getOrNull() }
                ?: emptyList()
            prefs[queueKey] = json.encodeToString(existing + action)
        }
    }

    suspend fun replaceQueue(actions: List<QueuedAction>) = withContext(Dispatchers.IO) {
        context.dataStore.edit { prefs -> prefs[queueKey] = json.encodeToString(actions) }
    }

    fun queueAddPhoto(frameId: String, uri: Uri, name: String): QueuedAction = QueuedAction(
        id = UUID.randomUUID().toString(),
        frameId = frameId,
        kind = QueuedAction.Kind.ADD_PHOTO,
        photoUri = uri.toString(),
        photoName = name,
        createdAt = System.currentTimeMillis(),
    )

    /**
     * Read a photo from the gallery and shrink it to the panel before sending.
     *
     * Done on the phone deliberately: a modern phone photo is several megabytes
     * and the panel is 600x448, so sending the original would waste most of a
     * Bluetooth transfer on pixels the frame throws away. The frame re-checks
     * and refits regardless — this is an optimisation, not a trust boundary.
     */
    suspend fun prepareForPanel(uri: Uri): ByteArray = withContext(Dispatchers.IO) {
        val bitmap = context.contentResolver.openInputStream(uri).use { stream ->
            requireNotNull(stream) { "cannot open $uri" }
            val bytes = stream.readBytes()
            val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                ?: throw IllegalArgumentException("that file is not an image")
            applyExifRotation(bytes, decoded)
        }
        try {
            val fitted = fitToPanel(bitmap)
            ByteArrayOutputStream().use { out ->
                fitted.compress(Bitmap.CompressFormat.JPEG, 92, out)
                if (fitted !== bitmap) fitted.recycle()
                out.toByteArray()
            }
        } finally {
            bitmap.recycle()
        }
    }

    private fun applyExifRotation(bytes: ByteArray, bitmap: Bitmap): Bitmap {
        val orientation = runCatching {
            ExifInterface(bytes.inputStream())
                .getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)

        val matrix = Matrix()
        when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.postRotate(90f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.postRotate(180f)
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.postRotate(270f)
            else -> return bitmap
        }
        val rotated = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
        if (rotated !== bitmap) bitmap.recycle()
        return rotated
    }

    private fun fitToPanel(source: Bitmap): Bitmap {
        if (source.width == PANEL_WIDTH && source.height == PANEL_HEIGHT) return source

        val scale = minOf(
            PANEL_WIDTH.toFloat() / source.width,
            PANEL_HEIGHT.toFloat() / source.height,
        )
        val w = (source.width * scale).toInt().coerceAtLeast(1)
        val h = (source.height * scale).toInt().coerceAtLeast(1)

        // Close to the panel's shape: fill it, a slight stretch is unnoticeable.
        if (w >= PANEL_WIDTH * 0.95f && h >= PANEL_HEIGHT * 0.95f) {
            return Bitmap.createScaledBitmap(source, PANEL_WIDTH, PANEL_HEIGHT, true)
        }

        // Otherwise letterbox on white, matching what the frame would do.
        val scaled = Bitmap.createScaledBitmap(source, w, h, true)
        val canvasBitmap = Bitmap.createBitmap(PANEL_WIDTH, PANEL_HEIGHT, Bitmap.Config.ARGB_8888)
        android.graphics.Canvas(canvasBitmap).apply {
            drawColor(android.graphics.Color.WHITE)
            drawBitmap(scaled, ((PANEL_WIDTH - w) / 2).toFloat(),
                ((PANEL_HEIGHT - h) / 2).toFloat(), null)
        }
        if (scaled !== source) scaled.recycle()
        return canvasBitmap
    }

    companion object {
        const val PANEL_WIDTH = 600
        const val PANEL_HEIGHT = 448
    }
}
