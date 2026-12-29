/*
 * Copyright (C) 2026 the xrnrule authors
 *
 * This file is part of Loop Habit Tracker.
 *
 * Loop Habit Tracker is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by the
 * Free Software Foundation, either version 3 of the License, or (at your
 * option) any later version.
 *
 * Loop Habit Tracker is distributed in the hope that it will be useful, but
 * WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
 * or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
 * more details.
 *
 * You should have received a copy of the GNU General Public License along
 * with this program. If not, see <http://www.gnu.org/licenses/>.
 */

package org.isoron.uhabits.xrnsync

import java.io.BufferedInputStream
import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import kotlin.concurrent.thread

/**
 * A made-up server for the sync's HTTP calls: one request per connection, answered by [answer]
 * from the path and the request's headers (lower-case names, with the address's query as "?" and a
 * push's JSON as "body"). The JDK's own HttpServer isn't on an Android unit test's classpath.
 * [atOnce]: an answer that takes its time (a long-poll) doesn't keep the next request waiting.
 */
class TinyHttp(private val atOnce: Boolean = false, private val answer: (path: String, headers: Map<String, String>) -> Pair<Int, ByteArray?>) {
    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val port: Int get() = socket.localPort

    init {
        thread(isDaemon = true, name = "tiny-http") {
            while (!socket.isClosed) {
                val client = runCatching { socket.accept() }.getOrNull() ?: break
                if (atOnce) thread(isDaemon = true) { runCatching { serve(client) } } else serve(client)
            }
        }
    }

    private fun serve(client: Socket) = client.use {
        val input = BufferedInputStream(it.getInputStream())
        val target = line(input).split(" ").getOrElse(1) { "/" }
        val path = target.substringBefore('?')
        val headers = mutableMapOf("?" to target.substringAfter('?', ""))
        while (true) {
            val header = line(input)
            if (header.isEmpty()) break
            headers[header.substringBefore(':').trim().lowercase()] = header.substringAfter(':').trim()
        }
        headers["content-length"]?.toIntOrNull()?.let { n -> headers["body"] = String(input.readNBytes(n)) }
        val (status, body) = answer(path, headers)
        val bytes = body ?: ByteArray(0)
        val out = it.getOutputStream()
        out.write("HTTP/1.1 $status X\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray())
        out.write(bytes)
        out.flush()
    }

    fun stop() = socket.close()

    private fun line(input: InputStream): String {
        val bytes = StringBuilder()
        while (true) {
            val c = input.read()
            if (c < 0 || c == '\n'.code) break
            if (c != '\r'.code) bytes.append(c.toChar())
        }
        return bytes.toString()
    }
}
