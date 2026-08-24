package com.insomniakd.inkyframe.data

/**
 * A small JSON reader for response headers.
 *
 * The app already hand-writes canonical JSON for signing (see [Protocol]); this
 * is the other direction. It is deliberately tiny and dependency-free: response
 * headers are a handful of fields produced by our own service, so a full parser
 * would be weight for nothing, and keeping both directions in this module makes
 * it obvious that they must stay in step.
 *
 * Numbers come back as [Long] when integral and [Double] otherwise, which is
 * what the Python side emits.
 */
object MiniJson {

    class ParseException(message: String) : Exception(message)

    fun parseObject(text: String): Map<String, Any?> {
        val parser = Parser(text)
        parser.skipWhitespace()
        val value = parser.readValue()
        parser.skipWhitespace()
        if (!parser.atEnd()) throw ParseException("trailing data after the JSON value")
        @Suppress("UNCHECKED_CAST")
        return value as? Map<String, Any?>
            ?: throw ParseException("expected a JSON object")
    }

    private class Parser(private val text: String) {
        private var pos = 0

        fun atEnd() = pos >= text.length

        fun skipWhitespace() {
            while (pos < text.length && text[pos].isWhitespace()) pos++
        }

        private fun expect(ch: Char) {
            if (pos >= text.length || text[pos] != ch) {
                throw ParseException("expected '$ch' at offset $pos")
            }
            pos++
        }

        fun readValue(): Any? {
            skipWhitespace()
            if (pos >= text.length) throw ParseException("unexpected end of input")
            return when (text[pos]) {
                '{' -> readObject()
                '[' -> readArray()
                '"' -> readString()
                't' -> readLiteral("true", true)
                'f' -> readLiteral("false", false)
                'n' -> readLiteral("null", null)
                else -> readNumber()
            }
        }

        private fun readLiteral(word: String, value: Any?): Any? {
            if (!text.startsWith(word, pos)) {
                throw ParseException("invalid literal at offset $pos")
            }
            pos += word.length
            return value
        }

        private fun readObject(): Map<String, Any?> {
            expect('{')
            val out = LinkedHashMap<String, Any?>()
            skipWhitespace()
            if (pos < text.length && text[pos] == '}') { pos++; return out }
            while (true) {
                skipWhitespace()
                val key = readString()
                skipWhitespace()
                expect(':')
                out[key] = readValue()
                skipWhitespace()
                if (pos >= text.length) throw ParseException("unterminated object")
                when (text[pos]) {
                    ',' -> pos++
                    '}' -> { pos++; return out }
                    else -> throw ParseException("expected ',' or '}' at offset $pos")
                }
            }
        }

        private fun readArray(): List<Any?> {
            expect('[')
            val out = ArrayList<Any?>()
            skipWhitespace()
            if (pos < text.length && text[pos] == ']') { pos++; return out }
            while (true) {
                out.add(readValue())
                skipWhitespace()
                if (pos >= text.length) throw ParseException("unterminated array")
                when (text[pos]) {
                    ',' -> pos++
                    ']' -> { pos++; return out }
                    else -> throw ParseException("expected ',' or ']' at offset $pos")
                }
            }
        }

        private fun readString(): String {
            expect('"')
            val out = StringBuilder()
            while (true) {
                if (pos >= text.length) throw ParseException("unterminated string")
                when (val ch = text[pos++]) {
                    '"' -> return out.toString()
                    '\\' -> {
                        if (pos >= text.length) throw ParseException("dangling escape")
                        when (val esc = text[pos++]) {
                            '"' -> out.append('"')
                            '\\' -> out.append('\\')
                            '/' -> out.append('/')
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000C')
                            'n' -> out.append('\n')
                            'r' -> out.append('\r')
                            't' -> out.append('\t')
                            'u' -> {
                                if (pos + 4 > text.length) {
                                    throw ParseException("truncated \\u escape")
                                }
                                val hex = text.substring(pos, pos + 4)
                                pos += 4
                                out.append(hex.toInt(16).toChar())
                            }
                            else -> throw ParseException("unknown escape \\$esc")
                        }
                    }
                    else -> out.append(ch)
                }
            }
        }

        private fun readNumber(): Any {
            val start = pos
            if (pos < text.length && (text[pos] == '-' || text[pos] == '+')) pos++
            var isReal = false
            while (pos < text.length) {
                val ch = text[pos]
                when {
                    ch.isDigit() -> pos++
                    ch == '.' || ch == 'e' || ch == 'E' -> { isReal = true; pos++ }
                    (ch == '-' || ch == '+') && (text[pos - 1] == 'e' || text[pos - 1] == 'E') ->
                        pos++
                    else -> break
                }
            }
            val raw = text.substring(start, pos)
            if (raw.isEmpty()) throw ParseException("expected a number at offset $start")
            return if (isReal) {
                raw.toDoubleOrNull() ?: throw ParseException("bad number: $raw")
            } else {
                raw.toLongOrNull() ?: raw.toDoubleOrNull()
                    ?: throw ParseException("bad number: $raw")
            }
        }
    }
}
