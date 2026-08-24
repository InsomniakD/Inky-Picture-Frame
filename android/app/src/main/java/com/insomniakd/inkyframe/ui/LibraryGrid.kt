package com.insomniakd.inkyframe.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import android.graphics.BitmapFactory
import com.insomniakd.inkyframe.data.Photo

/**
 * The frame's library, as thumbnails fetched from the frame itself.
 *
 * Thumbnails come over the same authenticated channel as everything else and
 * are cached in the view model for the session — re-fetching a grid of them
 * over Bluetooth every time the tab is opened would be painfully slow.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun LibraryGrid(viewModel: FrameViewModel, state: UiState) {
    val library = state.library
    var selection by remember(library?.photos?.size) { mutableStateOf(setOf<String>()) }

    if (library == null) {
        EmptyMessage(
            if (state.online) "Loading the library…"
            else "The frame is asleep. Anything you send is queued and applied " +
                "automatically when it next wakes up."
        )
        return
    }
    if (library.photos.isEmpty()) {
        EmptyMessage("No photos on the frame yet. Tap “Send photos”.")
        return
    }

    Column(Modifier.fillMaxSize()) {
        if (selection.isNotEmpty()) {
            SelectionBar(
                count = selection.size,
                onDelete = {
                    viewModel.deletePhotos(selection.toList())
                    selection = emptySet()
                },
                onClear = { selection = emptySet() },
            )
        }

        LazyVerticalGrid(
            columns = GridCells.Adaptive(minSize = 120.dp),
            modifier = Modifier.fillMaxSize().padding(horizontal = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            contentPadding = PaddingValues(vertical = 8.dp),
        ) {
            items(library.photos, key = { it.name }) { photo ->
                PhotoTile(
                    photo = photo,
                    isCurrent = photo.name == library.current,
                    isSelected = photo.name in selection,
                    selectionActive = selection.isNotEmpty(),
                    loadThumbnail = { viewModel.thumbnail(photo.name) },
                    onTap = {
                        if (selection.isNotEmpty()) {
                            selection = if (photo.name in selection) selection - photo.name
                            else selection + photo.name
                        } else {
                            viewModel.show(photo.name)
                        }
                    },
                    onLongPress = { selection = selection + photo.name },
                    onMoveUp = { move(viewModel, library.photos, photo, -1) },
                    onMoveDown = { move(viewModel, library.photos, photo, +1) },
                )
            }
        }
    }
}

private fun move(
    viewModel: FrameViewModel,
    photos: List<Photo>,
    photo: Photo,
    delta: Int,
) {
    val names = photos.map { it.name }.toMutableList()
    val from = names.indexOf(photo.name)
    val to = (from + delta).coerceIn(0, names.size - 1)
    if (from == to) return
    names.removeAt(from)
    names.add(to, photo.name)
    viewModel.reorder(names)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PhotoTile(
    photo: Photo,
    isCurrent: Boolean,
    isSelected: Boolean,
    selectionActive: Boolean,
    loadThumbnail: suspend () -> ByteArray?,
    onTap: () -> Unit,
    onLongPress: () -> Unit,
    onMoveUp: () -> Unit,
    onMoveDown: () -> Unit,
) {
    var bytes by remember(photo.name) { mutableStateOf<ByteArray?>(null) }
    LaunchedEffect(photo.name) { bytes = loadThumbnail() }

    Card(
        modifier = Modifier
            .aspectRatio(600f / 448f)
            .combinedClickable(onClick = onTap, onLongClick = onLongPress),
        border = when {
            isSelected -> BorderStroke(3.dp, MaterialTheme.colorScheme.primary)
            isCurrent -> BorderStroke(3.dp, Color(0xFF2E7D32))
            else -> null
        },
    ) {
        Box(Modifier.fillMaxSize()) {
            val data = bytes
            if (data != null) {
                val bitmap = remember(data) {
                    BitmapFactory.decodeByteArray(data, 0, data.size)
                }
                if (bitmap != null) {
                    Image(
                        bitmap = bitmap.asImageBitmap(),
                        contentDescription = photo.name,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            } else {
                Box(
                    Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surfaceVariant),
                    contentAlignment = Alignment.Center,
                ) { CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) }
            }

            if (isCurrent) {
                Surface(
                    color = Color(0xFF2E7D32),
                    modifier = Modifier.align(Alignment.TopStart).padding(4.dp)
                        .clip(RoundedCornerShape(4.dp)),
                ) {
                    Row(
                        Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Default.Visibility, null, tint = Color.White,
                            modifier = Modifier.size(12.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("On screen", color = Color.White,
                            style = MaterialTheme.typography.labelSmall)
                    }
                }
            }

            if (!selectionActive) {
                Row(Modifier.align(Alignment.BottomEnd)) {
                    IconButton(onClick = onMoveUp, modifier = Modifier.size(28.dp)) {
                        Icon(Icons.Default.ArrowUpward, "Move earlier",
                            modifier = Modifier.size(16.dp))
                    }
                    IconButton(onClick = onMoveDown, modifier = Modifier.size(28.dp)) {
                        Icon(Icons.Default.ArrowDownward, "Move later",
                            modifier = Modifier.size(16.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun SelectionBar(count: Int, onDelete: () -> Unit, onClear: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.primaryContainer) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("$count selected", modifier = Modifier.weight(1f))
            TextButton(onClick = onClear) { Text("Cancel") }
            IconButton(onClick = onDelete) {
                Icon(Icons.Default.Delete, "Delete",
                    tint = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun EmptyMessage(text: String) {
    Box(Modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.Center) {
        Text(
            text,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
