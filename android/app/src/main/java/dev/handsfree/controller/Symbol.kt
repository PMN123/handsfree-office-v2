package dev.handsfree.controller

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.material3.LocalContentColor
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Decorative symbols in a 24×24 view box. The enclosing controls carry text or accessibility labels. */
internal enum class Symbol(val path: String, val filled: Boolean = false) {
    BOOK("M12 6 Q6 2 1.5 5 V20 Q6 17 12 21 Q18 17 22.5 20 V5 Q18 2 12 6 V21"),
    PULSE("M1 12 H6 L10 3 L14 21 L18 12 H23"),
    MIC("M9 5 C9 1 15 1 15 5 V12 C15 16 9 16 9 12 Z M5 10 V12 C5 21 19 21 19 12 V10 M12 19 V22 M7 22 H17"),
    HAND("M5 13 V7 Q6.5 4 8 7 V12 V4 Q9.5 1 11 4 V11 V2.5 Q12.5 0 14 2.5 V11 V4 Q15.5 1 17 4 V14 L19 11 Q23 8 21 14 L18 20 Q16 23 12 23 Q5 23 5 16 Z"),
    PLAY("M5 3 Q5 1 7 2 L21 11 Q22 12 21 13 L7 22 Q5 23 5 21 Z", true),
    STOP("M4 4 H20 V20 H4 Z", true),
    SCOPE("M21 12 A9 9 0 1 1 3 12 A9 9 0 1 1 21 12 M1 12 H7 M17 12 H23 M12 1 V7 M12 17 V23"),
    CLICK("M10 21 A9 9 0 1 1 21 11 M12 12 L16 22 L17 17 L22 16 Z M17 17 L22 22"),
    CLOCK("M22 12 A10 10 0 1 1 2 12 A10 10 0 1 1 22 12 M12 5 V12 H5")
}

@Composable
internal fun Glyph(symbol: Symbol, size: Dp = 22.dp, color: Color = LocalContentColor.current) {
    val path = remember(symbol) { PathParser().parsePathString(symbol.path).toPath() }
    Canvas(Modifier.size(size)) {
        scale(this.size.width / 24f, pivot = Offset.Zero) {
            drawPath(path, color, style = if (symbol.filled) Fill else Stroke(1.85f, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}
