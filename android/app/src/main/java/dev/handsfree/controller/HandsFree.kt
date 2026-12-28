package dev.handsfree.controller

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.InputTransformation
import androidx.compose.foundation.text.input.TextFieldState
import androidx.compose.foundation.text.input.TextObfuscationMode
import androidx.compose.foundation.text.input.clearText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale

internal val Paper = Color(0xFFF6F7F2)
internal val Ink = Color(0xFF102E2B)
internal val Sea = Color(0xFF08665C)
internal val Mint = Color(0xFFB6F4DA)
internal val Muted = Color(0xFF4A645F)
internal val Rule = Color(0xFFCDDAD3)
internal val Alert = Color(0xFF963D23)
internal val ControlShape = RoundedCornerShape(16.dp)
private val colors = lightColorScheme(
    background = Paper, onBackground = Ink, primary = Sea, onPrimary = Color.White,
    surface = Color.White, onSurface = Ink, onSurfaceVariant = Muted,
    outline = Muted, outlineVariant = Rule, error = Alert
)

@Composable
internal fun HandsFree(
    state: ControllerState,
    model: ControllerModel,
    onConnect: (String, String) -> Unit,
    onMotion: () -> Unit,
    onVoice: () -> Unit
) {
    var guide by rememberSaveable { mutableStateOf(false) }
    var diagnostics by rememberSaveable { mutableStateOf(false) }
    MaterialTheme(colorScheme = colors) {
        Surface(color = Paper, modifier = Modifier.fillMaxSize()) {
            BoxWithConstraints(
                Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(horizontal = 20.dp),
                contentAlignment = Alignment.TopCenter
            ) {
                val height = maxHeight
                val wide = maxWidth >= 600.dp && maxWidth > height
                val compact = height < 460.dp
                val paneWidth = if (wide) (maxWidth - 14.dp) / 2 else maxWidth
                val stack = LocalDensity.current.fontScale >= 1.3f || paneWidth < 320.dp
                Column(
                    Modifier.widthIn(max = 1080.dp).fillMaxSize(),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    val id = state.connection.computerId
                    // Leave room for the fields when the landscape keyboard is open.
                    if (state.paired || id != null || height >= 220.dp) {
                        Header(state.connection, diagnostics, { guide = true }, { diagnostics = !diagnostics },
                            compact = compact || wide, wide = wide) {
                            if (wide && state.paired) StopBar(state.stopping, model::stopAll, Modifier.padding(start = 8.dp))
                        }
                    }
                    if (state.paired) {
                        // Keep feedback readable while reserving space for controls
                        // even in a short window with large accessibility fonts.
                        Column(Modifier.weight(1f)) {
                            Controls(state, model, onMotion, onVoice, wide, compact, stack,
                                Modifier.weight(1f, fill = false))
                            key(state.activity) {
                                ActivityStatus(state.activity, Modifier.heightIn(max = height * 0.35f)
                                    .verticalScroll(rememberScrollState()).padding(bottom = if (wide) 6.dp else 0.dp))
                            }
                        }
                        if (!wide) StopBar(state.stopping, model::stopAll,
                            Modifier.fillMaxWidth().padding(vertical = 10.dp))
                    } else if (id != null) {
                        ComputerCheck(state.host, id, { model.confirmComputer(id) }, model::disconnect)
                    } else {
                        Pairing(state, onConnect, model::disconnect, compact)
                    }
                }
            }
        }
        if (guide || diagnostics) HelpSheet(
            state, diagnostics, model::stopAll,
            close = { guide = false; diagnostics = false }
        )
    }
}

@Composable
private fun Header(
    connection: Connection, diagnostics: Boolean, guide: () -> Unit, toggle: () -> Unit,
    compact: Boolean, wide: Boolean, stop: @Composable () -> Unit
) {
    val expanded = LocalDensity.current.fontScale >= 1.8f
    val color = when (connection.preview) { true -> Sea; false -> Alert; null -> Muted }
    val label = when (connection.phase) {
        Phase.OFFLINE -> "Offline"
        Phase.REQUESTING_ACCESS -> "Permission"
        Phase.CHECKING_ID -> "Checking…"
        Phase.CONFIRMING_ID -> "Verify ID"
        Phase.CONNECTING -> "Connecting…"
        Phase.PAIRING -> "Pairing…"
        Phase.RETRYING -> "Reconnecting…"
        Phase.PAIRED -> if (connection.preview == true) "Preview" else "Live"
    }
    @Composable fun status() {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Canvas(Modifier.size(7.dp)) { drawCircle(color) }
            Text(label, color = color, style = MaterialTheme.typography.labelLarge,
                modifier = Modifier.padding(start = 6.dp).semantics { liveRegion = LiveRegionMode.Polite })
        }
    }
    @Composable fun tools() {
        IconButton(onClick = guide, modifier = Modifier.semantics { contentDescription = "Guide" }) {
            Glyph(Symbol.BOOK)
        }
        IconToggleButton(checked = diagnostics, onCheckedChange = { toggle() },
            modifier = Modifier.semantics { contentDescription = "Diagnostics" }) { Glyph(Symbol.PULSE) }
    }
    if (compact) {
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Image(painterResource(R.drawable.ic_launcher), null, modifier = Modifier.size(34.dp))
            Spacer(Modifier.width(10.dp))
            if (wide && LocalDensity.current.fontScale < 1.3f) {
                Text("HandsFree", fontSize = 20.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.width(14.dp))
            }
            Box(Modifier.weight(1f)) { status() }
            tools()
            stop()
        }
        return
    }
    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Image(painterResource(R.drawable.ic_launcher), null, modifier = Modifier.size(42.dp))
            Column(Modifier.weight(1f).padding(start = 10.dp)) {
                Text("HandsFree", fontSize = 22.sp, letterSpacing = (-0.6).sp, fontWeight = FontWeight.Bold)
                if (!expanded) status()
            }
            if (!expanded) tools()
        }
        if (expanded) Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) { status() }
            tools()
        }
    }
}

