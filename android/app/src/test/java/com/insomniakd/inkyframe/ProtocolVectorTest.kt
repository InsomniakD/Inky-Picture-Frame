package com.insomniakd.inkyframe

import com.insomniakd.inkyframe.data.MiniJson
import com.insomniakd.inkyframe.data.Protocol
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Proves this app signs requests byte-identically to the Python service.
 *
 * The vectors in protocol_vectors.json were produced by
 * Inkymain/inky_net/protocol.py. If the canonical JSON writer here ever drifts —
 * a reordered key, a stray space, a different float rendering — the HMAC stops
 * matching and the frame rejects every request with "authentication failed",
 * which looks exactly like a wrong password. These tests turn that into a build
 * failure instead of a mystery in the field.
 *
 * Regenerate with:
 *   python Inkymain/tools/make_vectors.py
 */
class ProtocolVectorTest {

    private data class Vector(
        val cmd: String,
        val args: Map<String, Any?>,
        val payload: ByteArray,
        val ts: Long,
        val nonce: String,
        val sha256: String,
        val auth: String,
        val encoded: ByteArray,
    )

    private fun loadVectors(): Pair<String, List<Vector>> {
        val stream = javaClass.classLoader!!.getResourceAsStream("protocol_vectors.json")
        assertNotNull("protocol_vectors.json is missing from test resources", stream)
        val text = stream!!.bufferedReader().use { it.readText() }
        val root = MiniJson.parseObject(text)
        val secret = root["secret"] as String

        @Suppress("UNCHECKED_CAST")
        val raw = root["vectors"] as List<Map<String, Any?>>
        val vectors = raw.map { entry ->
            @Suppress("UNCHECKED_CAST")
            Vector(
                cmd = entry["cmd"] as String,
                args = entry["args"] as Map<String, Any?>,
                payload = (entry["payloadHex"] as String).hexToBytes(),
                ts = (entry["ts"] as Number).toLong(),
                nonce = entry["nonce"] as String,
                sha256 = entry["sha256"] as String,
                auth = entry["auth"] as String,
                encoded = (entry["encodedHex"] as String).hexToBytes(),
            )
        }
        return secret to vectors
    }

    /**
     * Rebuild the args object in the typed form the signer expects.
     *
     * MiniJson already returns Long for integral literals and Double for real
     * ones, matching how Python distinguishes them, so the mapping is direct.
     */
    private fun toJson(value: Any?): Protocol.Json = when (value) {
        null -> Protocol.Json.Null
        is Boolean -> Protocol.Json.Bool(value)
        is Long -> Protocol.Json.Num(value)
        is Int -> Protocol.Json.Num(value.toLong())
        is Double -> Protocol.Json.Real(value)
        is String -> Protocol.Json.Str(value)
        is List<*> -> Protocol.Json.Arr(value.map { toJson(it) })
        is Map<*, *> -> Protocol.Json.Obj(
            value.entries.associate { (k, v) -> k.toString() to toJson(v) }
        )
        else -> throw IllegalArgumentException("unsupported ${value!!::class}")
    }

    @Test
    fun `signatures match the python implementation`() {
        val (secret, vectors) = loadVectors()
        assertTrue("expected some vectors", vectors.isNotEmpty())
        for (vector in vectors) {
            val args = toJson(vector.args) as Protocol.Json.Obj
            val actual = Protocol.signFor(
                secret, vector.cmd, args, vector.ts, vector.nonce, vector.sha256,
            )
            assertEquals("signature mismatch for ${vector.cmd}", vector.auth, actual)
        }
    }

    @Test
    fun `payload digests match`() {
        val (_, vectors) = loadVectors()
        for (vector in vectors) {
            assertEquals(
                "digest mismatch for ${vector.cmd}",
                vector.sha256,
                Protocol.sha256Hex(vector.payload),
            )
        }
    }

    @Test
    fun `encoded frames are byte-identical`() {
        val (secret, vectors) = loadVectors()
        for (vector in vectors) {
            val request = Protocol.Request(
                cmd = vector.cmd,
                args = toJson(vector.args) as Protocol.Json.Obj,
                payload = vector.payload,
                ts = vector.ts,
                nonce = vector.nonce,
            )
            val encoded = Protocol.encode(request, secret)
            assertEquals(
                "encoded frame differs for ${vector.cmd}",
                vector.encoded.toHexString(),
                encoded.toHexString(),
            )
        }
    }

    @Test
    fun `canonical json sorts keys and omits whitespace`() {
        val obj = Protocol.Json.Obj(
            linkedMapOf(
                "zeta" to Protocol.str("z"),
                "alpha" to Protocol.num(1),
                "mid" to Protocol.Json.Arr(listOf(Protocol.num(1), Protocol.num(2))),
            )
        )
        assertEquals("""{"alpha":1,"mid":[1,2],"zeta":"z"}""", Protocol.canonical(obj))
    }

    @Test
    fun `canonical json leaves non-ascii unescaped`() {
        val obj = Protocol.Json.Obj(mapOf("n" to Protocol.str("café")))
        assertEquals("""{"n":"café"}""", Protocol.canonical(obj))
    }

    @Test
    fun `canonical json escapes control characters like python`() {
        // Python uses the short forms for newline and tab, and a uXXXX escape for
        // anything else below 0x20. SOH exercises that fallback.
        val soh = "\u0001"
        val obj = Protocol.Json.Obj(mapOf("n" to Protocol.str("a\nb\tc$soh")))
        assertEquals("""{"n":"a\nb\tc\u0001"}""", Protocol.canonical(obj))
    }

    @Test
    fun `whole doubles keep a decimal point`() {
        assertEquals("""{"v":1.0}""", Protocol.canonical(
            Protocol.Json.Obj(mapOf("v" to Protocol.real(1.0)))
        ))
    }

    @Test
    fun `decoding a response reads result and payload`() {
        val header = """{"v":1,"ok":true,"result":{"name":"a.jpg"},"bytes":3}"""
        val stream = (header + "\n").toByteArray(Charsets.UTF_8) + byteArrayOf(1, 2, 3)
        val response = Protocol.decode(stream.inputStream())
        assertNotNull(response)
        assertTrue(response!!.ok)
        assertEquals("a.jpg", response.result["name"])
        assertEquals(3, response.payload.size)
    }

    @Test
    fun `decoding an error response surfaces the message`() {
        val header = """{"v":1,"ok":false,"error":{"message":"no such photo"},"bytes":0}"""
        val response = Protocol.decode((header + "\n").toByteArray().inputStream())
        assertNotNull(response)
        assertTrue(!response!!.ok)
        assertEquals("no such photo", response.error)
    }

    private fun String.hexToBytes(): ByteArray =
        ByteArray(length / 2) { substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private fun ByteArray.toHexString(): String = joinToString("") { "%02x".format(it) }
}
