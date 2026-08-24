package com.insomniakd.inkyframe.ui.theme

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext

// A muted ink-on-paper palette, echoing what the panel itself can render.
private val InkBlue = Color(0xFF34556E)
private val InkTeal = Color(0xFF3E7C74)
private val Paper = Color(0xFFF7F5F0)

private val LightColors = lightColorScheme(
    primary = InkBlue,
    secondary = InkTeal,
    background = Paper,
    surface = Paper,
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF9CC2DC),
    secondary = Color(0xFF8FC7BF),
)

@Composable
fun InkyTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    val context = LocalContext.current
    val colors = when {
        // Material You where the phone supports it; the fixed palette otherwise.
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ->
            if (darkTheme) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        darkTheme -> DarkColors
        else -> LightColors
    }
    MaterialTheme(colorScheme = colors, content = content)
}
