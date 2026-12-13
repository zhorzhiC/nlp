package com.nlp.scientificrag

import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.nlp.scientificrag.ui.MarkdownText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.io.IOException
import java.util.Locale

private val Navy = Color(0xFF102F47)
private val Teal = Color(0xFF006B62)
private val Muted = Color(0xFF586B7A)
private val Canvas = Color(0xFFF5F7FA)

data class AppState(val connected: Boolean = false, val loading: Boolean = false, val sending: Boolean = false,
                    val error: String? = null, val health: Health? = null, val papers: List<Paper> = emptyList(),
                    val messages: List<Message> = emptyList(), val conversationId: Int? = null,
                    val selectedPaper: Paper? = null, val method: String = "hybrid", val results: ExperimentResults = ExperimentResults(),
                    val refreshingResults: Boolean = false, val resultsNotice: String? = null,
                    val comparing: Boolean = false, val comparison: Comparison? = null, val comparisonError: String? = null,
                    val models: List<ModelOption> = emptyList(), val selectedModel: String = "local-qwen", val loadingModels: Boolean = false,
                    val conversations: List<Conversation> = emptyList(), val reader: Paper? = null, val highlight: List<String> = emptyList())

class ScientificViewModel(application: Application) : AndroidViewModel(application) {
    private val prefs = application.getSharedPreferences("scientific_connection", 0)
    var address by mutableStateOf(prefs.getString("url", BuildConfig.DEFAULT_BASE_URL) ?: BuildConfig.DEFAULT_BASE_URL)
    var state by mutableStateOf(AppState())
        private set
    private var api: ScientificApi? = null
    private var request: Job? = null
    private var session = 0

    private fun errorText(error: Exception) = when (error) {
        is HttpException -> when (error.code()) {
            503 -> serverDetail(error) ?: "Выбранная модель недоступна. Проверьте подключение или выберите другую модель."
            502 -> "Не удалось прочитать ответ модели. Попробуйте ещё раз или переформулируйте вопрос."
            409 -> "Корпус ещё не готов. Дождитесь завершения подготовки на компьютере."
            404 -> "Статья или диалог не найдены. Обновите список."
            else -> "Сервер вернул ошибку ${error.code()}. Попробуйте ещё раз."
        }
        is IOException -> "Нет связи с компьютером. Проверьте адрес сервера и подключение."
        else -> error.localizedMessage ?: "Не удалось выполнить запрос"
    }

    private fun serverDetail(error: HttpException): String? = try {
        val body = error.response()?.errorBody()?.string()
        com.google.gson.JsonParser.parseString(body ?: "{}").asJsonObject.get("detail")?.asString
    } catch (_: Exception) { null }

    private suspend fun loadModels(service: ScientificApi, health: Health?): ModelCatalog {
        val catalog = try { service.models() } catch (error: HttpException) {
            if (error.code() != 404) throw error
            ModelCatalog()
        }
        return if (!catalog.models.isNullOrEmpty()) catalog else ModelCatalog(models = listOf(
            ModelOption("local-qwen", "Qwen2.5 3B", "ollama", health?.llm?.available == true, "Локальная · на компьютере")))
    }

    fun connect() {
        if (state.loading) return
        val current = ++session
        request?.cancel()
        state = AppState(loading = true)
        viewModelScope.launch {
            try {
                val url = normalizeBaseUrl(address)
                val service = createApi(url)
                val health = service.health()
                val catalog = loadModels(service, health)
                val papers = service.papers().papers
                val results = service.experiments()
                if (current == session) {
                    api = service
                    address = url
                    prefs.edit().putString("url", url).apply()
                    val savedModel = prefs.getString("model:$url", catalog.defaultModel)
                    val selected = catalog.models.orEmpty().firstOrNull { it.id == savedModel }?.id ?: catalog.defaultModel
                    state = AppState(connected = true, health = health, papers = papers, results = results,
                        models = catalog.models.orEmpty(), selectedModel = selected)
                }
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (current == session) state = AppState(error = errorText(error))
            }
        }
    }

