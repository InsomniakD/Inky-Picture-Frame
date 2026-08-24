package com.insomniakd.inkyframe

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.IntentCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.insomniakd.inkyframe.data.TransportKind
import com.insomniakd.inkyframe.ui.FrameViewModel
import com.insomniakd.inkyframe.ui.LibraryGrid
import com.insomniakd.inkyframe.ui.PairScreen
import com.insomniakd.inkyframe.ui.theme.InkyTheme

class InkyApplication : Application()

class MainActivity : ComponentActivity() {

    private val viewModel: FrameViewModel by viewModels()

    private val pickPhotos = registerForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia(20)
    ) { uris -> if (uris.isNotEmpty()) viewModel.sendPhotos(uris) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleIntent(intent)
        setContent {
            InkyTheme {
                AppScaffold(
                    viewModel = viewModel,
                    onPickPhotos = {
                        pickPhotos.launch(
                            androidx.activity.result.PickVisualMediaRequest(
                                ActivityResultContracts.PickVisualMedia.ImageOnly
                            )
                        )
                    },
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** Accept a scanned inky:// pairing link, or photos shared from the gallery. */
    private fun handleIntent(intent: Intent?) {
        when (intent?.action) {
            Intent.ACTION_VIEW -> intent.dataString?.let { viewModel.pairFromUri(it) }
            // IntentCompat, not getParcelableExtra: the untyped overloads have
            // been deprecated since API 33.
            Intent.ACTION_SEND ->
                IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                    ?.let { viewModel.sendPhotos(listOf(it)) }
            Intent.ACTION_SEND_MULTIPLE ->
                IntentCompat.getParcelableArrayListExtra(
                    intent, Intent.EXTRA_STREAM, Uri::class.java
                )?.filterNotNull()?.let { viewModel.sendPhotos(it) }
        }
    }
}

private enum class Tab(val label: String) { LIBRARY("Library"), CONTROL("Control"), FRAME("Frame") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppScaffold(viewModel: FrameViewModel, onPickPhotos: () -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var tab by remember { mutableStateOf(Tab.LIBRARY) }
    var pairing by remember { mutableStateOf(false) }

    LaunchedEffect(state.message) {
        state.message?.let {
            snackbar.showSnackbar(it)
            viewModel.message(null)
        }
    }
    LaunchedEffect(state.selected?.id) { viewModel.refresh() }

    if (pairing || state.frames.isEmpty()) {
        PairScreen(
            viewModel = viewModel,
            state = state,
            onDone = { pairing = false },
            canCancel = state.frames.isNotEmpty(),
        )
        return
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(state.selected?.name ?: "Inky Frame")
                        Text(
                            reachabilityLine(state),
                            style = MaterialTheme.typography.labelSmall,
                            color = if (state.online) Color(0xFF2E7D32)
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                actions = {
                    if (state.busy) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp).padding(end = 8.dp),
                            strokeWidth = 2.dp,
                        )
                    }
                    IconButton(onClick = { viewModel.refresh() }) {
                        Icon(Icons.Default.Refresh, contentDescription = "Refresh")
                    }
                    IconButton(onClick = { pairing = true }) {
                        Icon(Icons.Default.AddCircle, contentDescription = "Add a frame")
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar {
                Tab.entries.forEach { entry ->
                    NavigationBarItem(
                        selected = tab == entry,
                        onClick = { tab = entry },
                        label = { Text(entry.label) },
                        icon = {
                            Icon(
                                when (entry) {
                                    Tab.LIBRARY -> Icons.Default.PhotoLibrary
                                    Tab.CONTROL -> Icons.Default.Tune
                                    Tab.FRAME -> Icons.Default.Settings
                                },
                                contentDescription = entry.label,
                            )
                        },
                    )
                }
            }
        },
        floatingActionButton = {
            if (tab == Tab.LIBRARY) {
                ExtendedFloatingActionButton(
                    onClick = onPickPhotos,
                    icon = { Icon(Icons.Default.Add, contentDescription = null) },
                    text = { Text("Send photos") },
                )
            }
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            QueueBanner(state, viewModel)
            when (tab) {
                Tab.LIBRARY -> LibraryGrid(viewModel, state)
                Tab.CONTROL -> ControlPanel(viewModel, state)
                Tab.FRAME -> FramePanel(viewModel, state)
            }
        }
    }
}

private fun reachabilityLine(state: com.insomniakd.inkyframe.ui.UiState): String = when {
    state.online -> "Awake · ${state.status?.photos ?: 0} photos · v${state.status?.version ?: "?"}"
    state.queued.isNotEmpty() -> "Asleep · ${state.queued.size} waiting to send"
    else -> "Asleep · wakes every ~15 min"
}

@Composable
private fun QueueBanner(
    state: com.insomniakd.inkyframe.ui.UiState,
    viewModel: FrameViewModel,
) {
    val progress = state.syncProgress
    if (progress != null && !progress.finished) {
        LinearProgressIndicator(
            progress = { if (progress.total == 0) 0f else progress.done.toFloat() / progress.total },
            modifier = Modifier.fillMaxWidth(),
        )
        Text(
            progress.currentLabel ?: "Syncing…",
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
        )
    } else if (state.queued.isNotEmpty() && !state.online) {
        Surface(color = MaterialTheme.colorScheme.secondaryContainer) {
            Row(
                Modifier.fillMaxWidth().padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Default.Schedule, contentDescription = null)
                Spacer(Modifier.width(12.dp))
                Text(
                    "${state.queued.size} change(s) waiting for the frame to wake up.",
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.weight(1f),
                )
                TextButton(onClick = { viewModel.drainQueue() }) { Text("Try now") }
            }
        }
    }
}

@Composable
private fun ControlPanel(viewModel: FrameViewModel, state: com.insomniakd.inkyframe.ui.UiState) {
    Column(
        Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text("Displayed now", style = MaterialTheme.typography.titleMedium)
        Text(
            state.status?.current ?: "nothing",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { viewModel.previous() }, modifier = Modifier.weight(1f)) {
                Icon(Icons.Default.SkipPrevious, contentDescription = null)
                Text("Previous")
            }
            OutlinedButton(onClick = { viewModel.next() }, modifier = Modifier.weight(1f)) {
                Icon(Icons.Default.SkipNext, contentDescription = null)
                Text("Next")
            }
        }

        HorizontalDivider()
        Text("Order", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = state.library?.mode == "sequential",
                onClick = { viewModel.setMode("sequential") },
                label = { Text("In order") },
            )
            FilterChip(
                selected = state.library?.mode == "random",
                onClick = { viewModel.setMode("random") },
                label = { Text("Shuffle") },
            )
        }

        HorizontalDivider()
        Text("Screen", style = MaterialTheme.typography.titleMedium)
        var saturation by remember(state.status?.saturation) {
            mutableFloatStateOf((state.status?.saturation ?: 0.5).toFloat())
        }
        Text("Saturation ${"%.2f".format(saturation)}",
            style = MaterialTheme.typography.bodySmall)
        Slider(
            value = saturation,
            onValueChange = { saturation = it },
            onValueChangeFinished = { viewModel.setSaturation(saturation.toDouble()) },
            valueRange = 0f..1f,
        )
        OutlinedButton(onClick = { viewModel.clean() }) {
            Icon(Icons.Default.CleaningServices, contentDescription = null)
            Spacer(Modifier.width(8.dp))
            Text("Clean the panel (de-ghost)")
        }
    }
}

