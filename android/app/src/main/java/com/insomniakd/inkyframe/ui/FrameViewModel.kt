package com.insomniakd.inkyframe.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.insomniakd.inkyframe.data.DiscoveredFrame
import com.insomniakd.inkyframe.data.Discovery
import com.insomniakd.inkyframe.data.Frame
import com.insomniakd.inkyframe.data.FrameClient
import com.insomniakd.inkyframe.data.FrameRepository
import com.insomniakd.inkyframe.data.FrameStatus
import com.insomniakd.inkyframe.data.PhotoLibrary
import com.insomniakd.inkyframe.data.QueuedAction
import com.insomniakd.inkyframe.data.SyncEngine
import com.insomniakd.inkyframe.data.TransportKind
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.util.UUID

data class UiState(
    val frames: List<Frame> = emptyList(),
    val selected: Frame? = null,
    val online: Boolean = false,
    val busy: Boolean = false,
    val status: FrameStatus? = null,
    val library: PhotoLibrary? = null,
    val queued: List<QueuedAction> = emptyList(),
    val discovered: List<DiscoveredFrame> = emptyList(),
    val message: String? = null,
    val syncProgress: SyncEngine.Progress? = null,
)

class FrameViewModel(app: Application) : AndroidViewModel(app) {

    private val repository = FrameRepository(app)
    private val sync = SyncEngine(app, repository)

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    private val thumbnails = mutableMapOf<String, ByteArray>()

    init {
        viewModelScope.launch {
            repository.frames.collect { frames ->
                _state.value = _state.value.copy(
                    frames = frames,
                    selected = _state.value.selected ?: frames.firstOrNull(),
                )
            }
        }
        viewModelScope.launch {
            repository.queue.collect { queue ->
                _state.value = _state.value.copy(queued = queue)
            }
        }
    }

    private fun client(frame: Frame) = FrameClient(frame, getApplication())

    fun select(frame: Frame) {
        _state.value = _state.value.copy(selected = frame, status = null, library = null)
        refresh()
    }

    fun message(text: String?) {
        _state.value = _state.value.copy(message = text)
    }

    /** Poll the frame once. Silent on failure: being asleep is normal, not an error. */
    fun refresh(): Unit = withFrame { frame ->
        val client = client(frame)
        val reachable = runCatching { client.ping() }.getOrDefault(false)
        if (!reachable) {
            _state.value = _state.value.copy(online = false, busy = false)
            return@withFrame
        }
        val status = runCatching { client.status() }.getOrNull()
        val library = runCatching { client.listPhotos() }.getOrNull()
        _state.value = _state.value.copy(
            online = true, busy = false, status = status, library = library,
        )
        if (_state.value.queued.any { it.frameId == frame.id }) {
            drainQueue()
        }
    }

    fun discover() {
        viewModelScope.launch {
            _state.value = _state.value.copy(busy = true)
            val found = runCatching { Discovery.find(getApplication()) }.getOrDefault(emptyList())
            _state.value = _state.value.copy(busy = false, discovered = found)
            if (found.isEmpty()) {
                message("No frame answered. It is probably asleep — try again in a few minutes.")
            }
        }
    }

    fun pair(frame: Frame) {
        viewModelScope.launch {
            repository.saveFrame(frame)
            _state.value = _state.value.copy(selected = frame)
            message("Paired with ${frame.name}.")
            refresh()
        }
    }

    fun pairFromUri(raw: String): Boolean {
        val frame = Frame.fromPairingUri(raw) ?: return false
        pair(frame)
        return true
    }

    fun forget(frame: Frame) {
        viewModelScope.launch {
            repository.forgetFrame(frame.id)
            _state.value = _state.value.copy(selected = null, status = null, library = null)
        }
    }

    fun setTransport(kind: TransportKind): Unit = withFrameImmediate { frame ->
        viewModelScope.launch {
            val updated = frame.copy(transport = kind)
            repository.saveFrame(updated)
            _state.value = _state.value.copy(selected = updated)
        }
    }

    // ------------------------------------------------------------ photos ----

    /** Queue photos, then try to send straight away. */
    fun sendPhotos(uris: List<Uri>): Unit = withFrameImmediate { frame ->
        viewModelScope.launch {
            uris.forEachIndexed { index, uri ->
                repository.enqueue(
                    repository.queueAddPhoto(
                        frame.id, uri,
                        name = "photo_${System.currentTimeMillis()}_$index.jpg",
                    )
                )
            }
            message("${uris.size} photo(s) queued.")
            drainQueue()
        }
    }