@Composable
internal fun Diagnostics(state: ControllerState) {
    val sample = state.sample
    val angles = String.format(
        Locale.US, "Roll %+.1f°   Pitch %+.1f°\ndt %.1f ms   Taps %d",
        sample.roll, sample.pitch, sample.dt * 1_000, state.clicks
    )
    Column(Modifier.fillMaxWidth().padding(bottom = 10.dp)
        .background(Ink, ControlShape).padding(14.dp)) {
        Text("Diagnostics · ${state.connection.phase.name.lowercase()}", color = Mint, fontWeight = FontWeight.Bold)
        Text("$angles\nResult  ${state.lastResult}", color = Color.White, fontFamily = FontFamily.Monospace, fontSize = 13.sp)
        state.gestureSettings?.let { settings ->
            Text(buildString {
                append("${settings.enabledCount} of 7 gestures enabled")
                if (settings.enabledCount == 0) append(" · Tracking only")
                if (settings.enabledCount > 0 && settings.requireFist) append(" · Fist lock")
                if (settings.enabledCount > 0 && settings.pointScroll) append(" · One-finger scrolling")
            }, color = Mint, modifier = Modifier.padding(top = 8.dp))
        }
    }
}

@Composable
private fun Pairing(state: ControllerState, connect: (String, String) -> Unit, cancel: () -> Unit, compact: Boolean) {
    val focus = LocalFocusManager.current
    var host by remember { mutableStateOf(state.host) }
    // The code lives in this composition until Connect. Never put it in saved state.
    val code = remember { TextFieldState() }
    val ready = privateAddress(host.trim()) && validCode(code.text.toString()) && state.available
    val busy = state.connection.phase != Phase.OFFLINE
    val badHost = code.text.isNotEmpty() && !privateAddress(host.trim())
    fun submit() {
        if (ready && !busy) {
            focus.clearFocus()
            connect(host.trim(), code.text.toString())
            code.clearText()
            code.undoState.clearHistory()
        }
    }
    Column(
        Modifier.widthIn(max = 470.dp).fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center
    ) {
        if (!compact) Box(Modifier.widthIn(max = 300.dp).fillMaxWidth().aspectRatio(300f / 140f)) {
            Canvas(Modifier.matchParentSize()) {
                val u = size.width / 300
                for (x in 18..282 step 12) for (y in 12..132 step 12) {
                    if (kotlin.math.hypot((x - 150) / 145f, (y - 72) / 70f) < 1) {
                        drawCircle(Rule, u, Offset(x * u, y * u))
                    }
                }
            }
            Image(painterResource(R.drawable.pairing), null, modifier = Modifier.matchParentSize())
        }
        Text(
            "Connect to your computer", textAlign = TextAlign.Center, fontWeight = FontWeight.Bold,
            fontSize = 28.sp, lineHeight = 33.sp, letterSpacing = (-0.8).sp,
            modifier = Modifier.padding(top = 12.dp).semantics { heading() }
        )
        Text(
            "Start HandsFree on your computer. Enter the IP and six-digit code it shows.",
            color = Muted, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 8.dp, bottom = 22.dp)
        )
        Column(
            Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(24.dp)).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            val textColors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = Paper, unfocusedContainerColor = Paper, unfocusedBorderColor = Rule
            )
            OutlinedTextField(
                value = host, enabled = !busy,
                onValueChange = { if (it.length <= 30) host = it },
                label = { Text("Computer IP") }, placeholder = { Text("192.168.1.12") },
                singleLine = true, isError = badHost, colors = textColors, shape = ControlShape,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false, imeAction = ImeAction.Next),
                modifier = Modifier.fillMaxWidth()
            )
            if (badHost) Text("Use the private IPv4 address without a port.", color = Alert)
            OutlinedSecureTextField(
                state = code, enabled = !busy,
                inputTransformation = InputTransformation {
                    if (length > 6 || asCharSequence().any { it !in '0'..'9' }) revertAllChanges()
                },
                label = { Text("Pairing code") }, colors = textColors,
                textObfuscationMode = TextObfuscationMode.Hidden, shape = ControlShape,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Done),
                onKeyboardAction = { submit() },
                // Keep the field editable and its position and length available
                // to accessibility, without publishing the raw pairing digits.
                modifier = Modifier.fillMaxWidth().semantics {
                    val masked = AnnotatedString("•".repeat(code.text.length))
                    isSensitiveData = true
                    editableText = masked
                    inputText = masked
                }
            )
            val message = connectionMessage(state.connection)
            if (message != null) Text(message, color = if (busy) Muted else Alert,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            Button(
                onClick = { if (busy) cancel() else submit() }, enabled = ready || busy,
                shape = ControlShape, modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp),
                colors = ButtonDefaults.buttonColors(disabledContainerColor = Rule, disabledContentColor = Muted)
            ) {
                Text(if (busy) "Cancel" else "Connect", fontSize = 17.sp, fontWeight = FontWeight.Bold)
            }
        }
        Text(
            "Use the same trusted Wi-Fi. Check the Computer ID before sharing your code.",
            color = Muted, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 16.dp)
        )
    }
}