    fun disconnect() { session++; request?.cancel(); api = null; state = AppState() }
    fun clearError() { state = state.copy(error = null) }
    fun clearResultsNotice() { state = state.copy(resultsNotice = null) }
    fun setMethod(method: String) { if (!state.sending) state = state.copy(method = method) }
    fun selectModel(identifier: String) {
        if (state.sending || state.models.none { it.id == identifier && it.available }) return
        prefs.edit().putString("model:$address", identifier).apply()
        state = state.copy(selectedModel = identifier, error = null)
    }
    fun refreshModels() {
        val service = api ?: return
        if (state.loadingModels || state.sending) return
        val current = session
        state = state.copy(loadingModels = true)
        viewModelScope.launch {
            try {
                val health = service.health()
                val catalog = loadModels(service, health)
                if (current == session) state = state.copy(models = catalog.models.orEmpty(), loadingModels = false, health = health)
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (current == session) state = state.copy(loadingModels = false, error = errorText(error))
            }
        }
    }
    fun choosePaper(paper: Paper?) { if (!state.sending) state = state.copy(selectedPaper = paper) }
    fun newChat() { request?.cancel(); state = state.copy(messages = emptyList(), conversationId = null, sending = false, comparing = false, error = null) }
    fun closeReader() { state = state.copy(reader = null, highlight = emptyList()) }

    fun send(text: String) {
        val question = text.trim()
        val service = api ?: return
        if (question.isEmpty() || state.sending) return
        val selected = state.models.firstOrNull { it.id == state.selectedModel }
        if (selected?.available != true) {
            state = state.copy(error = selected?.reason?.takeIf { it.isNotBlank() } ?: "Обновите список моделей и выберите доступную модель.")
            return
        }
        val current = session
        val size = if (state.results.status == "completed") state.results.selectedConfigs[state.method] ?: 512 else 512
        val body = ChatRequest(question, state.conversationId, state.method, chunkSize = size,
            paperIds = listOfNotNull(state.selectedPaper?.id), model = state.selectedModel)
        state = state.copy(sending = true, error = null, messages = state.messages + Message(question, true))
        request = viewModelScope.launch {
            try {
                val reply = service.chat(body)
                if (current == session) state = state.copy(sending = false, conversationId = reply.conversationId,
                    messages = state.messages + Message(reply.answer, false, reply))
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (current == session) state = state.copy(sending = false, error = errorText(error))
            }
        }
    }

    fun compare(text: String, size: Int, depth: Int) {
        val service = api ?: return
        val question = text.trim()
        if (question.isEmpty() || state.sending) return
        if (state.models.none { it.id == state.selectedModel && it.available }) {
            state = state.copy(comparisonError = "Выберите доступную модель.")
            return
        }
        val current = session
        val body = CompareRequest(question, size, depth, listOfNotNull(state.selectedPaper?.id), state.selectedModel)
        state = state.copy(sending = true, comparing = true, comparisonError = null)
        request = viewModelScope.launch {
            try {
                val result = service.compare(body)
                if (current == session) state = state.copy(sending = false, comparing = false, comparison = result)
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (current == session) state = state.copy(sending = false, comparing = false, comparisonError = errorText(error))
            }
        }
    }

