package com.nlp.scientificrag

import com.google.gson.FieldNamingPolicy
import com.google.gson.GsonBuilder
import org.junit.Assert.*
import org.junit.Test

class ApiTest {
    @Test fun comparisonAndRefusalDiagnosticsMatchBackend() {
        val gson = GsonBuilder().setFieldNamingPolicy(FieldNamingPolicy.LOWER_CASE_WITH_UNDERSCORES).create()
        val result = gson.fromJson("""{"question":"Q","chunk_size":256,"top_k":10,"model_name":"Qwen","results":[{"method":"bm25","reply":{"answer":"Unanswerable","unanswerable":true,"refusal_reason":"citation_validation_failed","generation_seconds":1.5,"retrieved_fragments":[{"id":"c1","paper_id":"p1","title":"Paper","section":"Results","paragraph_ids":["a"],"text":"Found evidence","used_in_context":true}]}},{"method":"dense","error":"Unavailable"}]}""", Comparison::class.java)
        assertEquals(10, result.topK)
        assertEquals("citation_validation_failed", result.results[0].reply!!.refusalReason)
        assertTrue(result.results[0].reply!!.retrievedFragments!!.single().usedInContext)
        assertEquals(1.5, result.results[0].reply!!.generationSeconds, 0.001)
        assertEquals("Unavailable", result.results[1].error)
        val request = com.google.gson.JsonParser.parseString(gson.toJson(CompareRequest("Q", 256, 3, listOf("p1"), "local-qwen"))).asJsonObject
        assertEquals(3, request.get("top_k").asInt)
        assertEquals(256, request.get("chunk_size").asInt)
        val old = gson.fromJson("""{"answer":"Old","unanswerable":true}""", ChatReply::class.java)
        assertNull(old.refusalReason)
        assertNull(old.retrievedFragments)
        val results = gson.fromJson("""{"status":"completed","analytics":{"status":"available","methods":[{"method":"hybrid","questions":60,"refusals":12,"answered":47,"format_failures":1,"refusal_reasons":{"insufficient_evidence":12},"p95_seconds":4.5,"by_kind":[{"kind":"yes_no","questions":17,"answer_f1":0.6,"evidence_f1":0.7}]}]}}""", ExperimentResults::class.java)
        assertEquals(12, results.analytics!!.methods.single().refusalReasons["insufficient_evidence"])
        assertEquals(0.6, results.analytics!!.methods.single().byKind.single().answerF1, 0.001)
    }
    @Test fun modelSelectionAndAttributionMatchBackend() {
        val gson = GsonBuilder().setFieldNamingPolicy(FieldNamingPolicy.LOWER_CASE_WITH_UNDERSCORES).create()
        val request = ChatRequest("Question", model = "deepseek-v4.1-flash")
        assertEquals("deepseek-v4.1-flash", com.google.gson.JsonParser.parseString(gson.toJson(request)).asJsonObject.get("model").asString)
        val reply = gson.fromJson("""{"answer":"BLEU and SARI","model_id":"deepseek-v4.1-flash","model_name":"DeepSeek V4.1 Flash","provider":"yandex"}""", ChatReply::class.java)
        assertEquals("DeepSeek V4.1 Flash", reply.modelName)
        assertEquals("yandex", reply.provider)
        val catalog = gson.fromJson("""{"default_model":"local-qwen","models":[{"id":"local-qwen","name":"Qwen2.5 3B","provider":"ollama","available":false,"reason":"Start Qwen"},{"id":"deepseek-v4.1-flash","name":"DeepSeek","provider":"yandex","available":true}]}""", ModelCatalog::class.java)
        assertEquals("local-qwen", catalog.defaultModel)
        assertFalse(catalog.models!![0].available)
        assertTrue(catalog.models!![1].available)
        assertNull(gson.fromJson("""{"answer":"Old reply"}""", ChatReply::class.java).modelName)
    }
    @Test fun localAddressesKeepPortAndNormalizeTrailingSlash() {
        assertEquals("http://192.168.1.8:38018/", normalizeBaseUrl(" 192.168.1.8 "))
        assertEquals("http://127.0.0.1:38018/", normalizeBaseUrl("http://127.0.0.1:38018"))
        assertEquals("http://10.0.2.2:38018/", normalizeBaseUrl("http://10.0.2.2:38018/"))
    }
    @Test fun credentialsAndWrongPathsAreRejected() {
        for (input in listOf("file:///tmp", "http://u:p@localhost", "http://localhost/api/chat", "http://localhost?q=1")) {
            assertThrows(IllegalArgumentException::class.java) { normalizeBaseUrl(input) }
        }
    }
    @Test fun citationsAndMetricsMatchBackendSchema() {
        val gson = GsonBuilder().setFieldNamingPolicy(FieldNamingPolicy.LOWER_CASE_WITH_UNDERSCORES).create()
        val reply = gson.fromJson("""{"answer":"Yes","conversation_id":2,"sources":[{"id":"S1","paper_id":"123","title":"Paper","section":"Methods","paragraph_ids":["p1"],"quote":"Exact supporting sentence."}]}""", ChatReply::class.java)
        assertEquals(2, reply.conversationId)
        assertEquals("p1", reply.sources.single().paragraphIds.single())
        val row = gson.fromJson("""{"method":"dense","chunk_size":512,"questions":60,"Answer F1":0.4,"Evidence F1":0.7,"refusal_precision":0.8,"refusal_recall":0.9,"seconds":4.2}""", GenerationRow::class.java)
        assertEquals(0.4, row.answerF1, 0.0001)
        assertEquals(512, row.chunkSize)
        val results = gson.fromJson("""{"status":"completed","selected_configs":{"bm25":256,"dense":512,"hybrid":256}}""", ExperimentResults::class.java)
        assertEquals(256, results.selectedConfigs["hybrid"])
        val legacy = gson.fromJson("""{"id":"old","title":"Paper"}""", Paper::class.java)
        assertNull(legacy.language)
        assertNull(legacy.domainName)
        val russian = gson.fromJson("""{"id":"ru-1","title":"Статья","language":"ru","domain_name":"Химия"}""", Paper::class.java)
        assertEquals("ru", russian.language)
        assertEquals("Химия", russian.domainName)
    }
}
