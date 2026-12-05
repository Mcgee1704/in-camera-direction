import argparse
import base64
from contextlib import contextmanager, redirect_stdout
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from scripts import local_model_review
from scripts.review_context import add_review_command, build_packet, digest


JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgEBAQEBAUFBQUFBQYGBgYGBgYGBgYGBgYHBwcICAgH"
    "BwcGBgcHCAgICAkJCQgICAgJCQoKCgwMCwsODg4RERT/xABKAAEAAAAAAAAAAAAAAAAAAAAAAQEAAAAAAAAAAAAAAAAAAAAAEAEA"
    "AAAAAAAAAAAAAAAAAAAAEQEAAAAAAAAAAAAAAAAAAAAA/8AAEQgAEAAQAwEiAAIRAAMRAP/aAAwDAQACEQMRAD8AAA//2Q=="
)
SMALL = "small-vision:3b"
FOCUSED = "focused-vision:8b"
ADVICE = {"summary": "A gray frame.", "observations": ["Gray in the first frame."], "uncertainties": []}


@contextmanager
def local_server(tags=None, show=None, advisory=None, redirect=False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            calls.append((self.path, None))
            if redirect:
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            self.respond({"models": entries})

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, payload))
            if self.path == "/api/show":
                self.respond(show if show is not None else {"capabilities": ["vision", "completion"]})
            elif self.path == "/api/chat":
                self.respond({
                    "model": payload["model"], "done": True, "done_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(advisory or ADVICE)},
                })
            else:
                self.send_error(404)

        def respond(self, obj):
            payload = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    entries = tags if tags is not None else [
        {"name": name, "model": name, "size": 1_000_000, "digest": char * 64}
        for name, char in ((SMALL, "a"), (FOCUSED, "b"))
    ]
    calls = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield server.server_port, calls
        finally:
            server.shutdown()
            thread.join()


class LocalModelReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        self.frame = self.evidence / "sample.jpg"
        self.frame.write_bytes(JPEG)
        self.inventory = self.evidence / "inventory.json"
        self.inventory.write_text(json.dumps({"version": 1, "sources": [{
            "clip": "clip-demo", "status": "ready", "duration_seconds": 10,
            "frames": [{"seek_seconds": 3, "file": "sample.jpg"}],
            "file": "/private/source.mov", "encoded_size": [220, 320],
        }]}))
        self.transcript = self.root / "words.json"
        self.transcript.write_text(json.dumps({"words": [
            {"start": 0, "end": 1, "word": "excluded line"}, {"start": 2, "end": 4, "word": "gray card"},
        ]}))
        self.packet = self.root / "packet.json"
        self.output = self.root / "review.json"

    def write_packet(self, task="describe-shot", **changes):
        packet = build_packet(self.inventory, "clip-demo", 2, 5, task, self.transcript)
        del packet["context_sha256"]
        packet.update(changes)
        packet["context_sha256"] = digest(packet)
        self.packet.write_text(json.dumps(packet))
        return packet

    def review(self, port, *options, models=True):
        parser = argparse.ArgumentParser()
        local_model_review.add_review_model_command(parser.add_subparsers(required=True))
        flags = ["--small-model", SMALL, "--focused-model", FOCUSED] if models else []
        args = parser.parse_args(["review-model", str(self.packet), "--evidence-root", str(self.evidence),
                                  "--output", str(self.output), "--port", str(port), *flags, *options])
        with redirect_stdout(io.StringIO()):
            args.handler(args)
        result = json.loads(self.output.read_text())
        self.output.unlink()
        return result

    def test_deterministic_without_models_makes_no_http_requests(self):
        self.write_packet("media-check")
        with local_server() as (port, calls):
            report = self.review(port, models=False)
        self.assertEqual(report["tier"], "deterministic")
        self.assertIsNone(report["advisory"])
        self.assertEqual(report["technical"]["encoded_size"], [220, 320])
        self.assertEqual(calls, [])

    def test_existing_report_skips_model_requests_and_stays_intact(self):
        self.write_packet()
        self.output.write_text("existing output")
        with local_server() as (port, calls):
            with self.assertRaises(FileExistsError):
                self.review(port)
        self.assertEqual(calls, [])
        self.assertEqual(self.output.read_text(), "existing output")

    def test_hosted_recommendations_and_existing_local_packet_respect_opt_out(self):
        self.write_packet()
        marker = self.root / ".config/in-camera-direction/no-local-ai"
        marker.parent.mkdir(parents=True)
        marker.touch()
        with local_server() as (port, calls):
            with self.assertRaisesRegex(ValueError, "authorized hosted assistant"):
                self.review(port)
            for task, expected in (("describe-shot", "hosted-routine"), ("subject-choice", "hosted-focused")):
                self.assertEqual(self.write_packet(task)["recommended_tier"], expected)
                with self.assertRaisesRegex(ValueError, "authorized hosted assistant"):
                    self.review(port)
            self.write_packet("media-check")
            self.assertIsNone(self.review(port)["model"])
            self.assertEqual(calls, [])

    def test_portable_hosted_only_packet_without_device_marker(self):
        parser = argparse.ArgumentParser()
        add_review_command(parser.add_subparsers(required=True))
        with local_server() as (port, calls):
            for task, expected in (("describe-shot", "hosted-routine"),
                                   ("story-decision", "hosted-focused"),
                                   ("media-check", "deterministic")):
                args = parser.parse_args(["review-packet", str(self.inventory), "--clip", "clip-demo",
                                          "--start", "2", "--end", "5", "--task", task,
                                          "--hosted-only", "--output", str(self.packet)])
                with redirect_stdout(io.StringIO()):
                    args.handler(args)
                self.assertEqual(json.loads(self.packet.read_text())["recommended_tier"], expected)
                if task == "media-check":
                    self.assertIsNone(self.review(port)["model"])
                else:
                    with self.assertRaisesRegex(ValueError, "authorized hosted assistant"):
                        self.review(port)
                self.packet.unlink()
            self.assertEqual(calls, [])

    def test_hosted_transcript_shares_only_complete_words_in_the_window(self):
        def word(start, end, text):
            return {"start": start, "end": end, "word": text}

        left = word(1.5, 2.5, "earlier")
        inside = word(2, 5, "approved")
        right = word(4.5, 5.5, "later")
        self.transcript.write_text(json.dumps({"words": [left, inside, right]}))
        packet = build_packet(self.inventory, "clip-demo", 2, 5, "speech-boundary",
                              self.transcript, hosted_only=True)
        self.assertEqual(packet["words"], [inside])
        self.assertTrue(packet["candidate_transcript_truncated"])
        self.assertEqual(self.write_packet("speech-boundary")["words"], [left, inside, right])

    def test_routes_exactly_and_only_sends_selected_evidence(self):
        for task, tier, model in (("describe-shot", "small-local", SMALL),
                                  ("ambiguous-direction", "focused", FOCUSED)):
            with self.subTest(task=task), local_server() as (port, calls):
                packet = self.write_packet(task)
                report = self.review(port)
                self.assertEqual(report["context_sha256"], packet["context_sha256"])
                self.assertEqual(report["tier"], tier)
                self.assertEqual(report["model"]["name"], model)
                self.assertEqual(report["advisory"], ADVICE)
                self.assertEqual([path for path, _ in calls], ["/api/tags", "/api/show", "/api/chat"])
                self.assertEqual(calls[1][1], {"model": model + ":local"})
                request = calls[2][1]
                self.assertEqual(request["model"], model + ":local")
                self.assertEqual(len(request["messages"]), 2)
                self.assertNotIn("tools", request)
                evidence = request["messages"][1]
                self.assertEqual(evidence["images"], [base64.b64encode(JPEG).decode()])
                self.assertIn("gray card", evidence["content"])
                self.assertNotIn("excluded line", str(request))
                self.assertNotIn("/private", str(request))
                self.assertNotIn("sample.jpg", str(request))

    def test_cache_reuses_inference_until_context_or_installed_model_changes(self):
        flags = ("--cache", str(self.root / "cache"))
        self.write_packet()
        with local_server() as (port, calls):
            self.assertFalse(self.review(port, *flags)["cache_hit"])
            self.assertTrue(self.review(port, *flags)["cache_hit"])
            self.assertEqual([path for path, _ in calls].count("/api/chat"), 1)
        with local_server(tags=[{"name": SMALL, "model": SMALL, "size": 1_000_000, "digest": "2" * 64}]) as (port, calls):
            self.assertFalse(self.review(port, *flags)["cache_hit"])
            self.write_packet(candidate_transcript_truncated=True)
            self.assertFalse(self.review(port, *flags)["cache_hit"])
            self.assertEqual([path for path, _ in calls].count("/api/chat"), 2)

    def test_ignores_environment_proxy_and_refuses_redirect(self):
        self.write_packet()
        with local_server(redirect=True) as (port, calls), local_server() as (proxy_port, proxy_calls):
            env = {"HTTP_PROXY": f"http://127.0.0.1:{proxy_port}", "NO_PROXY": "",
                   "http_proxy": f"http://127.0.0.1:{proxy_port}", "no_proxy": ""}
            with patch.dict(os.environ, env), self.assertRaisesRegex(ValueError, "302"):
                self.review(port)
            self.assertEqual(calls, [("/api/tags", None)])
            self.assertEqual(proxy_calls, [])

    def test_rejects_remote_or_uninstalled_models_without_an_inference_request(self):
        self.write_packet()
        for flags, tags, show, expected in (
            (("--small-model", "gpt-oss:cloud"), None, None, []),
            (("--small-model", "example.com/model:latest"), None, None, []),
            (("--small-model", "missing:latest"), None, None, ["/api/tags"]),
            ((), [{"name": SMALL, "size": 1_000_000, "digest": "a" * 64,
                   "remote_host": "https://example.invalid", "remote_model": "cloud-model"}],
             None, ["/api/tags"]),
            ((), None, {"remote_model": "cloud-model"}, ["/api/tags", "/api/show"]),
            ((), None, {"capabilities": ["completion"]}, ["/api/tags", "/api/show"]),
        ):
            with self.subTest(flags=flags, tags=tags, show=show), local_server(tags=tags, show=show) as (port, calls):
                with self.assertRaises(ValueError):
                    self.review(port, *flags)
                self.assertEqual([path for path, _ in calls], expected)
        self.assertFalse(self.output.exists())

    def test_validates_packet_digest_route_budgets_and_jpeg_before_transport(self):
        good_packet = self.write_packet()
        cases = [
            {"source_range": [2, 12]},
            {"recommended_tier": "focused"},
            {"budget": {"maximum_frames": 20, "maximum_characters": 1200}},
            {"frames": good_packet["frames"] * 4},
            {"words": [{"start": 2, "end": 4, "word": "x" * 1200}]},
            {"frames": [dict(good_packet["frames"][0], evidence_file="../sample.jpg")]},
            {"frames": [dict(good_packet["frames"][0], sha256="d" * 64)]},
        ]
        with local_server() as (port, calls):
            for changes in cases:
                with self.subTest(changes=list(changes)):
                    self.write_packet(**changes)
                    with self.assertRaises((ValueError, OSError)):
                        self.review(port)
            for blob in (
                JPEG.replace(b"\xff\xc0\x00\x11\x08\x00\x10", b"\xff\xc0\x00\x11\x08\x04\x00"),
                JPEG + b"x" * (300 * 1024),
                b"not a jpeg",
            ):
                self.frame.write_bytes(blob)
                self.write_packet()
                with self.assertRaises(ValueError):
                    self.review(port)
            self.frame.write_bytes(JPEG)
            self.packet.write_text(json.dumps(dict(good_packet, context_sha256="e" * 64)))
            with self.assertRaisesRegex(ValueError, "digest"):
                self.review(port)
            self.packet.write_bytes(b" " * (257 * 1024))
            with self.assertRaises(ValueError):
                self.review(port)
        self.assertEqual(calls, [])

    def test_rejects_symlink_even_when_target_matches_the_frame_digest(self):
        packet = self.write_packet()
        sibling = self.root / self.frame.name
        self.frame.rename(sibling)
        self.frame.symlink_to(sibling)
        self.assertEqual(packet["frames"][0]["sha256"], hashlib.sha256(JPEG).hexdigest())
        with local_server() as (port, calls):
            with self.assertRaises((ValueError, OSError)):
                self.review(port)
        self.assertEqual(calls, [])

    def test_rejects_non_advisory_response_without_cache_or_report(self):
        self.write_packet()
        cache = self.root / "cache"
        with local_server(advisory={"summary": "wrong schema", "tool_calls": ["anything"]}) as (port, _):
            with self.assertRaises(ValueError):
                self.review(port, "--cache", str(cache))
        self.assertFalse(self.output.exists())
        self.assertEqual(list(cache.glob("*.json")), [])