    fun openPaper(id: String, highlights: List<String> = emptyList()) = viewModelScope.launch {
        try { val paper = api?.paper(id); state = state.copy(reader = paper, highlight = highlights) }
        catch (error: Exception) { if (error is CancellationException) throw error; state = state.copy(error = errorText(error)) }
    }
    fun refreshResults(notify: Boolean = false) {
        val service = api ?: return
        if (state.refreshingResults) return
        val current = session
        state = state.copy(refreshingResults = true, resultsNotice = null, error = null)
        viewModelScope.launch {
            try {
                val results = service.experiments()
                if (current == session) {
                    val notice = when {
                        !notify -> null
                        results.status != "completed" -> "Результаты ещё не рассчитаны"
                        results == state.results -> "Новых результатов нет"
                        else -> "Результаты обновлены"
                    }
                    state = state.copy(results = results, refreshingResults = false, resultsNotice = notice)
                }
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (current == session) state = state.copy(refreshingResults = false, error = errorText(error))
            }
        }
    }
    fun loadHistory() = viewModelScope.launch {
        try { state = state.copy(conversations = api?.conversations() ?: emptyList()) }
        catch (error: Exception) { if (error is CancellationException) throw error; state = state.copy(error = errorText(error)) }
    }
    fun openConversation(id: Int) = viewModelScope.launch {
        request?.cancel()
        try { val messages = api?.messages(id) ?: return@launch
            state = state.copy(conversationId = id, sending = false, comparing = false, selectedPaper = null,
                messages = messages.map { Message(it.payload.answer, it.role == "user", if (it.role == "assistant") it.payload else null) })
        } catch (error: Exception) { if (error is CancellationException) throw error; state = state.copy(error = errorText(error)) }
    }
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Teal, secondary = Navy, background = Canvas, surface = Color.White,
                onPrimary = Color.White, onBackground = Navy, onSurface = Navy)) {
                val model: ScientificViewModel = viewModel()
                ScientificApp(model)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScientificApp(model: ScientificViewModel) {
    val state = model.state
    val snackbars = remember { SnackbarHostState() }
    LaunchedEffect(state.resultsNotice) {
        state.resultsNotice?.let { notice ->
            snackbars.showSnackbar(notice)
            model.clearResultsNotice()
        }
    }
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val tabStates = rememberSaveableStateHolder()
    var libraryQuery by rememberSaveable { mutableStateOf("") }
    var libraryLanguage by rememberSaveable { mutableStateOf("") }
    val libraryScroll = rememberLazyListState()
    LaunchedEffect(libraryQuery, libraryLanguage) { libraryScroll.scrollToItem(0) }
    var history by remember { mutableStateOf(false) }
    if (!state.connected) {
        ConnectionScreen(model)
        return
    }
    state.reader?.let { paper ->
        Reader(paper, state.highlight, model::closeReader)
        return
    }
    Scaffold(containerColor = Canvas, snackbarHost = { SnackbarHost(snackbars) }, topBar = {
        TopAppBar(title = { Text(listOf(stringResource(R.string.app_name), "Библиотека", "Эксперименты")[tab], fontWeight = FontWeight.Bold, fontSize = 21.sp) },
            actions = {
                IconButton(onClick = { model.loadHistory(); history = true }) { Icon(Icons.Default.History, "История диалогов") }
                IconButton(onClick = { model.newChat(); tab = 0 }) { Icon(Icons.Default.Add, "Новый диалог") }
                IconButton(onClick = model::disconnect) { Icon(Icons.Default.Settings, "Подключение") }
            }, colors = TopAppBarDefaults.topAppBarColors(containerColor = Canvas))
    }, bottomBar = {
        NavigationBar(containerColor = Color.White) {
            listOf("Чат", "Статьи", "Эксперименты").forEachIndexed { index, title ->
                NavigationBarItem(selected = tab == index, onClick = { tab = index; if (index == 2) model.refreshResults() },
                    icon = { Icon(listOf(Icons.Default.ChatBubbleOutline, Icons.Default.MenuBook, Icons.Default.BarChart)[index], title) }, label = { Text(title) })
            }
        }
    }) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            state.error?.let { error ->
                Surface(color = MaterialTheme.colorScheme.errorContainer) {
                    Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(error, Modifier.weight(1f), fontSize = 13.sp)
                        IconButton(onClick = model::clearError) { Icon(Icons.Default.Close, "Закрыть ошибку") }
                    }
                }
            }
            tabStates.SaveableStateProvider(tab) {
                when (tab) {
                    0 -> ChatPanel(model)
                    1 -> LibraryPanel(state.papers, libraryQuery, { libraryQuery = it }, libraryLanguage,
                        { libraryLanguage = it }, libraryScroll, { model.openPaper(it.id) }, { model.choosePaper(it); tab = 0 })
                    else -> ExperimentsPanel(model)
                }
            }
        }
    }
    if (history) AlertDialog(onDismissRequest = { history = false }, title = { Text("История диалогов") }, text = {
        LazyColumn { if (state.conversations.isEmpty()) item { Text("Нет диалогов") }
            items(state.conversations) { conversation ->
                Text(conversation.title, Modifier.fillMaxWidth().clickable { model.openConversation(conversation.id); history = false; tab = 0 }.padding(vertical = 12.dp), maxLines = 2, overflow = TextOverflow.Ellipsis)
                HorizontalDivider()
            }
        }
    }, confirmButton = { TextButton(onClick = { history = false }) { Text("Закрыть") } })
}

