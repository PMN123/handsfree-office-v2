package dev.handsfree.controller

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
internal fun Controls(
    state: ControllerState,
    model: ControllerModel,
    onMotion: () -> Unit,
    onVoice: () -> Unit,
    wide: Boolean,
    compact: Boolean,
    stack: Boolean,
    modifier: Modifier
) {
    @Composable fun connection() {
        @Composable fun computer(modifier: Modifier) {
            Column(modifier) {
                Text(state.host, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        state.connection.mockCamera -> "Simulated input · Video replay"
                        state.connection.preview == true -> "Simulated input · Real camera"
                        else -> "Live computer control"
                    },
                    style = MaterialTheme.typography.bodyMedium, color = Muted
                )
            }
        }
        @Composable fun disconnect() {
            TextButton(onClick = model::disconnect) { Text("Disconnect", fontSize = 16.sp) }
        }
        if (stack) {
            Column { computer(Modifier.fillMaxWidth()); disconnect() }
        } else {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                computer(Modifier.weight(1f))
                disconnect()
            }
        }
    }
    @Composable fun modes() {
        Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(24.dp))
            .border(1.dp, Rule, RoundedCornerShape(24.dp)).padding(horizontal = 16.dp)) {
            Mode(
                Symbol.MIC, "Voice",
                if (state.listening) "Listening…" else "One command at a time",
                if (state.listening) "Stop" else "Listen",
                onVoice, state.ready, stack, compact
            )
            HorizontalDivider(color = Rule)
            Mode(
                Symbol.HAND, "Hand gestures",
                state.camera.label(state.connection.mockCamera, state.gestureSettings),
                if (state.camera == Camera.OFF) "Enable" else "Stop",
                model::toggleCamera, state.ready && !state.camera.pending, stack, compact
            )
        }
    }
    val gap = Arrangement.spacedBy(if (compact) 8.dp else 12.dp)
    if (wide) {
        Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            // Each pane scrolls independently so large text doesn't push
            // the microphone and camera below the entire motion pad.
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 8.dp)) {
                MotionPad(state, onMotion, model::recenter, model::click, stack, compact)
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 8.dp),
                verticalArrangement = gap) {
                connection()
                modes()
            }
        }
    } else {
        Column(modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 12.dp),
            verticalArrangement = gap) {
            connection()
            MotionPad(state, onMotion, model::recenter, model::click, stack, compact)
            modes()
        }
    }
}

@Composable
private fun MotionPad(
    state: ControllerState, toggle: () -> Unit, recenter: () -> Unit, click: () -> Unit,
    expanded: Boolean, compact: Boolean
) {
    Column(
        Modifier.fillMaxWidth().background(Ink, RoundedCornerShape(26.dp)).padding(if (compact) 12.dp else 18.dp),
        verticalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 12.dp)
    ) {
        @Composable fun toggleButton(modifier: Modifier) {
            Button(
                onClick = toggle, enabled = state.ready, shape = ControlShape,
                colors = ButtonDefaults.buttonColors(containerColor = Mint, contentColor = Ink),
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
                modifier = modifier.heightIn(min = 50.dp)
            ) {
                Glyph(if (state.motion) Symbol.STOP else Symbol.PLAY, 17.dp)
                Spacer(Modifier.width(7.dp))
                Text(if (state.motion) "Stop motion" else "Start motion", fontSize = 17.sp, fontWeight = FontWeight.Bold)
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                "Motion", fontWeight = FontWeight.Bold, fontSize = 23.sp, color = Color.White,
                modifier = Modifier.weight(1f).semantics { heading() }
            )
            if (expanded) Text(if (state.motion) "Active" else "Off", color = Mint)
            else toggleButton(Modifier)
        }
        if (expanded && compact) toggleButton(Modifier.fillMaxWidth())
        TiltPreview(state.sample, state.motion, compact)
        Text(
            when {
                !state.motion -> "Hold your phone steady as you start."
                !state.tapAvailable -> "Tilt to move. Use Click to select."
                else -> "Tilt to move. Knock lightly to click."
            },
            color = Color.White, textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(), style = MaterialTheme.typography.bodyMedium
        )
        if (expanded && !compact) toggleButton(Modifier.fillMaxWidth())
        @Composable fun centerButton(modifier: Modifier) {
            OutlinedButton(
                onClick = recenter, enabled = state.motion, shape = ControlShape,
                border = BorderStroke(1.dp, Color.White.copy(alpha = if (state.motion) 1f else 0.55f)),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White,
                    disabledContentColor = Color.White.copy(alpha = 0.62f)),
                modifier = modifier.heightIn(min = 50.dp), contentPadding = PaddingValues(8.dp)
            ) {
                Glyph(Symbol.SCOPE, 20.dp)
                Spacer(Modifier.width(8.dp))
                Text("Recenter", fontSize = 16.sp)
            }
        }
        @Composable fun clickButton(modifier: Modifier) {
            Button(
                onClick = click, enabled = state.ready, shape = ControlShape,
                colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Ink),
                modifier = modifier.heightIn(min = 50.dp), contentPadding = PaddingValues(8.dp)
            ) {
                Glyph(Symbol.CLICK, 20.dp)
                Spacer(Modifier.width(8.dp))
                Text("Click", fontSize = 16.sp)
            }
        }
        if (expanded) {
            centerButton(Modifier.fillMaxWidth())
            clickButton(Modifier.fillMaxWidth())
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                centerButton(Modifier.weight(1f))
                clickButton(Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun TiltPreview(sample: Tilt, active: Boolean, compact: Boolean) {
    Canvas(Modifier.fillMaxWidth().height(if (compact) 64.dp else 112.dp)) {
        val grid = Mint.copy(alpha = 0.32f)
        val spacing = 14.dp.toPx()
        val columns = (size.width / spacing / 2).toInt()
        val rows = (size.height / spacing / 2).toInt().coerceAtMost(3)
        for (x in -columns..columns) for (y in -rows..rows) {
            drawCircle(grid, 1.dp.toPx(), center + Offset(x * spacing, y * spacing))
        }
        val radius = size.height * 0.46f
        drawCircle(grid, radius, style = Stroke(1.dp.toPx(),
            pathEffect = PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(), 4.dp.toPx()))))
        drawCircle(grid, radius * 0.4f, style = Stroke(1.dp.toPx()))
        drawLine(grid, Offset(0f, center.y), Offset(size.width, center.y), 1.dp.toPx())
        drawLine(grid, Offset(center.x, 0f), Offset(center.x, size.height), 1.dp.toPx())
        val cursor = center + Offset(
            (sample.roll / 25).toFloat().coerceIn(-1f, 1f),
            (sample.pitch / 25).toFloat().coerceIn(-1f, 1f)
        ) * (radius - 5.dp.toPx())
        drawCircle(Mint.copy(alpha = 0.25f), 14.dp.toPx(), cursor)
        drawCircle(if (active) Color.White else Mint, 8.dp.toPx(), cursor)
    }
}

