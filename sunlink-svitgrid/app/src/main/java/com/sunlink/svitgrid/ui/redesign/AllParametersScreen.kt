package com.sunlink.svitgrid.ui.redesign

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.sunlink.svitgrid.data.dto.MeasurementValueDto
import com.sunlink.svitgrid.data.dto.TelemetryFullDto
import com.sunlink.svitgrid.ui.designsystem.LocalSunLinkColors
import com.sunlink.svitgrid.ui.designsystem.SunLinkColors
import com.sunlink.svitgrid.ui.designsystem.SunLinkTypography
import com.sunlink.svitgrid.ui.designsystem.sunLinkDarkColors
import com.sunlink.svitgrid.viewmodel.MainViewModel
import java.util.Locale

internal data class ParamItem(
    val category: String,
    val apiName: String,
    val label: String,
    val value: MeasurementValueDto?,
    val group: ParamGroupKey
)

private data class ParamGroupData(val key: ParamGroupKey, val items: List<ParamItem>)

private val PARAM_LABELS = mapOf(
    "battery.soc" to "Рівень заряду (SOC)",
    "battery.voltage" to "Напруга батареї",
    "battery.current" to "Струм батареї",
    "battery.power" to "Потужність батареї",
    "battery.temperature" to "Температура батареї",
    "battery.daily_charge_energy" to "Заряд батареї за добу",
    "battery.daily_discharge_energy" to "Розряд батареї за добу",
    "pv.pv1_voltage" to "Напруга PV1",
    "pv.pv1_current" to "Струм PV1",
    "pv.pv1_power" to "Потужність PV1",
    "pv.pv2_voltage" to "Напруга PV2",
    "pv.pv2_current" to "Струм PV2",
    "pv.pv2_power" to "Потужність PV2",
    "pv.pv3_voltage" to "Напруга PV3",
    "pv.pv3_current" to "Струм PV3",
    "pv.pv3_power" to "Потужність PV3",
    "pv.total_power" to "Загальна потужність PV",
    "pv.daily_energy" to "Генерація за добу",
    "pv.total_energy" to "Генерація всього",
    "grid.power" to "Активна потужність мережі",
    "grid.voltage_l1" to "Напруга мережі (L1)",
    "grid.voltage_l2" to "Напруга мережі (L2)",
    "grid.frequency" to "Частота мережі",
    "grid.connected" to "Підключення до мережі",
    "grid.import_energy" to "Імпорт за добу",
    "grid.export_energy" to "Експорт за добу",
    "load.power" to "Потужність навантаження",
    "load.voltage" to "Напруга навантаження",
    "load.current" to "Струм навантаження",
    "load.energy" to "Споживання за добу",
    "inverter.dc_temperature" to "Температура інвертора (DC)",
    "inverter.ac_temperature" to "Температура інвертора (AC)"
)

private val FIELD_LABELS = mapOf(
    "power" to "Потужність",
    "voltage" to "Напруга",
    "current" to "Струм",
    "temperature" to "Температура",
    "dc_temperature" to "Температура (DC)",
    "ac_temperature" to "Температура (AC)",
    "frequency" to "Частота",
    "connected" to "Підключення",
    "status" to "Статус",
    "state" to "Стан",
    "energy" to "Енергія"
)

/**
 * Прямий порт Stitch-екану «Усі параметри»: context header, search input і сім
 * group-catalog секцій з розділювачами. Каталог будується виключно з реальних
 * даних `/api/telemetry/full`; жодних вигаданих параметрів.
 */
@Composable
fun AllParametersScreen(vm: MainViewModel = viewModel()) {
    CompositionLocalProvider(LocalSunLinkColors provides sunLinkDarkColors()) {
        AllParametersContent(vm)
    }
}