@Composable
private fun ConnectionScreen(model: ScientificViewModel) {
    val state = model.state
    Column(Modifier.fillMaxSize().background(Canvas).safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(28.dp),
        verticalArrangement = Arrangement.Center) {
        Surface(shape = RoundedCornerShape(22.dp), color = Navy) { Icon(Icons.Default.MenuBook, null, tint = Color(0xFF93E5D5), modifier = Modifier.padding(22.dp).size(42.dp)) }
        Spacer(Modifier.height(30.dp))
        Text(stringResource(R.string.app_name), fontSize = 30.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold, color = Navy)
        Spacer(Modifier.height(30.dp))
        OutlinedTextField(value = model.address, onValueChange = { model.address = it }, singleLine = true,
            label = { Text("Адрес компьютера") }, placeholder = { Text("http://192.168.1.10:38018") }, modifier = Modifier.fillMaxWidth())
        state.error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 12.dp)) }
        Spacer(Modifier.height(20.dp))
        Button(onClick = model::connect, enabled = !state.loading, modifier = Modifier.fillMaxWidth().height(54.dp), shape = RoundedCornerShape(14.dp)) {
            if (state.loading) { CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = Color.White); Spacer(Modifier.width(12.dp)) }
            Text(if (state.loading) "Подключение…" else "Подключиться", fontSize = 16.sp)
        }
    }
}

@Composable
private fun ChatPanel(model: ScientificViewModel) {
    val state = model.state
    var input by rememberSaveable { mutableStateOf("") }
    val scroll = rememberLazyListState()
    LaunchedEffect(state.messages.size, state.sending) { if (state.messages.isNotEmpty()) scroll.animateScrollToItem(state.messages.lastIndex) }
    Column(Modifier.fillMaxSize().imePadding()) {
        ModelSelector(state, model::selectModel, model::refreshModels)
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("bm25" to "BM25", "dense" to "BGE-M3", "hybrid" to "Гибрид").forEach { (id, label) ->
                FilterChip(selected = state.method == id, onClick = { model.setMethod(id) }, enabled = !state.sending, label = { Text(label, fontSize = 12.sp) })
            }
        }
        state.selectedPaper?.let { paper ->
            Surface(color = Color(0xFFE1F1EC), shape = RoundedCornerShape(12.dp), modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
                Row(Modifier.padding(start = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Description, null, Modifier.size(17.dp), tint = Teal)
                    Text(paper.title, Modifier.weight(1f).padding(8.dp), maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 12.sp)
                    IconButton(onClick = { model.choosePaper(null) }, enabled = !state.sending) { Icon(Icons.Default.Close, "Искать по всем статьям", Modifier.size(18.dp)) }
                }
            }
        }
        LazyColumn(state = scroll, modifier = Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            if (state.messages.isEmpty()) item {
                Column(Modifier.fillMaxWidth().padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.AutoStories, null, tint = Teal, modifier = Modifier.size(38.dp))
                    Spacer(Modifier.height(14.dp))
                    Text("Задайте вопрос", fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                }
            }
            items(state.messages) { message ->
                Column(Modifier.fillMaxWidth(), horizontalAlignment = if (message.user) Alignment.End else Alignment.Start) {
                    Surface(color = if (message.user) Navy else Color.White, shape = RoundedCornerShape(16.dp),
                        modifier = Modifier.fillMaxWidth(if (message.user) 0.92f else 1f)) {
                        if (message.user) SelectionContainer { Text(message.text, Modifier.padding(16.dp), color = Color.White, lineHeight = 23.sp) }
                        else MarkdownText(message.text, Navy, Modifier.padding(16.dp))
                    }
                    message.reply?.let { reply ->
                        reply.modelName?.let { name ->
                            Text(name, fontSize = 11.sp, color = Muted, modifier = Modifier.padding(start = 6.dp, top = 5.dp))
                        }
                        AnswerDetails(reply) { id, paragraphs -> model.openPaper(id, paragraphs) }
                    }
                }
            }
            if (state.sending) item { Row(verticalAlignment = Alignment.CenterVertically) { CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp); Text("Поиск ответа…", Modifier.padding(start = 12.dp), fontSize = 13.sp, color = Muted) } }
        }
        Surface(color = Color.White, shadowElevation = 4.dp) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.Bottom) {
                OutlinedTextField(value = input, onValueChange = { if (it.length <= 2000) input = it }, placeholder = { Text("Ваш вопрос") }, maxLines = 4,
                    modifier = Modifier.weight(1f), shape = RoundedCornerShape(18.dp), enabled = !state.sending)
                IconButton(onClick = { model.send(input); input = "" }, enabled = input.isNotBlank() && !state.sending && state.models.any { it.id == state.selectedModel && it.available }, modifier = Modifier.padding(start = 5.dp, bottom = 3.dp)) {
                    Icon(Icons.AutoMirrored.Filled.Send, "Отправить вопрос", tint = if (input.isBlank() || state.sending) Muted else Teal)
                }
            }
        }
    }
}

