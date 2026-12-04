package com.sunlink.svitgrid.ui.redesign

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.sunlink.svitgrid.ui.designsystem.LocalSunLinkColors
import com.sunlink.svitgrid.ui.designsystem.SunLinkTypography
import com.sunlink.svitgrid.ui.designsystem.sunLinkDarkColors

/**
 * Stage 93 — Control section, view-only. There are deliberately no buttons
 * that could execute a command; write functions values are catalog metadata only.
 */
@Composable
fun ControlScreen() {
    CompositionLocalProvider(LocalSunLinkColors provides sunLinkDarkColors()) {
        ControlContent()
    }
}

@Composable
private fun ControlContent() {
    val colors = LocalSunLinkColors.current
    val counts = ControlCatalog.counts()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(colors.background)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text("Control", style = SunLinkTypography.headline, color = colors.textPrimary)
        Text(
            "Режим перегляду · запис заборонений",
            style = SunLinkTypography.caption,
            color = colors.error
        )
        Text(
            "Жодна команда не підтверджена для SUN-12K-SG02LP1-EU-AM3. Сімейна карта не є підтвердженням моделі. Кнопок виконання навмисно немає.",
            style = SunLinkTypography.caption,
            color = colors.textSecondary
        )

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            ControlCatalog.levels.forEach { level ->
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .background(colors.surface, RoundedCornerShape(10.dp))
                        .border(1.dp, colors.border, RoundedCornerShape(10.dp))
                        .padding(8.dp)
                ) {
                    Column {
                        Text(level.id, style = SunLinkTypography.caption, color = colors.textSecondary, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("${counts[level.id] ?: 0}", style = SunLinkTypography.mono, color = colors.textPrimary)
                    }
                }
            }
        }

        ControlCatalog.capabilities.forEach { cap ->
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(colors.surface, RoundedCornerShape(12.dp))
                    .border(1.dp, colors.border, RoundedCornerShape(12.dp))
                    .padding(12.dp)
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(cap.name, style = SunLinkTypography.body, color = colors.textPrimary)
                    Text(cap.id, style = SunLinkTypography.mono.copy(fontSize = 10.sp), color = colors.textSecondary)
                    Text(
                        "Адреса ${cap.address} · FC0${cap.fc} · ${cap.type} · ${cap.unit} · масштаб ${cap.scale} · ${cap.min}–${cap.max}",
                        style = SunLinkTypography.caption, color = colors.textSecondary
                    )
                    Text(
                        "${cap.confidence.id} · ризик ${cap.risk} · ${cap.note}",
                        style = SunLinkTypography.caption,
                        color = if (cap.confidence == ControlConfidence.CONFLICT || cap.risk == "critical") colors.warning else colors.textSecondary
                    )
                }
            }
        }

        Text(
            "SOC@256 vs Power@256 / SOC@268 — конфлікт адресації вимагає фізичної перевірки.",
            style = SunLinkTypography.caption, color = colors.textSecondary
        )
    }
}
