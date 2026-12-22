package com.nhom21.english_learning_app.features.profile

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.nhom21.english_learning_app.BuildConfig
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun ContactUsScreen(
    onBack: () -> Unit,
    viewModel: ContactUsViewModel = hiltViewModel(),
) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val colors = roundColors()
    val draft by viewModel.draft.collectAsStateWithLifecycle()
    val opening by viewModel.openingEmail.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    val info = remember {
        ContactDeviceInfo(
            version = "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})",
            device = "${Build.MANUFACTURER} ${Build.MODEL}",
            android = "${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
        )
    }
    val emailLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        viewModel.emailReturned()
    }

    LaunchedEffect(viewModel, lifecycle, snackbar, context) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            viewModel.outcome.collect { outcome ->
                val message = when (outcome) {
                    ContactOutcome.RETURNED_FROM_EMAIL -> "Đã mở ứng dụng email. Nhấn Gửi để hoàn tất."
                    ContactOutcome.COPY_ADDRESS -> {
                        val recipient = BuildConfig.ADMIN_EMAIL
                        context.getSystemService(ClipboardManager::class.java)
                            .setPrimaryClip(ClipData.newPlainText("Địa chỉ email Owla", recipient))
                        "Chưa có ứng dụng email. Đã sao chép $recipient."
                    }
                }
                snackbar.showSnackbar(message)
            }
        }
    }

    ProfileSettingsFrame("Liên hệ", onBack, snackbar) {
        Text(
            "Ứng dụng email sẽ mở bản nháp. Bạn bấm Gửi trong ứng dụng đó để hoàn tất.",
            style = OwlaType.body,
            color = colors.ink,
        )
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("Loại phản hồi", Modifier.semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ContactCategory.entries.forEach { category ->
                    val selected = draft.category == category
                    FilterChip(
                        selected = selected,
                        onClick = { viewModel.selectCategory(category) },
                        label = { Text(category.label, style = OwlaType.body) },
                        enabled = !opening,
                        leadingIcon = if (selected) {
                            { Icon(Icons.Filled.Check, contentDescription = null) }
                        } else null,
                        colors = FilterChipDefaults.filterChipColors(
                            containerColor = colors.surface,
                            labelColor = colors.ink,
                            selectedContainerColor = lerp(colors.surface, colors.primaryFace, 0.12f),
                            selectedLabelColor = colors.accentInk,
                            selectedLeadingIconColor = colors.accentInk,
                        ),
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    )
                }
            }
        }

        OutlinedTextField(
            value = draft.body,
            onValueChange = viewModel::updateBody,
            modifier = Modifier.fillMaxWidth(),
            label = { Text("Nội dung") },
            supportingText = {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    Text("${draft.characterCount}/${ContactDraft.MaxCharacters}", style = OwlaType.caption.copy(fontSize = 14.sp))
                }
            },
            enabled = !opening,
            minLines = 4,
            maxLines = 6,
            textStyle = OwlaType.body,
            shape = RoundedCornerShape(20.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = colors.surface,
                unfocusedContainerColor = colors.surface,
                focusedBorderColor = colors.accentInk,
                unfocusedBorderColor = colors.accentInk,
                focusedTextColor = colors.ink,
                unfocusedTextColor = colors.ink,
                focusedLabelColor = colors.accentInk,
                unfocusedLabelColor = colors.ink,
                focusedSupportingTextColor = colors.ink,
                unfocusedSupportingTextColor = colors.ink,
                cursorColor = colors.accentInk,
            ),
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = {
                focus.clearFocus()
                keyboard?.hide()
            }),
        )

        ContactInfo(info)

        Owla3DButton(
            text = "Mở email",
            enabled = draft.canOpenEmail && !opening,
            isLoading = opening,
            height = 56.dp,
            pressDepth = 6.dp,
            textColor = colors.primaryLabel,
            labelStyle = OwlaType.button.copy(fontSize = 18.sp, lineHeight = 24.sp),
            onClick = openEmail@{
                val email = viewModel.beginOpening(info) ?: return@openEmail
                focus.clearFocus()
                keyboard?.hide()
                val intent = email.toIntent()
                try {
                    if (intent.resolveActivity(context.packageManager) == null) viewModel.emailUnavailable()
                    else emailLauncher.launch(intent)
                } catch (_: ActivityNotFoundException) {
                    viewModel.emailUnavailable()
                } catch (_: SecurityException) {
                    viewModel.emailUnavailable()
                }
            },
        )
    }
}

@Composable
private fun ContactInfo(info: ContactDeviceInfo) {
    var expanded by rememberSaveable { mutableStateOf(false) }
    val colors = roundColors()
    val shape = RoundedCornerShape(20.dp)
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = shape,
        color = colors.surface,
        border = BorderStroke(2.dp, colors.border),
    ) {
        Column {
            Row(
                Modifier.fillMaxWidth().heightIn(min = 48.dp).clip(shape)
                    .clickable(role = Role.Button) { expanded = !expanded }
                    .semantics { stateDescription = if (expanded) "Đã mở rộng" else "Đã thu gọn" }
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("Thông tin gửi kèm", Modifier.weight(1f), style = OwlaType.body, color = colors.ink)
                Icon(
                    if (expanded) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore,
                    contentDescription = null,
                    tint = colors.accentInk,
                )
            }
            if (expanded) {
                Column(
                    Modifier.padding(start = 16.dp, end = 16.dp, bottom = 12.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    info.lines().forEach { Text(it, style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.ink) }
                }
            }
        }
    }
}

internal fun ContactEmail.toIntent(): Intent {
    val mailto = Uri.parse("mailto:$recipient?subject=${Uri.encode(subject)}&body=${Uri.encode(body)}")
    return Intent(Intent.ACTION_SENDTO, mailto)
        .putExtra(Intent.EXTRA_EMAIL, arrayOf(recipient))
        .putExtra(Intent.EXTRA_SUBJECT, subject)
        .putExtra(Intent.EXTRA_TEXT, body)
}