@Composable
fun ModelSelector(state: AppState, select: (String) -> Unit, refresh: () -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val selected = state.models.firstOrNull { it.id == state.selectedModel }
    Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
        OutlinedCard(onClick = { expanded = true; refresh() }, enabled = !state.sending, modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.outlinedCardColors(containerColor = Color.White)) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(if (selected?.provider == "yandex") Icons.Default.CloudQueue else Icons.Default.Computer, null, tint = Teal, modifier = Modifier.size(22.dp))
                Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                    Text(selected?.name ?: "Выберите модель", fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                    Text(if (selected?.available == false) selected.reason else selected?.description.orEmpty(),
                        fontSize = 11.sp, color = Muted, maxLines = 2)
                }
                if (state.loadingModels) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Icon(Icons.Default.ExpandMore, "Выбрать модель", tint = Muted)
            }
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }, modifier = Modifier.fillMaxWidth(0.9f)) {
            state.models.forEach { option ->
                DropdownMenuItem(text = {
                    Column {
                        Text(option.name, fontWeight = if (option.id == state.selectedModel) FontWeight.Bold else FontWeight.Normal)
                        Text(if (option.available) option.description else option.reason,
                            fontSize = 12.sp, color = Muted, maxLines = 2)
                    }
                }, enabled = option.available && !state.sending,
                    leadingIcon = { Icon(if (option.provider == "yandex") Icons.Default.CloudQueue else Icons.Default.Computer, null) },
                    trailingIcon = { if (option.id == state.selectedModel) Icon(Icons.Default.Check, null, tint = Teal) },
                    onClick = { select(option.id); expanded = false })
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LibraryPanel(papers: List<Paper>, query: String, setQuery: (String) -> Unit,
                         language: String, setLanguage: (String) -> Unit,
                         scroll: LazyListState,
                         open: (Paper) -> Unit, choose: (Paper) -> Unit) {
    val filtered = remember(papers, query, language) { filterPapers(papers, query, language) }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
            OutlinedTextField(query, setQuery, placeholder = { Text("Название или тема") },
                leadingIcon = { Icon(Icons.Default.Search, null) },
                trailingIcon = { if (query.isNotEmpty()) IconButton(onClick = { setQuery("") }) { Icon(Icons.Default.Close, "Очистить поиск") } },
                singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("" to "Все", "ru" to "Русский", "en" to "Английский").forEach { (value, label) ->
                    FilterChip(selected = language == value, onClick = { setLanguage(value) }, label = { Text(label) })
                }
            }
        }
        LazyColumn(state = scroll, modifier = Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (filtered.isEmpty()) item { Text("Статьи не найдены", color = Muted, modifier = Modifier.padding(vertical = 12.dp)) }
        items(filtered, key = { it.id }) { paper ->
            Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.padding(18.dp)) {
                    Text(paper.title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, lineHeight = 24.sp)
                    if (paper.abstract.isNotBlank()) Text(readableText(paper.abstract), maxLines = 2, overflow = TextOverflow.Ellipsis,
                        fontSize = 14.sp, color = Muted, lineHeight = 21.sp, modifier = Modifier.padding(top = 8.dp))
                    FlowRow(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        TextButton(onClick = { open(paper) }) { Text("Читать") }
                        TextButton(onClick = { choose(paper) }) { Text("Спросить") }
                    }
                }
            }
        }
    }
    }
}

