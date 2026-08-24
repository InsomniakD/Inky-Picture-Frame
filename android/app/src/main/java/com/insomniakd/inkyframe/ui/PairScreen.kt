package com.insomniakd.inkyframe.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.insomniakd.inkyframe.data.Frame

/**
 * Pairing.
 *
 * The frame shows a QR containing its address and its secret; scanning it is the
 * entire handshake. Nothing is negotiated over the air, so there is no window in
 * which an eavesdropper could learn the secret or race to pair first.
 *
 * Typing the key by hand does the same thing, for a phone with no camera or a
 * panel too ghosted to scan cleanly.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PairScreen(
    viewModel: FrameViewModel,
    state: UiState,
    onDone: () -> Unit,
    canCancel: Boolean,
) {
    var showScanner by remember { mutableStateOf(false) }
    var manualKey by remember { mutableStateOf("") }
    var manualHost by remember { mutableStateOf("") }
    var manualName by remember { mutableStateOf("Inky frame") }

    if (showScanner) {
        QrScannerScreen(
            onScanned = { text ->
                if (viewModel.pairFromUri(text)) {
                    showScanner = false
                    onDone()
                }
            },
            onCancel = { showScanner = false },
        )
        return
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Add a frame") },
                actions = {
                    if (canCancel) TextButton(onClick = onDone) { Text("Cancel") }
                },
            )
        }
    ) { padding ->
        Column(
            Modifier.padding(padding).fillMaxSize().padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                "On the frame, hold buttons B and C together to show its pairing code.",
                style = MaterialTheme.typography.bodyMedium,
            )

            Button(onClick = { showScanner = true }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.QrCodeScanner, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text("Scan the QR code")
            }

            HorizontalDivider()
            Text("Find it on the network", style = MaterialTheme.typography.titleSmall)
            OutlinedButton(
                onClick = { viewModel.discover() },
                modifier = Modifier.fillMaxWidth(),
                enabled = !state.busy,
            ) {
                Icon(Icons.Default.Search, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text(if (state.busy) "Searching..." else "Search the local network")
            }

            if (state.discovered.isNotEmpty()) {
                LazyColumn(Modifier.heightIn(max = 160.dp)) {
                    items(state.discovered) { found ->
                        ListItem(
                            headlineContent = { Text(found.name) },
                            supportingContent = { Text(found.host + " - v" + found.version) },
                            modifier = Modifier.clickable {
                                manualHost = found.host
                                manualName = found.name
                            },
                        )
                    }
                }
                Text(
                    "Discovery finds the frame but never its secret - that only ever " +
                        "appears on the frame's own screen.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            HorizontalDivider()
            Text("Or type the key", style = MaterialTheme.typography.titleSmall)
            OutlinedTextField(
                value = manualName,
                onValueChange = { manualName = it },
                label = { Text("Name") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = manualHost,
                onValueChange = { manualHost = it },
                label = { Text("Address, e.g. 192.168.1.42") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = manualKey,
                onValueChange = { entered ->
                    manualKey = entered.uppercase().filterNot { ch -> ch.isWhitespace() }
                },
                label = { Text("Key from the frame's screen") },
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                modifier = Modifier.fillMaxWidth(),
            )
            Button(
                onClick = {
                    viewModel.pair(
                        Frame(
                            id = manualKey.take(16),
                            name = manualName.ifBlank { "Inky frame" },
                            secret = manualKey,
                            host = manualHost.ifBlank { null },
                        )
                    )
                    onDone()
                },
                enabled = manualKey.length >= 16 && manualHost.isNotBlank(),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Pair") }
        }
    }
}