@Composable
private fun ComputerCheck(host: String, id: ComputerId, confirm: () -> Unit, cancel: () -> Unit) {
    var expanded by remember(id) { mutableStateOf(false) }
    BackHandler(onBack = cancel)
    Column(
        Modifier.widthIn(max = 470.dp).fillMaxSize().verticalScroll(rememberScrollState())
            .padding(vertical = 16.dp).semantics { paneTitle = "Check Computer ID" },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically)
    ) {
        Text(
            "Check Computer ID", fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
            fontSize = 28.sp, lineHeight = 34.sp, modifier = Modifier.semantics { heading() }
        )
        Text("Compare these four groups with the Computer ID shown on your computer at $host.",
            color = Muted, textAlign = TextAlign.Center)
        Column(
            Modifier.fillMaxWidth().background(Ink, RoundedCornerShape(24.dp)).padding(18.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            val fingerprintStyle = MaterialTheme.typography.bodyLarge.copy(textDirection = TextDirection.Ltr)
            Text(
                id.display, color = Mint, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold,
                fontSize = 23.sp, lineHeight = 32.sp, textAlign = TextAlign.Center, style = fingerprintStyle,
                modifier = Modifier.padding(vertical = 10.dp).clearAndSetSemantics {
                    // Speak each character so a group of digits is never read as a number.
                    contentDescription = id.display.split(' ').joinToString(", ") { it.toList().joinToString(" ") }
                }
            )
            TextButton(onClick = { expanded = !expanded }, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(if (expanded) "Hide full SHA-256" else "Show full SHA-256", color = Color.White)
            }
            if (expanded) SelectionContainer {
                Text(id.fingerprint.chunked(4).joinToString(" "), color = Mint,
                    fontFamily = FontFamily.Monospace, fontSize = 15.sp, lineHeight = 22.sp,
                    textAlign = TextAlign.Center, style = fingerprintStyle, modifier = Modifier.padding(top = 6.dp))
            }
        }
        Text("If the IDs differ, cancel. Your pairing code stays on this phone until you confirm.",
            textAlign = TextAlign.Center, color = Muted)
        Button(onClick = confirm, shape = ControlShape, modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp)) {
            Text("IDs match", fontSize = 17.sp, fontWeight = FontWeight.Bold)
        }
        OutlinedButton(onClick = cancel, shape = ControlShape, modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp)) {
            Text("Cancel", fontSize = 17.sp, fontWeight = FontWeight.Bold)
        }
    }
}

private fun connectionMessage(connection: Connection): String? = when (connection.error) {
    "identity_unavailable" -> "Can’t read the Computer ID. Check Wi-Fi, the IP and the version of HandsFree on your computer."
    "identity_invalid" -> "Can’t verify this computer’s certificate. Check the IP, date and time on both devices."
    "identity_changed" -> "The secure connection failed. Verify the Computer ID again before pairing."
    "network_denied" -> "Allow Nearby devices to connect to your computer. Check HandsFree permissions in Android Settings, then enter the code again."
    "pairing_failed" -> "That code didn't match. Enter the code on your computer."
    "pairing_limited" -> "Too many attempts. Wait 30 seconds and try again."
    "controller_busy" -> "Disconnect the other phone first."
    "incompatible_server" -> "This server does not support HandsFree v2. Check the IP and update the computer app."
    "session_ended" -> "Session ended on the computer. Enter its new code to reconnect."
    "stop_timeout" -> "Computer didn’t confirm Stop all. Disconnected for safety."
    "replay_timeout" -> "Video replay did not respond. Disconnected for safety."
    "camera_timeout" -> "Camera did not respond. Disconnected for safety."
    else -> if (connection.phase == Phase.RETRYING) "Check your Wi-Fi, server and IP. Retrying…" else null
}