@Composable
fun ResultsPanel(results: ExperimentResults, refreshing: Boolean, refresh: () -> Unit) {
    var depth by rememberSaveable { mutableIntStateOf(5) }
    var size by rememberSaveable { mutableIntStateOf(256) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(18.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        results.model?.model?.takeIf { it.isNotBlank() }?.let { evaluatedModel ->
            item { Text("Модель в этом эксперименте: $evaluatedModel", fontSize = 12.sp, color = Muted) }
        }
        item { Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Качество ответов", fontWeight = FontWeight.Bold, fontSize = 20.sp, modifier = Modifier.weight(1f))
            IconButton(onClick = refresh, enabled = !refreshing) {
                if (refreshing) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                else Icon(Icons.Default.Refresh, "Обновить результаты")
            }
        } }
        if (results.status != "completed") item { Card(colors = CardDefaults.cardColors(containerColor = Color.White)) {
            Column(Modifier.padding(22.dp)) { Icon(Icons.Default.QueryStats, null, tint = Teal, modifier = Modifier.size(32.dp)); Spacer(Modifier.height(12.dp))
                Text("Нет результатов", fontWeight = FontWeight.Bold, fontSize = 19.sp)
            }
        } }
        if (results.status == "completed") {
            if (results.corpusNote.isNotBlank()) item { Text(results.corpusNote, color = Muted, fontSize = 13.sp) }
            item {
                Text("Test: ${results.testCount} вопросов · Dev: ${results.devQuestions}", color = Muted, fontSize = 12.sp)
                Text("Ответы ниже оценены при k = 5 и размере фрагмента, выбранном на dev для каждого метода. Переключатели ниже меняют только сохранённые метрики поиска.",
                    fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 6.dp))
                MetricGuide()
            }
            items(results.generation) { row ->
                Card(colors = CardDefaults.cardColors(containerColor = Color.White)) {
                    Column(Modifier.padding(18.dp)) {
                        Row { Text(methodLabel(row.method), fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f)); Text("${row.chunkSize} ток.", fontSize = 12.sp, color = Muted) }
                        ScoreBar("Answer F1", row.answerF1, Teal)
                        ScoreBar("Evidence F1", row.evidenceF1, Color(0xFF3F79A0))
                        Text("Отказ: precision ${fmt(row.refusalPrecision)}, recall ${fmt(row.refusalRecall)}\nСреднее время: ${String.format(Locale.US, "%.1f", row.seconds)} с · Ошибок формата: ${row.formatFailures}", fontSize = 12.sp, lineHeight = 19.sp, color = Muted, modifier = Modifier.padding(top = 8.dp))
                    }
                }
            }
            item {
                Text("Качество поиска · Dev", fontWeight = FontWeight.Bold, fontSize = 20.sp)
                ChoiceChips("Глубина поиска", listOf(3, 5, 10), depth, { depth = it })
                ChoiceChips("Размер фрагмента, токены", listOf(256, 512, 1024), size, { size = it })
                Text("k = число уникальных исходных абзацев после удаления пересечений фрагментов.", fontSize = 12.sp, color = Muted)
            }
            items(results.retrieval.filter { it.k == depth && it.chunkSize == size }) { row ->
                Surface(shape = RoundedCornerShape(12.dp), color = Color.White) {
                    Column(Modifier.fillMaxWidth().padding(14.dp)) { Text("${methodLabel(row.method)} · ${row.chunkSize} ток.", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        ScoreBar("nDCG@$depth", row.ndcg, Teal)
                        Text("Recall ${fmt(row.recall)}   MRR ${fmt(row.mrr)}", fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 5.dp))
                        Text("Поиск: ${fmt(row.seconds)} с · измерен при извлечении 10 фрагментов", fontSize = 11.sp, color = Muted) }
                }
            }
            if (results.retrieval.none { it.k == depth && it.chunkSize == size }) item { Text("Нет сохранённых измерений для этих настроек", color = Muted) }
        }
    }
}

