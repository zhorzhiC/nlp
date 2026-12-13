package com.nlp.scientificrag

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nlp.scientificrag.ui.MarkdownText
import java.util.Locale

private val Ink = Color(0xFF102F47)
private val Accent = Color(0xFF147D70)
private val Secondary = Color(0xFF586B7A)
private fun number(value: Double) = String.format(Locale.US, "%.3f", value)
private fun seconds(value: Double) = String.format(Locale.US, "%.2f с", value)
private fun methodName(method: String) = when (method) { "dense" -> "BGE-M3"; "hybrid" -> "Гибрид"; else -> method.uppercase() }
private fun reasonName(reason: String?) = when (reason) {
    "no_context" -> "Нет контекста"
    "insufficient_evidence" -> "Недостаточно сведений"
    "citation_validation_failed" -> "Цитаты не подтверждены"
    "empty_answer" -> "Пустой ответ модели"
    else -> "Причина не сохранена"
}

@Composable
fun ExperimentsPanel(model: ScientificViewModel) {
    var section by rememberSaveable { mutableIntStateOf(0) }
    val sectionStates = rememberSaveableStateHolder()
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("Результаты", "Сравнить методы", "Аналитика").forEachIndexed { index, label ->
                FilterChip(selected = section == index, onClick = { section = index }, label = { Text(label) })
            }
        }
        Box(Modifier.weight(1f)) {
            sectionStates.SaveableStateProvider(section) {
                when (section) {
                    0 -> ResultsPanel(model.state.results, model.state.refreshingResults) { model.refreshResults(notify = true) }
                    1 -> ComparePanel(model)
                    else -> AnalyticsPanel(model.state.results)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ChoiceChips(label: String, values: List<Int>, selected: Int, choose: (Int) -> Unit, enabled: Boolean = true) {
    Text(label, color = Secondary, fontSize = 12.sp, modifier = Modifier.padding(top = 8.dp))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        values.forEach { value ->
            FilterChip(selected = value == selected, onClick = { choose(value) }, enabled = enabled, label = { Text(value.toString()) })
        }
    }
}

@Composable
fun MetricGuide() {
    var expanded by rememberSaveable { mutableStateOf(false) }
    TextButton(onClick = { expanded = !expanded }, contentPadding = PaddingValues(0.dp)) {
        Text(if (expanded) "Скрыть пояснения метрик" else "Что означают метрики?")
    }
    if (expanded) Surface(color = Color.White, shape = RoundedCornerShape(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Все показатели качества — от 0 до 1; больше — лучше.", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            listOf(
                "Recall@k — доля эталонных абзацев, найденная среди первых k уникальных абзацев.",
                "MRR@k — обратная позиция первого подходящего абзаца: 1, если он первый; 0, если его нет в первых k.",
                "nDCG@k — качество порядка результатов: подходящие абзацы в начале списка получают больший вес.",
                "Answer F1 — совпадение слов ответа с эталоном. Не гарантирует фактическую верность.",
                "Evidence F1 — совпадение подтверждающих абзацев с эталонными доказательствами.",
                "Отказ · precision — доля вопросов без ответа в статье среди отказов. Recall — доля таких вопросов, на которые система отказалась отвечать.",
                "Медиана — время типичного запроса. P95 — время, в которое уложились не менее 95% запросов.",
                "Тестовые эталоны относятся к англоязычным статьям QASPER. Русские статьи участвуют в поиске; отдельной оценки их ответов здесь нет."
            ).forEach { Text(it, fontSize = 12.sp, lineHeight = 19.sp, color = Secondary) }
        }
    }
}

@Composable
private fun ComparePanel(model: ScientificViewModel) {
    val state = model.state
    var input by rememberSaveable { mutableStateOf("") }
    var depth by rememberSaveable { mutableIntStateOf(5) }
    var size by rememberSaveable { mutableIntStateOf(512) }
    LazyColumn(Modifier.fillMaxSize().imePadding(), contentPadding = PaddingValues(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            ModelSelector(state, model::selectModel, model::refreshModels)
            Column(Modifier.padding(horizontal = 18.dp)) {
                Text("Один вопрос · три метода", fontWeight = FontWeight.Bold, fontSize = 21.sp)
                Text("Общая модель, одинаковый размер фрагмента и глубина поиска. Каждый метод формирует свой ответ.",
                    color = Secondary, fontSize = 13.sp, modifier = Modifier.padding(vertical = 8.dp))
                state.selectedPaper?.let { paper ->
                    Text("По статье: ${paper.title}", fontSize = 12.sp, color = Accent)
                    TextButton(onClick = { model.choosePaper(null) }, enabled = !state.sending) { Text("Искать по всей библиотеке") }
                } ?: Text("Поиск по всей библиотеке", fontSize = 12.sp, color = Secondary)
                OutlinedTextField(input, { if (it.length <= 2000) input = it }, label = { Text("Вопрос для сравнения") },
                    modifier = Modifier.fillMaxWidth().padding(top = 12.dp), minLines = 2, maxLines = 5, enabled = !state.sending)
                ChoiceChips("Глубина поиска · фрагменты", listOf(3, 5, 10), depth, { depth = it }, !state.sending)
                ChoiceChips("Размер фрагмента · токены", listOf(256, 512, 1024), size, { size = it }, !state.sending)
                Text("Время включает текущую загрузку ПК и прогрев моделей. Один запрос не заменяет оценку на наборе вопросов.",
                    fontSize = 11.sp, color = Secondary, modifier = Modifier.padding(vertical = 8.dp))
                if (state.models.any { it.id == state.selectedModel && it.provider == "yandex" }) {
                    Text("Сравнение выполнит три облачных запроса.", fontSize = 12.sp, color = Secondary)
                }
                Button(onClick = { model.compare(input, size, depth) },
                    enabled = input.isNotBlank() && !state.sending && state.models.any { it.id == state.selectedModel && it.available },
                    modifier = Modifier.fillMaxWidth()) {
                    if (state.comparing) {
                        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Color.White)
                        Spacer(Modifier.width(8.dp))
                    }
                    Text(if (state.comparing) "Сравниваем три метода…" else "Сравнить методы")
                }
                state.comparisonError?.let { Text(it, color = MaterialTheme.colorScheme.error, fontSize = 13.sp) }
            }
        }
        state.comparison?.let { comparison ->
            item {
                Column(Modifier.padding(horizontal = 18.dp)) {
                    Text("${comparison.modelName} · ${comparison.chunkSize} ток. · k = ${comparison.topK}",
                        color = Accent, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                    SelectionContainer { Text(comparison.question, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 6.dp)) }
                    Text(if (comparison.paperIds.isEmpty()) "Вся библиотека" else "По выбранной статье", fontSize = 12.sp, color = Secondary)
                    Text("Листайте карточки по горизонтали", color = Secondary, fontSize = 11.sp, modifier = Modifier.padding(top = 6.dp))
                }
            }
            item {
                BoxWithConstraints(Modifier.fillMaxWidth()) {
                    val cardWidth = if (maxWidth >= 840.dp) (maxWidth - 60.dp) / 3 else maxWidth - 44.dp
                    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 18.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        comparison.results.forEach { result ->
                            Card(Modifier.width(cardWidth), colors = CardDefaults.cardColors(containerColor = Color.White)) {
                                Column(Modifier.padding(16.dp)) {
                                    Text(methodName(result.method), fontSize = 18.sp, fontWeight = FontWeight.Bold)
                                    result.error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 12.dp)) }
                                    result.reply?.let { reply ->
                                        Text("Всего ${seconds(reply.totalSeconds)}", color = Accent, fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp))
                                        Text("Поиск ${seconds(reply.retrievalSeconds)} · Ответ ${seconds(reply.generationSeconds)}",
                                            color = Secondary, fontSize = 11.sp)
                                        MarkdownText(reply.answer, Ink, Modifier.padding(vertical = 14.dp))
                                        AnswerDetails(reply) { id, paragraphs -> model.openPaper(id, paragraphs) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun AnswerDetails(reply: ChatReply, open: (String, List<String>) -> Unit) {
    var showFragments by rememberSaveable(reply) { mutableStateOf(false) }
    if (reply.unanswerable) {
        Surface(color = Color(0xFFFFF3DC), shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
            Column(Modifier.padding(12.dp)) {
                Text(reasonName(reply.refusalReason), fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                Text(when (reply.refusalReason) {
                    "citation_validation_failed" -> "Цитата отсутствует, не совпадает с текстом или ссылается на неизвестный источник. Неподтверждённый ответ не опубликован."
                    "insufficient_evidence" -> "Модель сообщила, что найденные фрагменты не дают ответа. Уточните вопрос, выберите статью или увеличьте глубину поиска в сравнении."
                    "no_context" -> "В контекст модели не попало ни одного фрагмента. Проверьте выбранную статью и условия поиска."
                    "empty_answer" -> "Модель вернула пустой текст ответа. Повторите запрос."
                    else -> "В старой истории причина отказа не записана. Для подробностей повторите вопрос."
                }, color = Secondary, fontSize = 12.sp, lineHeight = 19.sp, modifier = Modifier.padding(top = 4.dp))
            }
        }
    }
    reply.sources.orEmpty().forEach { source ->
        OutlinedCard(onClick = { open(source.paperId, source.paragraphIds) },
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
            colors = CardDefaults.outlinedCardColors(containerColor = Color(0xFFF0F7F4))) {
            Column(Modifier.padding(12.dp)) {
                Text("${source.id} · ${source.section}", fontSize = 11.sp, color = Accent, fontWeight = FontWeight.Bold)
                Text(source.title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, modifier = Modifier.padding(vertical = 5.dp))
                Text("“${source.quote}”", fontSize = 12.sp, color = Secondary)
            }
        }
    }
    reply.rejectedCitations.orEmpty().size.takeIf { it > 0 }?.let { count ->
        Text("Отклонено цитат: $count", color = Secondary, fontSize = 11.sp, modifier = Modifier.padding(top = 8.dp))
    }
    val fragments = reply.retrievedFragments
    if (!fragments.isNullOrEmpty()) {
        TextButton(onClick = { showFragments = !showFragments }, contentPadding = PaddingValues(0.dp)) {
            Text(if (showFragments) "Скрыть фрагменты" else "Найденные фрагменты (${fragments.size})")
        }
        if (showFragments) {
            Text("Результаты поиска могут быть нерелевантны. Передача фрагмента модели не означает, что он подтверждает ответ.", fontSize = 11.sp, color = Secondary)
            fragments.forEachIndexed { index, fragment ->
                Surface(color = Color(0xFFF1F4F7), shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                    Column(Modifier.padding(12.dp)) {
                        Text("${index + 1} · ${if (fragment.usedInContext) "Передан модели" else "Не вошёл в контекст"}", fontSize = 11.sp, color = Accent)
                        Text(fragment.title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, modifier = Modifier.padding(top = 4.dp))
                        Text(fragment.section, fontSize = 11.sp, color = Secondary)
                        SelectionContainer { Text(fragment.text, fontSize = 13.sp, lineHeight = 20.sp, modifier = Modifier.padding(top = 8.dp)) }
                        TextButton(onClick = { open(fragment.paperId, fragment.paragraphIds) }) { Text("Открыть в статье") }
                    }
                }
            }
        }
    } else if (reply.unanswerable) {
        Text(if (fragments == null) "Фрагменты для этого ответа не сохранены в истории." else "Поиск не вернул фрагментов.",
            color = Secondary, fontSize = 11.sp, modifier = Modifier.padding(top = 8.dp))
    }
}

@Composable
private fun AnalyticsPanel(results: ExperimentResults) {
    var method by rememberSaveable { mutableStateOf("hybrid") }
    val analytics = results.analytics
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item {
            Text("Разбор сохранённого теста", fontWeight = FontWeight.Bold, fontSize = 21.sp)
            results.model?.model?.let { Text(it, fontSize = 12.sp, color = Secondary, modifier = Modifier.padding(top = 6.dp)) }
            if (results.corpusNote.isNotBlank()) Text(results.corpusNote, fontSize = 12.sp, color = Secondary)
            MetricGuide()
        }
        if (analytics?.status != "available") {
            item { Text("Подробные записи эксперимента недоступны. Обновите результаты после расчёта на компьютере.", color = Secondary) }
        } else {
            items(analytics.methods) { row ->
                Card(colors = CardDefaults.cardColors(containerColor = Color.White)) {
                    Column(Modifier.fillMaxWidth().padding(16.dp)) {
                        Text(methodName(row.method), fontWeight = FontWeight.Bold)
                        val coverage = if (row.questions == 0) 0f else row.answered.toFloat() / row.questions
                        Text("Ответов: ${row.answered} из ${row.questions} · ${String.format(Locale.US, "%.1f", coverage * 100)}%", fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp))
                        LinearProgressIndicator(progress = { coverage }, color = Accent, modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp))
                        Text("Отказов: ${row.refusals} · Ошибок формата: ${row.formatFailures}", fontSize = 12.sp, color = Secondary)
                        Text("Медиана ${seconds(row.medianSeconds)} · P95 ${seconds(row.p95Seconds)}", fontSize = 12.sp, color = Secondary)
                        Text("Среднее: поиск ${seconds(row.meanRetrievalSeconds)} · генерация ${seconds(row.meanGenerationSeconds)}",
                            fontSize = 12.sp, color = Secondary)
                    }
                }
            }
            item {
                Text("Подробности метода", fontWeight = FontWeight.Bold, fontSize = 19.sp)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    analytics.methods.forEach { row ->
                        FilterChip(selected = method == row.method, onClick = { method = row.method }, label = { Text(methodName(row.method)) })
                    }
                }
            }
            analytics.methods.firstOrNull { it.method == method }?.let { row ->
                item {
                    Card(colors = CardDefaults.cardColors(containerColor = Color.White)) {
                        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("Причины отказа", fontWeight = FontWeight.Bold)
                            if (row.refusalReasons.isEmpty()) Text("Отказов нет", fontSize = 13.sp)
                            row.refusalReasons.forEach { (reason, count) -> Text("${reasonName(reason)}: $count", fontSize = 13.sp) }
                            HorizontalDivider()
                            Text("Отклонённых цитат: ${row.rejectedCitations}", fontSize = 13.sp)
                            Text("Корректных отказов: ${row.correctRefusals}\nЛожных отказов: ${row.falseRefusals}\nОтветов на вопросы без ответа в статье: ${row.missedRefusals}", fontSize = 13.sp, lineHeight = 21.sp)
                            Text("Ложный отказ — ответ есть в статье, но система отказалась. Проверка использует разметку всей статьи, а не только найденного контекста. Исключено неоднозначных вопросов и ошибок формата: ${row.excludedFromRefusalCounts}.",
                                fontSize = 11.sp, lineHeight = 18.sp, color = Secondary)
                        }
                    }
                }
                item { Text("Качество по типам вопросов", fontWeight = FontWeight.Bold, fontSize = 19.sp) }
                items(row.byKind) { kind ->
                    Card(colors = CardDefaults.cardColors(containerColor = Color.White)) {
                        Column(Modifier.fillMaxWidth().padding(16.dp)) {
                            Text(when (kind.kind) {
                                "extractive" -> "Ответ фрагментом текста"
                                "free_form" -> "Свободный ответ"
                                "yes_no" -> "Да / нет"
                                "unanswerable" -> "Нет ответа в статье"
                                else -> kind.kind
                            }, fontWeight = FontWeight.SemiBold)
                            Text("Вопросов: ${kind.questions}", fontSize = 12.sp, color = Secondary)
                            Text("Answer F1 ${number(kind.answerF1)} · Evidence F1 ${number(kind.evidenceF1)}", fontSize = 12.sp, modifier = Modifier.padding(top = 8.dp))
                        }
                    }
                }
            }
            item { Text("Доля ответов сама по себе не измеряет качество. Проверка цитат подтверждает происхождение текста, но не доказывает, что вывод верен. На малых группах показатели могут заметно меняться.",
                color = Secondary, fontSize = 11.sp, lineHeight = 18.sp) }
        }
    }
}