@Composable
private fun AllParametersContent(vm: MainViewModel) {
    val full by vm.fullTelemetry.collectAsState()
    val error by vm.fullTelemetryError.collectAsState()
    val colors = LocalSunLinkColors.current
    var query by remember { mutableStateOf("") }
    var selectedGroup by remember { mutableStateOf<ParamGroupKey?>(null) }

    LaunchedEffect(Unit) { vm.loadFullTelemetry() }

    val groups = remember(full) { buildGroups(full) }
    val needle = query.trim()
    val filtered = groups
        .filter { selectedGroup == null || it.key == selectedGroup }
        .map { group -> group.copy(items = group.items.filter { ParameterCatalog.matches(it, needle) }) }
        .filter { it.items.isNotEmpty() }
    val visibleCount = filtered.sumOf { it.items.size }
    val timestamp = formatTelemetryTimestamp(full?.timestamp)
    val subtitle = if (timestamp == "—") "Каталог телеметрії" else "Каталог телеметрії · $timestamp"
    val globalStale = full?.stale == true
    val offline = !error.isNullOrBlank()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(colors.background)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        // Contextual header: title, subtitle and the real visible-parameter count.
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    "Усі параметри",
                    style = SunLinkTypography.headline,
                    color = colors.textPrimary
                )
                Text(subtitle, style = SunLinkTypography.caption, color = colors.textSecondary)
            }
            CountBadge(visibleCount)
        }

        SearchField(query = query, onQueryChange = { query = it })

        CategoryChips(selected = selectedGroup, onSelect = { selectedGroup = it })

        if (offline) {
            Text(error!!, style = SunLinkTypography.caption, color = colors.error)
        }

        when {
            groups.isEmpty() -> CatalogEmptyState("Телеметрія недоступна — реальних параметрів немає")
            visibleCount == 0 -> CatalogEmptyState("Параметрів не знайдено")
            else -> filtered.forEach { group ->
                CatalogueGroup(group, globalStale, offline)
            }
        }
    }
}

@Composable
private fun CountBadge(count: Int) {
    val colors = LocalSunLinkColors.current
    Box(
        modifier = Modifier
            .background(colors.surface, RoundedCornerShape(50))
            .border(1.dp, colors.border, RoundedCornerShape(50))
            .padding(horizontal = 10.dp, vertical = 4.dp)
    ) {
        Text(
            "$count",
            style = SunLinkTypography.mono.copy(fontSize = 11.sp),
            color = colors.textSecondary,
            fontWeight = FontWeight.SemiBold
        )
    }
}

@Composable
private fun SearchField(query: String, onQueryChange: (String) -> Unit) {
    val colors = LocalSunLinkColors.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(colors.surface, RoundedCornerShape(12.dp))
            .border(1.dp, colors.border, RoundedCornerShape(12.dp))
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(
            Icons.Default.Search,
            contentDescription = null,
            tint = colors.textSecondary,
            modifier = Modifier.size(18.dp)
        )
        Spacer(Modifier.width(8.dp))
        Box(modifier = Modifier.weight(1f)) {
            BasicTextField(
                value = query,
                onValueChange = onQueryChange,
                singleLine = true,
                textStyle = SunLinkTypography.body.copy(
                    fontSize = 12.sp,
                    color = colors.textPrimary
                ),
                cursorBrush = SolidColor(colors.primary),
                modifier = Modifier.fillMaxWidth()
            )
            if (query.isEmpty()) {
                Text(
                    "Пошук за назвою або ідентифікатором...",
                    style = SunLinkTypography.body.copy(fontSize = 12.sp),
                    color = colors.textSecondary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
        if (query.isNotEmpty()) {
            IconButton(onClick = { onQueryChange("") }, modifier = Modifier.size(24.dp)) {
                Icon(
                    Icons.Default.Close,
                    contentDescription = "Очистити пошук",
                    tint = colors.textSecondary,
                    modifier = Modifier.size(18.dp)
                )
            }
        }
    }
}

@Composable
private fun CategoryChips(selected: ParamGroupKey?, onSelect: (ParamGroupKey?) -> Unit) {
    val colors = LocalSunLinkColors.current
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        ParameterCatalog.groups.forEach { key ->
            val active = selected == key
            Box(
                modifier = Modifier
                    .background(
                        if (active) colors.primary.copy(alpha = 0.18f) else colors.surface,
                        RoundedCornerShape(50)
                    )
                    .border(1.dp, if (active) colors.primary else colors.border, RoundedCornerShape(50))
                    .padding(horizontal = 9.dp, vertical = 5.dp)
            ) {
                Text(
                    key.label,
                    style = SunLinkTypography.caption,
                    color = if (active) colors.primary else colors.textSecondary,
                    modifier = Modifier.clickable { onSelect(if (active) null else key) }
                )
            }
        }
    }
}

@Composable
private fun CatalogueGroup(group: ParamGroupData, globalStale: Boolean, offline: Boolean) {
    val colors = LocalSunLinkColors.current
    val (label, accent) = groupStyle(group.key, colors)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            label,
            style = SunLinkTypography.caption,
            color = accent,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 4.dp)
        )
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .background(colors.surface, RoundedCornerShape(12.dp))
                .border(1.dp, colors.border, RoundedCornerShape(12.dp))
        ) {
            group.items.forEachIndexed { index, item ->
                if (index > 0) {
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .height(1.dp)
                            .background(colors.border.copy(alpha = 0.6f))
                    )
                }
                CatalogueRow(item, globalStale, offline)
            }
        }
    }
}