private fun fmt(value: Double) = String.format(Locale.US, "%.3f", value)
private fun methodLabel(value: String) = when (value) { "dense" -> "BGE-M3"; "hybrid" -> "Гибрид"; else -> value.uppercase() }

@Composable
private fun ScoreBar(label: String, value: Double, color: Color) {
    Column(Modifier.padding(top = 12.dp)) {
        Row { Text(label, fontSize = 12.sp, modifier = Modifier.weight(1f)); Text(fmt(value), fontSize = 12.sp, fontWeight = FontWeight.Bold) }
        LinearProgressIndicator(progress = { value.coerceIn(0.0, 1.0).toFloat() }, modifier = Modifier.fillMaxWidth().padding(top = 6.dp).height(7.dp), color = color, trackColor = Color(0xFFE8EEF1))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Reader(paper: Paper, highlights: List<String>, close: () -> Unit) {
    val scroll = rememberLazyListState()
    val article = remember(paper) { readingArticle(paper) }
    var showDetails by rememberSaveable(paper.id, highlights) { mutableStateOf(article.details.any { it.id in highlights }) }
    val uriHandler = LocalUriHandler.current
    LaunchedEffect(paper.id, highlights) {
        val index = article.blocks.indexOfFirst { block -> block.paragraphIds.any { it in highlights } }
        if (index >= 0) scroll.scrollToItem(index + 1)
    }
    BackHandler(onBack = close)
    Surface(Modifier.fillMaxSize(), color = Color.White) {
        Scaffold(containerColor = Color.White, topBar = { TopAppBar(title = { Text("Статья", fontSize = 18.sp) },
            navigationIcon = { IconButton(onClick = close) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Назад") } },
            actions = { if (paper.url.startsWith("https://") || paper.url.startsWith("http://")) {
                IconButton(onClick = { uriHandler.openUri(paper.url) }) { Icon(Icons.Default.OpenInNew, "Открыть оригинал") }
            } }, colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.White)) }) { padding ->
            LazyColumn(state = scroll, modifier = Modifier.padding(padding).fillMaxSize(), contentPadding = PaddingValues(horizontal = 22.dp, vertical = 18.dp)) {
                item {
                    Text(paper.title, fontSize = 26.sp, fontWeight = FontWeight.Bold, lineHeight = 34.sp, modifier = Modifier.padding(bottom = 18.dp))
                    if (article.details.isNotEmpty()) {
                        TextButton(onClick = { showDetails = !showDetails }, contentPadding = PaddingValues(0.dp)) {
                            Text("Сведения о статье")
                            Icon(if (showDetails) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null)
                        }
                        if (showDetails) article.details.forEach { paragraph ->
                            SelectionContainer {
                                Text(paragraph.text, fontSize = 13.sp, lineHeight = 20.sp, color = Muted,
                                    modifier = Modifier.fillMaxWidth().background(if (paragraph.id in highlights) Color(0xFFD9F2E7) else Color.Transparent).padding(bottom = 12.dp))
                            }
                        }
                    }
                    if (article.blocks.isEmpty()) Text("Текст статьи недоступен", color = Muted)
                }
                items(article.blocks.size, key = { "${paper.id}:$it" }) { index ->
                    val block = article.blocks[index]
                    val highlighted = block.paragraphIds.any { it in highlights }
                    SelectionContainer {
                        Text(block.text, fontSize = if (block.heading) 21.sp else 17.sp,
                            lineHeight = if (block.heading) 29.sp else 28.sp,
                            fontWeight = if (block.heading) FontWeight.SemiBold else FontWeight.Normal,
                            modifier = Modifier.fillMaxWidth().padding(top = if (block.heading) 20.dp else 0.dp, bottom = 14.dp)
                                .background(if (highlighted) Color(0xFFD9F2E7) else Color.Transparent, RoundedCornerShape(6.dp)))
                    }
                }
            }
        }
    }
}
