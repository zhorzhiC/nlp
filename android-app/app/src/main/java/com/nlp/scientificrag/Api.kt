package com.nlp.scientificrag

import com.google.gson.FieldNamingPolicy
import com.google.gson.GsonBuilder
import com.google.gson.annotations.SerializedName
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.*
import java.net.URI
import java.util.concurrent.TimeUnit

data class ModelStatus(val available: Boolean = false, val model: String = "", val digest: String? = null)
data class Health(val status: String, val papers: Int = 0, val llm: ModelStatus = ModelStatus())
data class ModelOption(val id: String, val name: String, val provider: String, val available: Boolean,
                       val description: String = "", val reason: String = "")
data class ModelCatalog(val defaultModel: String = "local-qwen", val models: List<ModelOption>? = null)
data class Paragraph(val id: String, val section: String?, val text: String)
data class Paper(val id: String, val title: String, val abstract: String = "", val split: String = "", val url: String = "", val paragraphs: List<Paragraph> = emptyList(), val language: String? = "en", val domainName: String? = null)
data class PaperList(val total: Int, val papers: List<Paper>)
data class Source(val id: String, val paperId: String, val title: String, val section: String, val paragraphIds: List<String> = emptyList(), val quote: String, val url: String = "")
data class ChatRequest(val message: String, val conversationId: Int? = null, val method: String = "hybrid", val chunkSize: Int = 512, val topK: Int = 5, val paperIds: List<String> = emptyList(), val model: String? = null)
data class ChatReply(val answer: String, val unanswerable: Boolean = false, val sources: List<Source> = emptyList(), val conversationId: Int? = null, val totalSeconds: Double = 0.0, val method: String = "hybrid", val chunkSize: Int = 512,
                     val modelId: String? = null, val modelName: String? = null, val provider: String? = null,
                     val refusalReason: String? = null, val retrievedFragments: List<RetrievedFragment>? = null,
                     val rejectedCitations: List<RejectedCitation>? = null,
                     val retrievalSeconds: Double = 0.0, val generationSeconds: Double = 0.0)

data class RetrievedFragment(val id: String, val paperId: String, val title: String, val section: String,
                             val paragraphIds: List<String> = emptyList(), val text: String, val usedInContext: Boolean = false)
data class RejectedCitation(val id: String, val quote: String)
data class CompareRequest(val message: String, val chunkSize: Int = 512, val topK: Int = 5,
                          val paperIds: List<String> = emptyList(), val model: String? = null)
data class MethodComparison(val method: String, val reply: ChatReply? = null, val error: String? = null)
data class Comparison(val question: String, val chunkSize: Int, val topK: Int, val modelName: String,
                      val paperIds: List<String> = emptyList(), val results: List<MethodComparison> = emptyList())
data class Conversation(val id: Int, val title: String)
data class StoredMessage(val role: String, val payload: ChatReply)
data class Message(val text: String, val user: Boolean, val reply: ChatReply? = null)
data class RetrievalRow(val method: String, val chunkSize: Int, val k: Int, val recall: Double, val mrr: Double, val ndcg: Double, val seconds: Double)
data class GenerationRow(val method: String, val chunkSize: Int, val questions: Int,
                         @SerializedName("Answer F1") val answerF1: Double,
                         @SerializedName("Evidence F1") val evidenceF1: Double,
                         val refusalPrecision: Double, val refusalRecall: Double, val seconds: Double,
                         val formatFailures: Int = 0)
data class ExperimentResults(val status: String = "not_run", val testCount: Int = 0, val devQuestions: Int = 0,
                             val retrieval: List<RetrievalRow> = emptyList(), val generation: List<GenerationRow> = emptyList(),
                             val selectedConfigs: Map<String, Int> = emptyMap(), val corpusNote: String = "", val model: ModelStatus? = null,
                             val analytics: ExperimentAnalytics? = null)

data class KindMetrics(val kind: String, val questions: Int, val answerF1: Double, val evidenceF1: Double)
data class MethodAnalytics(val method: String, val questions: Int, val refusals: Int, val answered: Int,
                           val formatFailures: Int, val refusalReasons: Map<String, Int> = emptyMap(),
                           val rejectedCitations: Int, val medianSeconds: Double, val p95Seconds: Double,
                           val meanRetrievalSeconds: Double, val meanGenerationSeconds: Double,
                           val correctRefusals: Int, val falseRefusals: Int, val missedRefusals: Int,
                           val excludedFromRefusalCounts: Int, val byKind: List<KindMetrics> = emptyList())
data class ExperimentAnalytics(val status: String = "unavailable", val methods: List<MethodAnalytics> = emptyList())

interface ScientificApi {
    @GET("health") suspend fun health(): Health
    @GET("api/models") suspend fun models(): ModelCatalog
    @GET("api/papers") suspend fun papers(@Query("q") query: String = ""): PaperList
    @GET("api/papers/{id}") suspend fun paper(@Path("id") id: String): Paper
    @POST("api/chat") suspend fun chat(@Body request: ChatRequest): ChatReply
    @POST("api/compare") suspend fun compare(@Body request: CompareRequest): Comparison
    @GET("api/conversations") suspend fun conversations(): List<Conversation>
    @GET("api/conversations/{id}") suspend fun messages(@Path("id") id: Int): List<StoredMessage>
    @GET("api/experiments") suspend fun experiments(): ExperimentResults
}

fun normalizeBaseUrl(input: String): String {
    val candidate = input.trim().let { if (it.contains("://")) it else "http://$it" }
    val uri = URI(candidate)
    require(uri.scheme in listOf("http", "https") && !uri.host.isNullOrBlank() && uri.userInfo == null && uri.query == null && uri.fragment == null) { "Укажите адрес сервера, например http://192.168.1.10:38018" }
    require(uri.path.isNullOrBlank() || uri.path == "/") { "Адрес должен указывать на корень сервера" }
    val port = if (uri.port == -1) 38018 else uri.port
    return URI(uri.scheme, null, uri.host, port, "/", null, null).toString()
}

fun createApi(url: String): ScientificApi {
    val gson = GsonBuilder().setFieldNamingPolicy(FieldNamingPolicy.LOWER_CASE_WITH_UNDERSCORES).create()
    val client = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(600, TimeUnit.SECONDS).writeTimeout(30, TimeUnit.SECONDS).build()
    return Retrofit.Builder().baseUrl(url).client(client).addConverterFactory(GsonConverterFactory.create(gson)).build().create(ScientificApi::class.java)
}
