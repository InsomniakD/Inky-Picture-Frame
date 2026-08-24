package com.insomniakd.inkyframe.data

import android.content.Context
import android.net.Uri
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Drains the queue whenever a frame is reachable.
 *
 * The frame is awake for about two minutes in every fifteen, so an action almost
 * never runs the instant you ask for it. The app hides that: it records what you
 * wanted, polls for the frame, and applies everything the moment it answers —
 * telling it to stay awake first, so a batch of photos is not cut off by the
 * scheduled power-down half way through.
 */
class SyncEngine(
    private val context: Context,
    private val repository: FrameRepository,
    private val clientFor: (Frame) -> FrameClient = { FrameClient(it, context) },
) {

    data class Progress(
        val total: Int,
        val done: Int,
        val currentLabel: String? = null,
        val finished: Boolean = false,
        val failures: List<String> = emptyList(),
    )

    /** Give up on an action after this many tries and let the user decide. */
    private val maxAttempts = 5

    /** How often to re-probe a sleeping frame. */
    private val POLL_INTERVAL_MS = 5_000L

    /**
     * Wait for [frame] to answer, up to [timeoutMs].
     *
     * Polls rather than sleeping until the predicted wake time: the Witty Pi
     * schedule drifts, and a phone that guessed wrong would sit idle through a
     * whole wake window.
     */
    suspend fun awaitFrame(frame: Frame, timeoutMs: Long = 20 * 60_000L): Boolean {
        val client = clientFor(frame)
        return withTimeoutOrNull(timeoutMs) {
            var reachable = false
            while (!reachable) {
                reachable = runCatching { client.ping() }.getOrDefault(false)
                if (!reachable) delay(POLL_INTERVAL_MS)
            }
            true
        } ?: false
    }

    /**
     * Apply every queued action for [frame]. Returns progress updates through
     * [onProgress] so the UI can show what is happening.
     */
    suspend fun drain(frame: Frame, onProgress: (Progress) -> Unit = {}): Progress {
        val all = repository.currentQueue()
        val mine = all.filter { it.frameId == frame.id }
        if (mine.isEmpty()) {
            return Progress(0, 0, finished = true).also(onProgress)
        }

        val client = clientFor(frame)
        // Hold the frame awake for the whole batch rather than relying on each
        // request nudging the shutdown along.
        runCatching { client.stayAwake(minutes = 15) }

        val remaining = all.toMutableList()
        val failures = mutableListOf<String>()
        var done = 0

        for (action in mine) {
            onProgress(Progress(mine.size, done, action.label()))
            val outcome = runCatching { apply(client, action) }
            if (outcome.isSuccess) {
                remaining.remove(action)
            } else {
                action.attempts += 1
                action.lastError = outcome.exceptionOrNull()?.message
                if (action.attempts >= maxAttempts) {
                    remaining.remove(action)
                    failures += "${action.label()}: ${action.lastError}"
                }
            }
            done += 1
            repository.replaceQueue(remaining)
        }

        return Progress(mine.size, done, finished = true, failures = failures)
            .also(onProgress)
    }

    private suspend fun apply(client: FrameClient, action: QueuedAction) {
        when (action.kind) {
            QueuedAction.Kind.ADD_PHOTO -> {
                val uri = Uri.parse(action.photoUri ?: error("queued photo has no source"))
                val jpeg = repository.prepareForPanel(uri)
                client.addPhoto(action.photoName ?: "photo.jpg", jpeg)
            }
            QueuedAction.Kind.DELETE_PHOTOS -> client.deletePhotos(action.names)
            QueuedAction.Kind.REORDER -> client.reorder(action.names)
            QueuedAction.Kind.SHOW -> client.show(action.names.firstOrNull() ?: return)
        }
    }
}

private fun QueuedAction.label(): String = when (kind) {
    QueuedAction.Kind.ADD_PHOTO -> "Send ${photoName ?: "photo"}"
    QueuedAction.Kind.DELETE_PHOTOS -> "Delete ${names.size} photo(s)"
    QueuedAction.Kind.REORDER -> "Reorder"
    QueuedAction.Kind.SHOW -> "Display ${names.firstOrNull().orEmpty()}"
}