    fun drainQueue(): Unit = withFrameImmediate { frame ->
        viewModelScope.launch {
            _state.value = _state.value.copy(busy = true)
            val progress = runCatching {
                sync.drain(frame) { p -> _state.value = _state.value.copy(syncProgress = p) }
            }.getOrNull()
            _state.value = _state.value.copy(busy = false, syncProgress = null)
            if (progress != null && progress.failures.isNotEmpty()) {
                message(progress.failures.joinToString("\n"))
            }
            refresh()
        }
    }

    fun deletePhotos(names: List<String>): Unit = withFrame { frame ->
        runCatching { client(frame).deletePhotos(names) }
            .onSuccess { message("Deleted ${it.size} photo(s).") }
            .onFailure { queueOffline(frame, QueuedAction.Kind.DELETE_PHOTOS, names) }
        refresh()
    }

    fun reorder(names: List<String>): Unit = withFrame { frame ->
        runCatching { client(frame).reorder(names) }
            .onFailure { queueOffline(frame, QueuedAction.Kind.REORDER, names) }
        refresh()
    }

    fun show(name: String): Unit = withFrame { frame ->
        runCatching { client(frame).show(name) }
            .onFailure { queueOffline(frame, QueuedAction.Kind.SHOW, listOf(name)) }
        refresh()
    }

    suspend fun thumbnail(name: String): ByteArray? {
        thumbnails[name]?.let { return it }
        val frame = _state.value.selected ?: return null
        return runCatching { client(frame).thumbnail(name) }
            .getOrNull()?.also { thumbnails[name] = it }
    }

    // ----------------------------------------------------------- display ----

    fun next(): Unit = withFrame { runCatching { client(it).next() }; refresh() }
    fun previous(): Unit = withFrame { runCatching { client(it).previous() }; refresh() }
    fun clean(): Unit = withFrame {
        runCatching { client(it).clean() }
        message("Cleaning the panel — this takes about 15 seconds.")
    }
    fun setMode(mode: String): Unit = withFrame { runCatching { client(it).setMode(mode) }; refresh() }
    fun setSaturation(value: Double): Unit = withFrame {
        runCatching { client(it).setSaturation(value) }; refresh()
    }

    // ------------------------------------------------------------- power ----

    fun reboot(): Unit = withFrame {
        runCatching { client(it).reboot() }
        message("Rebooting. It will be back in a minute or two.")
    }

    fun shutdown(): Unit = withFrame {
        runCatching { client(it).shutdown() }
        message("Shutting down.")
    }

    fun sleepNow(): Unit = withFrame {
        runCatching { client(it).sleepNow() }
        message("Going to sleep.")
    }

    fun stayAwake(minutes: Int = 15): Unit = withFrame {
        runCatching { client(it).stayAwake(minutes) }
            .onSuccess { message("Staying awake for $minutes minutes.") }
    }

    fun restartService(): Unit = withFrame {
        runCatching { client(it).restartService() }
        message("Restarting the frame software.")
    }

    // ------------------------------------------------------------ update ----

    fun checkForUpdate(): Unit = withFrame { frame ->
        runCatching { client(frame).checkForUpdate() }
            .onSuccess { info ->
                message(
                    if (info.updateAvailable) "Update available: ${info.latest} (running ${info.installed})"
                    else "Up to date (${info.installed})."
                )
            }
            .onFailure { message("Could not check for updates: ${it.message}") }
    }

    fun applyUpdate(): Unit = withFrame { frame ->
        message("Updating — the frame will restart itself.")
        runCatching { client(frame).applyUpdate() }
            .onFailure { message("Update failed: ${it.message}") }
    }

    // ------------------------------------------------------------ helpers ---

    private fun queueOffline(frame: Frame, kind: QueuedAction.Kind, names: List<String>) {
        viewModelScope.launch {
            repository.enqueue(
                QueuedAction(
                    id = UUID.randomUUID().toString(),
                    frameId = frame.id,
                    kind = kind,
                    names = names,
                    createdAt = System.currentTimeMillis(),
                )
            )
            message("The frame is asleep — queued until it wakes.")
        }
    }

    // The public actions above declare ': Unit' explicitly. Most of them end by
    // calling refresh(), and refresh() calls drainQueue(), so with inferred
    // expression-body types the compiler chases the cycle and gives up.
    private fun withFrame(block: suspend (Frame) -> Unit) {
        val frame = _state.value.selected ?: run {
            message("Pair a frame first.")
            return
        }
        viewModelScope.launch {
            _state.value = _state.value.copy(busy = true)
            try {
                block(frame)
            } finally {
                _state.value = _state.value.copy(busy = false)
            }
        }
    }

    private fun withFrameImmediate(block: (Frame) -> Unit) {
        val frame = _state.value.selected ?: run {
            message("Pair a frame first.")
            return
        }
        block(frame)
    }
}
