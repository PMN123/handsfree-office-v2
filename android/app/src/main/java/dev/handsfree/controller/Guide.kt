package dev.handsfree.controller

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun HelpSheet(state: ControllerState, diagnostics: Boolean, stop: () -> Unit, close: () -> Unit) {
    ModalBottomSheet(
        onDismissRequest = close, containerColor = Paper,
        sheetState = rememberBottomSheetState(
            initialValue = SheetValue.Hidden,
            enabledValues = setOf(SheetValue.Hidden, SheetValue.Expanded)
        )
    ) {
        Row(Modifier.padding(horizontal = 22.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                if (diagnostics) "Diagnostics" else "Guide", fontSize = 25.sp, fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f).semantics { heading() }
            )
            TextButton(onClick = close) { Text("Done", fontSize = 16.sp) }
        }
        if (state.ready) {
            OutlinedButton(onClick = stop, modifier = Modifier.fillMaxWidth().padding(horizontal = 22.dp)) {
                Text("Stop all", color = Alert)
            }
        }
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 22.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            if (diagnostics) {
                Diagnostics(state)
                Tip("Check direction", "Start motion. Lower the right edge for positive roll or the top edge for positive pitch. Recenter from the controller if resting angles are off.")
                Tip("Check input", "Taps count clicks sent from the phone. The result comes from your computer. The frame interval is shown in milliseconds.")
                return@Column
            }
            Tip("Connect", "Start HandsFree in LAN mode on your computer. Use its private IPv4 address and code on the same trusted Wi-Fi. Only confirm if all four groups of the Computer ID match. Preview simulates actions. Live controls the computer.")
            Tip("Motion", "Hold your screen face up in portrait or landscape. Start motion, then lower the screen’s right edge to go right or its top edge to go down. Recenter changes the neutral angle. Start motion again if the display rotates.")
            Tip("Voice", "Tap Listen and say one short command, like “new tab”. Android speech can use a network service. Stop cancels listening. To send an email, listen again and say “confirm send” within 12 seconds.")
            HorizontalDivider(color = Rule)
            if (state.connection.mockCamera) {
                Tip("Hand gestures", "Enable plays a recording on your computer. Your webcam stays off. Watch Activity for the gestures recognized in the video.")
            } else {
                Tip("Hand gestures", "Enable uses the computer camera, even in Preview. Show one hand. Form the pose before moving and pause briefly to repeat.")
            }
            Tip("Fist lock", "In Customize on the computer, choose which gestures to enable. With Fist lock on, close your fist with your thumb tucked. Hold still for 0.65 seconds, then start one gesture within 5 seconds. Repeat for each gesture.")
            Tip("Scroll", "Hold up your index finger alone to scroll up, or your pinky alone to scroll down.")
            Tip("One-finger scrolling", "If lifting your little finger is difficult, choose One-finger scrolling on your computer. Point, move your hand up or down, and lower your finger to stop.")
            Tip("Tabs", "Swipe sideways with your index and middle fingers raised.")
            Tip("Zoom", "Raise your index, middle and ring fingers, then move up to zoom in or down to zoom out.")
            Tip("History", "Swipe an open palm left to go back or right to go forward.")
            Tip("Click", "Touch your thumb to your index finger with the other three fingers straight. Release before clicking again.")
            Tip("Switch apps", "Relax your hand after a swipe. Hold an open palm still for two seconds, then swipe sideways to choose. Close your fist with your thumb tucked to confirm or leave the frame to cancel.")
            HorizontalDivider(color = Rule)
            Tip("Stop all", "Stop inputs and cancel pending confirmation without unpairing. The screen stays awake while controls are active. Leaving HandsFree disconnects the phone and stops inputs. After a network drop, controls stay off when you reconnect.")
            Tip("Diagnostics", "Tap the pulse icon beside Guide for connection status, angles, frame interval, taps and the latest result.")
        }
    }
}

@Composable
private fun Tip(title: String, body: String) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(title, color = Sea, fontWeight = FontWeight.Bold, modifier = Modifier.semantics { heading() })
        Text(body, color = Ink)
    }
}
