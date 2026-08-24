#!/usr/bin/env python3
"""The two transports, and the session logic they share.

Wi-Fi and Bluetooth differ only in how a byte stream is obtained. Once there is
one, :func:`serve_session` handles it identically — same framing, same
authentication, same commands — so the two paths cannot drift apart in
behaviour, and choosing "Bluetooth only" costs no functionality.

Bluetooth uses RFCOMM rather than BLE. BLE's throughput would make sending a
100 KB photo take minutes; RFCOMM manages it in a couple of seconds. Python's
stdlib speaks RFCOMM through ``AF_BLUETOOTH`` on Linux, so no third-party
Bluetooth package is needed.
"""

import logging
import os
import socket
import threading

from . import protocol
from .commands import dispatch

log = logging.getLogger("inky.server")

DEFAULT_TCP_PORT = 8765
DEFAULT_RFCOMM_CHANNEL = 3

# A phone that connects and then says nothing must not hold the frame awake.
SESSION_TIMEOUT = 120

# Commands a peer may call before it has proved it knows the secret. Only ever
# a liveness probe: everything that reads or changes state requires a signature.
UNAUTHENTICATED = {"ping"}


def serve_session(stream, ctx, secret, guard, peer="?", on_activity=None):
    """Handle one connected client until it disconnects.

    ``stream`` is a buffered binary file object supporting readline/read/write.
    """
    while True:
        try:
            message = protocol.decode(stream)
        except protocol.ProtocolError as exc:
            log.warning("%s: bad frame: %s", peer, exc)
            _try_send(stream, *protocol.build_response(
                False, error={"message": "bad frame: %s" % exc}))
            return
        if message is None:
            return

        header, payload = message
        cmd = header.get("cmd")

        if cmd in UNAUTHENTICATED:
            _try_send(stream, *protocol.build_response(
                True, result={"pong": True, "name": ctx.library.current}))
            continue

        try:
            protocol.verify(secret, header, payload, guard)
        except protocol.ProtocolError as exc:
            log.warning("%s: rejected %r: %s", peer, cmd, exc)
            _try_send(stream, *protocol.build_response(
                False, error={"message": "authentication failed"}))
            return

        # An authenticated peer is actively using the frame, so push back the
        # scheduled shutdown; otherwise it would power off mid-transfer.
        if on_activity is not None:
            try:
                on_activity()
            except Exception:
                log.exception("keep-awake failed")

        ok, result, out = dispatch(ctx, cmd, header.get("args"), payload)
        log.info("%s: %s -> %s", peer, cmd, "ok" if ok else "error")
        if ok:
            response, out_payload = protocol.build_response(True, result=result,
                                                            payload=out)
        else:
            response, out_payload = protocol.build_response(False, error=result)
        if not _try_send(stream, response, out_payload):
            return


def _try_send(stream, header, payload=b""):
    try:
        stream.write(protocol.encode(header, payload))
        stream.flush()
        return True
    except (OSError, ValueError):
        return False


class _BaseServer:
    """Accept loop shared by both transports.

    Deliberately *holds* a thread rather than subclassing ``threading.Thread``:
    Thread reserves a surprising number of private names — ``_stop`` and
    ``_handle`` among them — and shadowing one of those breaks the interpreter's
    own bookkeeping in ways that surface far from the cause.
    """

    def __init__(self, ctx, secret, on_activity=None):
        self.name = self.__class__.__name__
        self.ctx = ctx
        self.secret = secret
        self.on_activity = on_activity
        self.guard = protocol.ReplayGuard()
        self.sock = None
        self._thread = None
        self._shutdown = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._accept_loop,
                                        name=self.name, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._shutdown.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _serve_client(self, conn, peer):
        conn.settimeout(SESSION_TIMEOUT)
        try:
            with conn.makefile("rwb", buffering=0) as stream:
                serve_session(stream, self.ctx, self.secret, self.guard,
                              peer=peer, on_activity=self.on_activity)
        except (OSError, socket.timeout) as exc:
            log.info("%s: disconnected (%s)", peer, exc)
        except Exception:
            log.exception("%s: session failed", peer)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _accept_loop(self):
        if self.sock is None:
            try:
                self.sock = self._listen()
            except Exception as exc:
                log.error("%s could not start: %s", self.name, exc)
                return
        log.info("%s listening", self.name)
        while not self._shutdown.is_set():
            try:
                conn, addr = self.sock.accept()
            except OSError:
                if self._shutdown.is_set():
                    return
                continue
            threading.Thread(target=self._serve_client, args=(conn, str(addr)),
                             daemon=True).start()


class WifiServer(_BaseServer):
    """Plain TCP on the local network."""

    def __init__(self, ctx, secret, port=DEFAULT_TCP_PORT, host="0.0.0.0",
                 on_activity=None):
        super().__init__(ctx, secret, on_activity)
        self.port = port
        self.host = host

    def _listen(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(4)
        return sock


class BluetoothServer(_BaseServer):
    """RFCOMM, for use with no network at all."""

    def __init__(self, ctx, secret, channel=DEFAULT_RFCOMM_CHANNEL,
                 on_activity=None):
        super().__init__(ctx, secret, on_activity)
        self.channel = channel

    @staticmethod
    def available():
        return hasattr(socket, "AF_BLUETOOTH") and hasattr(socket, "BTPROTO_RFCOMM")

    def _listen(self):
        if not self.available():
            raise RuntimeError("this Python has no Bluetooth support")
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                             socket.BTPROTO_RFCOMM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", self.channel))
        sock.listen(2)
        return sock


class Beacon:
    """Answer discovery probes so the app can find the frame without mDNS.

    Android's mDNS support is inconsistent enough that a plain UDP broadcast is
    more dependable, needs no dependency, and matters here because the frame is
    only awake for a couple of minutes at a time: the app must find it fast.

    The reply deliberately carries no secret — only enough for the app to know
    which frame this is and where to connect.
    """

    PORT = 45454
    PROBE = b"INKY-DISCOVER-1"

    def __init__(self, name, tcp_port=DEFAULT_TCP_PORT, version="0.0.0",
                 port=None):
        self.frame_name = name
        self.tcp_port = tcp_port
        self.version = version
        self.port = port or self.PORT
        self.sock = None
        self._thread = None
        self._shutdown = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._listen_loop, name="Beacon",
                                        daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._shutdown.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _listen_loop(self):
        import json
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self.port))
            self.sock = sock
        except OSError as exc:
            log.error("beacon could not start: %s", exc)
            return
        log.info("beacon listening on udp/%d", self.port)
        while not self._shutdown.is_set():
            try:
                data, addr = sock.recvfrom(256)
            except OSError:
                if self._shutdown.is_set():
                    return
                continue
            if not data.startswith(self.PROBE):
                continue
            reply = json.dumps({
                "service": "inky-picture-frame",
                "name": self.frame_name,
                "port": self.tcp_port,
                "version": self.version,
            }).encode("utf-8")
            try:
                sock.sendto(reply, addr)
            except OSError:
                pass