@Composable
private fun CatalogueRow(item: ParamItem, globalStale: Boolean, offline: Boolean) {
    val colors = LocalSunLinkColors.current
    val value = item.value
    val number = value?.normalized_value?.toFloat()
    val stale = globalStale || value?.quality == "stale"
    val freshness = freshnessOf(
        stale = stale,
        quality = value?.quality,
        confidence = value?.confidence,
        online = if (offline) false else null
    )
    val unverified = isUnverifiedGridVoltage(item.category, item.apiName)
    val unavailable = !ParameterCatalog.available(value) || unverified
    val modelCompatible = value?.confidence == "model_compatible"

    val status = ParameterCatalog.statusOf(value, stale, item.category, item.apiName.substringAfterLast('.'))
    val statusColor = when {
        unverified -> colors.warning
        unavailable -> colors.textSecondary
        stale || freshness == Freshness.STALE -> colors.load
        freshness == Freshness.PROVISIONAL -> colors.warning
        modelCompatible -> colors.primary
        else -> colors.battery
    }
    val dotColor = when {
        unverified -> colors.warning
        unavailable -> colors.offline
        stale || freshness == Freshness.STALE -> colors.load
        modelCompatible -> colors.primary
        freshness == Freshness.PROVISIONAL -> colors.warning
        else -> colors.success
    }
    val displayValue = if (unavailable || number == null) "—" else formatQuantity(number, ParameterCatalog.unitOf(value))
    val valueColor = when {
        unavailable -> colors.textSecondary
        stale || freshness == Freshness.STALE -> colors.load
        else -> colors.textPrimary
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
            Text(
                item.label,
                style = SunLinkTypography.body.copy(fontSize = 12.sp),
                color = if (unavailable) colors.textSecondary else colors.textPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Text(
                item.apiName,
                style = SunLinkTypography.mono.copy(fontSize = 11.sp),
                color = colors.textSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(displayValue, style = SunLinkTypography.mono.copy(fontSize = 12.sp), color = valueColor)
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Box(Modifier.size(6.dp).background(dotColor, CircleShape))
                Text(status, style = SunLinkTypography.caption, color = statusColor)
            }
        }
    }
}

@Composable
private fun CatalogEmptyState(text: String) {
    val colors = LocalSunLinkColors.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .background(colors.surface, RoundedCornerShape(12.dp))
            .border(1.dp, colors.border, RoundedCornerShape(12.dp))
            .padding(16.dp)
    ) {
        Text(text, style = SunLinkTypography.caption, color = colors.textSecondary)
    }
}

@Composable
private fun groupStyle(key: ParamGroupKey, colors: SunLinkColors): Pair<String, Color> =
    when (key) {
        ParamGroupKey.BATTERY -> "Батарея" to colors.battery
        ParamGroupKey.PV -> "Сонце (PV)" to colors.solar
        ParamGroupKey.GRID -> "Мережа" to colors.grid
        ParamGroupKey.LOAD -> "Навантаження" to colors.load
        ParamGroupKey.ENERGY -> "Енергія" to colors.textSecondary
        ParamGroupKey.TEMPERATURE -> "Температура" to colors.textSecondary
        ParamGroupKey.INVERTER -> "Інвертор" to colors.textSecondary
        ParamGroupKey.STATUS -> "Стан" to colors.textSecondary
        ParamGroupKey.SYSTEM -> "Система" to colors.textSecondary
    }

private fun buildGroups(full: TelemetryFullDto?): List<ParamGroupData> {
    val items = full?.categories.orEmpty().flatMap { (category, fields) ->
        fields.orEmpty().map { (field, value) ->
            ParamItem(
                category = category,
                apiName = field,
                label = parameterLabel(category, field),
                value = value,
                group = ParameterCatalog.groupOf(category, field)
            )
        }
    }
    return ParameterCatalog.groups.mapNotNull { key ->
        val groupItems = items.filter { it.group == key }.sortedBy { it.apiName }
        if (groupItems.isEmpty()) null else ParamGroupData(key, groupItems)
    }
}

private fun parameterLabel(category: String, field: String): String =
    PARAM_LABELS["$category.$field"]
        ?: FIELD_LABELS[field]
        ?: field.replace('_', ' ').replaceFirstChar { it.uppercase() }


private fun formatQuantity(value: Float, unit: String?): String {
    val number = "%.2f".format(Locale.US, value)
        .trimEnd('0').trimEnd('.')
        .let { if (it == "-0") "0" else it }
    val cleanUnit = unit?.trim().orEmpty()
    return if (cleanUnit.isEmpty()) number else "$number $cleanUnit"
}