@Composable
private fun Mode(
    icon: Symbol, title: String, detail: String, button: String, tap: () -> Unit,
    enabled: Boolean, expanded: Boolean, compact: Boolean
) {
    @Composable fun label(modifier: Modifier) {
        Row(modifier, verticalAlignment = Alignment.CenterVertically) {
            Glyph(icon, 24.dp, Sea)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.semantics(mergeDescendants = true) {}) {
                Text(title, fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
                Text(detail, color = Muted, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
    @Composable fun action(modifier: Modifier) {
        Button(
            onClick = tap, enabled = enabled, shape = ControlShape,
            colors = if (button == "Stop") ButtonDefaults.buttonColors()
                else ButtonDefaults.buttonColors(containerColor = Mint.copy(alpha = 0.5f), contentColor = Ink),
            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
            modifier = modifier.heightIn(min = 50.dp).semantics { contentDescription = "$button $title" }
        ) { Text(button, fontSize = 16.sp) }
    }
    if (expanded) {
        Column(Modifier.padding(vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            label(Modifier.fillMaxWidth())
            action(Modifier.fillMaxWidth())
        }
    } else {
        Row(Modifier.padding(vertical = if (compact) 8.dp else 16.dp), verticalAlignment = Alignment.CenterVertically) {
            label(Modifier.weight(1f).padding(end = 6.dp))
            action(Modifier.widthIn(min = 84.dp))
        }
    }
}

@Composable
internal fun ActivityStatus(message: String, modifier: Modifier = Modifier) {
    Row(
        modifier.fillMaxWidth().semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
        verticalAlignment = Alignment.Top
    ) {
        Glyph(Symbol.CLOCK, 18.dp, Muted)
        Spacer(Modifier.width(8.dp))
        if (LocalDensity.current.fontScale >= 1.3f) {
            Text(message, color = Muted, modifier = Modifier.weight(1f))
        } else {
            Text("Activity", fontWeight = FontWeight.SemiBold, color = Muted)
            Text(message, color = Muted, textAlign = TextAlign.End, modifier = Modifier.weight(1f).padding(start = 10.dp))
        }
    }
}

@Composable
internal fun StopBar(stopping: Boolean, stopAll: () -> Unit, modifier: Modifier) {
    OutlinedButton(
        onClick = stopAll, enabled = !stopping, shape = ControlShape,
        modifier = modifier.heightIn(min = 52.dp),
        border = BorderStroke(1.dp, Alert.copy(alpha = 0.65f)),
        colors = ButtonDefaults.outlinedButtonColors(containerColor = Color.White, contentColor = Alert)
    ) {
        Canvas(Modifier.size(19.dp)) {
            drawCircle(Alert)
            drawRect(Color.White, center * 0.65f, size * 0.35f)
        }
        Spacer(Modifier.width(9.dp))
        Text(if (stopping) "Stopping…" else "Stop all", fontSize = 17.sp, fontWeight = FontWeight.Bold)
    }
}