@Composable
private fun FramePanel(viewModel: FrameViewModel, state: com.insomniakd.inkyframe.ui.UiState) {
    val frame = state.selected ?: return
    var confirmForget by remember { mutableStateOf(false) }

    Column(
        Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        state.status?.let { status ->
            Text("Status", style = MaterialTheme.typography.titleMedium)
            StatusRow("Version", status.version)
            StatusRow("Photos", status.photos.toString())
            StatusRow("Free space", "%.1f GB".format(status.freeBytes / 1e9))
            status.wifiSignalDbm?.let { StatusRow("Wi-Fi", "$it dBm") }
            status.uptimeSeconds?.let { StatusRow("Uptime", "${it / 60} min") }
            status.nextSleep?.let { StatusRow("Next sleep", it) }
            status.nextWake?.let { StatusRow("Next wake", it) }
            HorizontalDivider()
        }

        Text("Connection", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TransportKind.entries.forEach { kind ->
                FilterChip(
                    selected = frame.transport == kind,
                    onClick = { viewModel.setTransport(kind) },
                    label = {
                        Text(
                            when (kind) {
                                TransportKind.AUTO -> "Auto"
                                TransportKind.WIFI -> "Wi-Fi"
                                TransportKind.BLUETOOTH -> "Bluetooth"
                            }
                        )
                    },
                )
            }
        }
        Text(
            "Auto prefers Wi-Fi and falls back to Bluetooth. Bluetooth works with " +
                "no network at all, but sending photos is slower.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        HorizontalDivider()
        Text("Power", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { viewModel.stayAwake() }) { Text("Stay awake") }
            OutlinedButton(onClick = { viewModel.sleepNow() }) { Text("Sleep now") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { viewModel.restartService() }) { Text("Restart app") }
            OutlinedButton(onClick = { viewModel.reboot() }) { Text("Reboot") }
        }
        OutlinedButton(
            onClick = { viewModel.shutdown() },
            colors = ButtonDefaults.outlinedButtonColors(
                contentColor = MaterialTheme.colorScheme.error
            ),
        ) { Text("Shut down") }

        HorizontalDivider()
        Text("Software", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { viewModel.checkForUpdate() }) { Text("Check for update") }
            Button(onClick = { viewModel.applyUpdate() }) { Text("Update now") }
        }

        Spacer(Modifier.weight(1f))
        TextButton(
            onClick = { confirmForget = true },
            colors = ButtonDefaults.textButtonColors(
                contentColor = MaterialTheme.colorScheme.error
            ),
        ) { Text("Forget this frame") }
    }

    if (confirmForget) {
        AlertDialog(
            onDismissRequest = { confirmForget = false },
            title = { Text("Forget ${frame.name}?") },
            text = {
                Text(
                    "This phone will no longer be paired. The frame keeps its photos; " +
                        "to pair again, hold buttons B and C on the frame to show the QR."
                )
            },
            confirmButton = {
                TextButton(onClick = { confirmForget = false; viewModel.forget(frame) }) {
                    Text("Forget")
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmForget = false }) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun StatusRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, style = MaterialTheme.typography.bodyMedium)
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
    }
}
