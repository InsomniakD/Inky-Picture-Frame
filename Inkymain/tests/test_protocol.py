#!/usr/bin/env python3
"""Tests for the wire format and its authentication."""

import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from inky_net import protocol as P

SECRET = "a-shared-pairing-secret"


def roundtrip(header, payload=b""):
    return P.decode(io.BytesIO(P.encode(header, payload)))


class TestFraming(unittest.TestCase):

    def test_roundtrip_without_payload(self):
        header, payload = P.build_request("status.get", secret=SECRET)
        got_header, got_payload = roundtrip(header, payload)
        self.assertEqual(got_header["cmd"], "status.get")
        self.assertEqual(got_payload, b"")

    def test_roundtrip_with_binary_payload(self):
        blob = os.urandom(5000)
        header, payload = P.build_request("photo.add", {"name": "x.jpg"},
                                          payload=blob, secret=SECRET)
        got_header, got_payload = roundtrip(header, payload)
        self.assertEqual(got_payload, blob)
        self.assertEqual(got_header["bytes"], 5000)

    def test_payload_containing_newlines_survives(self):
        """The header is newline-delimited; the payload must still be 8-bit clean."""
        blob = b"\n\n{\"not\":\"a header\"}\n\n" * 10
        header, payload = P.build_request("photo.add", payload=blob, secret=SECRET)
        _, got = roundtrip(header, payload)
        self.assertEqual(got, blob)

    def test_two_messages_back_to_back(self):
        a = P.encode(*P.build_request("a", secret=SECRET))
        b = P.encode(*P.build_request("b", payload=b"xyz", secret=SECRET))
        stream = io.BytesIO(a + b)
        first = P.decode(stream)
        second = P.decode(stream)
        self.assertEqual(first[0]["cmd"], "a")
        self.assertEqual(second[0]["cmd"], "b")
        self.assertEqual(second[1], b"xyz")
        self.assertIsNone(P.decode(stream))

    def test_clean_eof_returns_none(self):
        self.assertIsNone(P.decode(io.BytesIO(b"")))

    def test_truncated_payload_is_an_error(self):
        raw = P.encode(*P.build_request("x", payload=b"1234567890", secret=SECRET))
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(raw[:-4]))

    def test_header_without_newline_is_an_error(self):
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(b'{"v":1,"bytes":0}'))

    def test_garbage_header_is_an_error(self):
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(b"not json at all\n"))

    def test_non_object_header_is_an_error(self):
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(b"[1,2,3]\n"))

    def test_absurd_payload_length_is_refused_before_allocating(self):
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(b'{"v":1,"bytes":999999999999}\n'))

    def test_negative_payload_length_is_refused(self):
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(b'{"v":1,"bytes":-1}\n'))

    def test_overlong_header_is_refused(self):
        raw = b'{"v":1,"pad":"' + b"A" * (P.MAX_HEADER_BYTES + 10) + b'"}\n'
        with self.assertRaises(P.ProtocolError):
            P.decode(io.BytesIO(raw))


class TestAuth(unittest.TestCase):

    def test_valid_request_verifies(self):
        header, payload = P.build_request("status.get", secret=SECRET)
        P.verify(SECRET, header, payload)          # must not raise

    def test_wrong_secret_is_rejected(self):
        header, payload = P.build_request("power.reboot", secret=SECRET)
        with self.assertRaises(P.ProtocolError):
            P.verify("the-wrong-secret", header, payload)

    def test_unsigned_request_is_rejected(self):
        header, payload = P.build_request("power.reboot")
        self.assertNotIn("auth", header)
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, payload)

    def test_tampering_with_the_command_is_detected(self):
        header, payload = P.build_request("photo.list", secret=SECRET)
        header["cmd"] = "power.reboot"
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, payload)

    def test_tampering_with_args_is_detected(self):
        header, payload = P.build_request("photo.delete", {"names": ["a.jpg"]},
                                          secret=SECRET)
        header["args"] = {"names": ["everything.jpg"]}
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, payload)

    def test_swapping_the_payload_is_detected(self):
        header, payload = P.build_request("photo.add", payload=b"real photo",
                                          secret=SECRET)
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, b"malicious replacement")

    def test_wrong_protocol_version_is_rejected(self):
        header, payload = P.build_request("status.get", secret=SECRET)
        header["v"] = 99
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, payload)


class TestReplayGuard(unittest.TestCase):

    def setUp(self):
        self.now = 1_700_000_000.0
        self.guard = P.ReplayGuard(clock=lambda: self.now)

    def test_a_fresh_request_passes(self):
        self.guard.check(P.new_nonce(), int(self.now))

    def test_the_same_nonce_twice_is_rejected(self):
        nonce = P.new_nonce()
        self.guard.check(nonce, int(self.now))
        with self.assertRaises(P.ProtocolError):
            self.guard.check(nonce, int(self.now))

    def test_a_captured_request_cannot_be_replayed(self):
        """The whole point: recording 'reboot' must not let you resend it."""
        header, payload = P.build_request("power.reboot", secret=SECRET)
        header["ts"] = int(self.now)
        header["auth"] = P.sign(SECRET, header)
        P.verify(SECRET, header, payload, self.guard)
        with self.assertRaises(P.ProtocolError):
            P.verify(SECRET, header, payload, self.guard)

    def test_stale_timestamp_is_rejected(self):
        with self.assertRaises(P.ProtocolError):
            self.guard.check(P.new_nonce(), int(self.now - 600))

    def test_far_future_timestamp_is_rejected(self):
        with self.assertRaises(P.ProtocolError):
            self.guard.check(P.new_nonce(), int(self.now + 600))

    def test_old_nonces_are_evicted_so_memory_does_not_grow(self):
        for _ in range(50):
            self.guard.check(P.new_nonce(), int(self.now))
        self.assertEqual(len(self.guard._seen), 50)
        self.now += P.CLOCK_SKEW_SECONDS * 3
        self.guard.check(P.new_nonce(), int(self.now))
        self.assertEqual(len(self.guard._seen), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
