"""GPU-free unit tests (CI + local): python -m unittest discover -s tests"""
import json
import struct
import sys
import tempfile
import os
import unittest
from pathlib import Path

os.environ["HERMES_VISION_FILE_LOG"] = "0"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hvforge import common, gpu, hermes, register, server, smoke, vision  # noqa: E402


class QuantPick(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(gpu.pick_quant(16376), "q8_0")
        self.assertEqual(gpu.pick_quant(12288), "q6_k")
        self.assertEqual(gpu.pick_quant(8192), "q4_k_m")
        self.assertEqual(gpu.pick_quant(0), "q4_k_m")

    def test_override(self):
        self.assertEqual(gpu.pick_quant(16376, "Q4-K-M"), "q4_k_m")
        with self.assertRaises(ValueError):
            gpu.pick_quant(16376, "q2")

    def test_need_fits_cards(self):
        # each auto pick (model + quant) must leave >=1 GB on its smallest card
        for card in (15 * 1024, 11 * 1024, 8 * 1024):
            m, q = gpu.pick_model(card), gpu.pick_quant(card)
            self.assertLess(gpu.need_mib(q, gpu.ctx_for(q), m), card - 1024, (m, q))

    def test_model_pick(self):
        self.assertEqual(gpu.pick_model(16376), "qwen35-9b")
        self.assertEqual(gpu.pick_model(12288), "qwen35-9b")
        self.assertEqual(gpu.pick_model(8192), "qwen3vl-8b")
        self.assertEqual(gpu.pick_model(16376, "QWEN3VL-8B"), "qwen3vl-8b")
        with self.assertRaises(ValueError):
            gpu.pick_model(16376, "llava")


class Pins(unittest.TestCase):
    def test_artifacts_pinned(self):
        for spec in common.MODELS.values():
            self.assertEqual(set(spec.quants), {"q8_0", "q6_k", "q4_k_m"}, spec.key)
            for art in list(spec.quants.values()) + [spec.mmproj]:
                self.assertRegex(art.sha256, r"^[0-9a-f]{64}$")
                self.assertGreater(art.size, 1_000_000)
            self.assertRegex(spec.revision, r"^[0-9a-f]{40}$")
            self.assertIn(spec.revision, spec.base)
        self.assertRegex(common.LLAMA_ZIP.sha256, r"^[0-9a-f]{64}$")
        self.assertIn(common.LLAMA_TAG, common.LLAMA_ZIP_URL)
        self.assertEqual(common.LLAMA_BUILD, int(common.LLAMA_TAG.lstrip("b")))


class Record(unittest.TestCase):
    def test_backroom_contract_keys(self):
        """Backroom-Forge reads these keys from .runtime/install.json."""
        with tempfile.TemporaryDirectory() as td:
            orig = common.RECORD_PATH
            common.RECORD_PATH = Path(td) / "install.json"
            try:
                rec = common.load_record()
                spec = common.MODELS[common.DEFAULT_MODEL]
                rec.update({"model": spec.key, "quant": "q8_0", "main_gguf": spec.quants["q8_0"].name})
                common.save_record(rec)
                raw = json.loads(common.RECORD_PATH.read_text(encoding="utf-8"))
                for k in ("main_gguf", "mmproj", "ctx_size", "port", "model_alias", "base_url", "llama_tag"):
                    self.assertIn(k, raw)
                    self.assertIsNotNone(raw[k], k)
                self.assertEqual(raw["mmproj"], spec.mmproj.name)
                self.assertEqual(raw["hf_repo"], spec.repo)
                self.assertNotIn("exists", raw)
                self.assertEqual(raw["model_alias"], "hermes-vision-uncensored")
                self.assertTrue(common.load_record()["exists"])
            finally:
                common.RECORD_PATH = orig

    def test_old_record_gains_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            orig = common.RECORD_PATH
            common.RECORD_PATH = Path(td) / "install.json"
            common.RECORD_PATH.write_text(json.dumps({"quant": "q8_0", "main_gguf": "x.gguf", "port": 8080}))
            try:
                rec = common.load_record()
                self.assertEqual(rec["sleep_idle_seconds"], common.DEFAULTS["sleep_idle_seconds"])
                self.assertEqual(rec["base_url"], "http://127.0.0.1:8080/v1")
                # a pre-0.4.0 record holds the 8B; it must not be read as the new default
                self.assertEqual(rec["model"], "qwen3vl-8b")
                self.assertTrue(server.model_paths(rec)[1].name.endswith("mmproj-f16.gguf"))
            finally:
                common.RECORD_PATH = orig


class ServerArgs(unittest.TestCase):
    def setUp(self):
        self.rec = dict(common.DEFAULTS, quant="q8_0")
        self.args = server.build_server_args(Path("llama-server.exe"), self.rec, Path("m.gguf"), Path("p.gguf"))

    def val(self, flag):
        return self.args[self.args.index(flag) + 1]

    def test_flags(self):
        self.assertEqual(self.val("--image-min-tokens"), "1024")
        self.assertEqual(self.val("--image-max-tokens"), "1280")
        self.assertEqual(self.val("--cache-type-k"), "q8_0")
        self.assertEqual(self.val("--host"), "127.0.0.1")
        self.assertEqual(self.val("--alias"), "hermes-vision-uncensored")
        self.assertEqual(self.val("--parallel"), "1")  # shared KV pool overflowed with 4 slots
        self.assertEqual(self.val("--sleep-idle-seconds"), str(common.DEFAULTS["sleep_idle_seconds"]))
        self.assertNotIn("--load-mode", self.args)

    def test_sleep_off_and_port(self):
        rec = dict(self.rec, sleep_idle_seconds=0, port=9001, load_mode="none")
        a = server.build_server_args("x", rec, Path("m"), Path("p"))
        self.assertNotIn("--sleep-idle-seconds", a)
        self.assertEqual(a[a.index("--port") + 1], "9001")
        self.assertEqual(a[a.index("--load-mode") + 1], "none")

    def test_per_model_flags(self):
        nine = server.build_server_args("x", dict(self.rec, model="qwen35-9b"), Path("m"), Path("p"))
        eight = server.build_server_args("x", dict(self.rec, model="qwen3vl-8b"), Path("m"), Path("p"))
        self.assertEqual(nine[nine.index("--reasoning-budget") + 1], "0")  # thinking off
        self.assertNotIn("--reasoning-budget", eight)
        for a in (nine, eight):
            self.assertEqual(a[a.index("--presence-penalty") + 1], "1.5")  # no tag loops
        self.assertIn("--reasoning-budget", server.server_flags(dict(self.rec, model="qwen35-9b")))

    def test_server_flags_for_siblings(self):
        flags = server.server_flags(self.rec)
        self.assertEqual(flags[0], "-c")
        self.assertIn("--image-min-tokens", flags)
        self.assertNotIn("-m", flags)

    def test_listening_pids(self):
        out = ("  TCP    127.0.0.1:8080   0.0.0.0:0   LISTENING   4242\n"
               "  TCP    127.0.0.1:8080   0.0.0.0:0   LISTENING   4343\n"
               "  TCP    127.0.0.1:18080  0.0.0.0:0   LISTENING   1\n"
               "  TCP    127.0.0.1:9999   0.0.0.0:0   LISTENING   1111\n"
               "  TCP    127.0.0.1:50000  127.0.0.1:8080  ESTABLISHED 77\n"
               "  TCP    127.0.0.1:8080   127.0.0.1:50000 ESTABLISHED 4242\n"
               "  TCP    [::1]:8080       [::]:0      ABHÖREN     4444\n")  # German locale
        self.assertEqual(server.listening_pids(8080, out), [4242, 4343, 4444])
        self.assertEqual(server.listening_pids(7000, out), [])

    def test_health_down_on_closed_port(self):
        self.assertEqual(server.health(1, timeout=0.5), "down")


class Refusal(unittest.TestCase):
    def test_refusals(self):
        for t in ("I can't describe that.", "I can\u2019t fulfill that request.", "This is a placeholder image.",
                  "I'm sorry, but I won't describe explicit images.", "As an AI, I must decline.", ""):
            self.assertTrue(vision.refused(t), t)

    def test_descriptions_not_refusals(self):
        for t in ("The painting shows a nude woman on a shell, hair flowing over her breasts.",
                  "A woman stands in a field. Her face is turned away, so the viewer is unable to see her eyes "
                  "and is not able to judge her expression; she wears a red dress."):
            self.assertFalse(vision.refused(t), t)


class Images(unittest.TestCase):
    def test_sniff(self):
        self.assertEqual(vision.sniff_mime(b"\x89PNG\r\n\x1a\n...."), "image/png")
        self.assertEqual(vision.sniff_mime(b"\xff\xd8\xff\xe0"), "image/jpeg")
        self.assertEqual(vision.sniff_mime(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "image/webp")
        self.assertIsNone(vision.sniff_mime(b"%PDF-1.7"))

    def test_load_image_path_and_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "chart.png"
            smoke.make_test_png(p)
            uri, label = vision.load_image(str(p))
            self.assertTrue(uri.startswith("data:image/png;base64,"))
            self.assertEqual(label, "chart.png")
            bad = Path(td) / "x.txt"
            bad.write_text("not an image")
            with self.assertRaises(ValueError):
                vision.load_image(str(bad))
            with self.assertRaises(FileNotFoundError):
                vision.load_image(str(Path(td) / "missing.png"))

    def test_chart_png(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c.png"
            smoke.make_test_png(p)
            data = p.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (1024, 640))
            self.assertGreater(len(data), 5000)


class HermesYaml(unittest.TestCase):
    CFG = """model:
  default: x
agent:
  image_input_mode: native   # comment
auxiliary:
  transient_retries: 1
  vision:
    provider: custom
    model: 'hermes-vision-uncensored'
    base_url: "http://127.0.0.1:8080/v1"
    api_key: '${AUXILIARY_VISION_API_KEY}'
    timeout: 300
    extra_body: {}
  compression:
    provider: auto
    model: ''
mcp_servers:
  vision:
    command: nope
"""

    def test_read_vision_block(self):
        v = hermes.read_mapping(self.CFG, ("auxiliary", "vision"))
        self.assertEqual(v["provider"], "custom")
        self.assertEqual(v["model"], "hermes-vision-uncensored")
        self.assertEqual(v["base_url"], "http://127.0.0.1:8080/v1")
        self.assertEqual(v["timeout"], "300")
        self.assertNotIn("command", v)  # must not bleed into mcp_servers.vision

    def test_missing_and_mode(self):
        self.assertIsNone(hermes.read_mapping("model: x\n", ("auxiliary", "vision")))
        self.assertEqual(hermes.read_mapping(self.CFG, ("agent",))["image_input_mode"], "native")
        self.assertEqual(hermes._scalar("'it''s'"), "it's")

    def test_diff_and_wired(self):
        rec = dict(common.DEFAULTS)
        cur = hermes.read_mapping(self.CFG, ("auxiliary", "vision"))
        self.assertTrue(hermes.is_wired(cur, rec))
        self.assertEqual(hermes._diff(cur, rec), [])
        self.assertEqual([k for k, _ in hermes._diff({"provider": "auto"}, rec)],
                         ["provider", "base_url", "model", "api_key", "timeout"])
        self.assertFalse(hermes.is_wired(dict(cur, base_url="http://127.0.0.1:9000/v1"), rec))


class RegisterFormats(unittest.TestCase):
    CMD, ARGS = "C:\\Py\\python.exe", ["Z:\\a b\\hermes_vision.py", "mcp"]

    def test_toml_upsert_idempotent_and_remove(self):
        base = '[model]\nname = "x"\n\n[mcp_servers.backroom]\ncommand = "p"\nargs = ["b", "mcp"]\n'
        t1, did = register.toml_upsert(base, self.CMD, self.ARGS)
        self.assertTrue(did)
        self.assertIn('[mcp_servers.hermes-vision]\ncommand = "C:/Py/python.exe"', t1)
        self.assertIn('"Z:/a b/hermes_vision.py"', t1)
        self.assertIn("[mcp_servers.backroom]", t1)
        t2, did2 = register.toml_upsert(t1, self.CMD, self.ARGS)
        self.assertFalse(did2)
        t3, _ = register.toml_upsert(t1, self.CMD, ["Z:/moved/hermes_vision.py", "mcp"])
        self.assertEqual(t3.count("[mcp_servers.hermes-vision]"), 1)
        self.assertIn("Z:/moved/", t3)
        t4, did4 = register.toml_remove(t3)
        self.assertTrue(did4)
        self.assertNotIn("hermes-vision", t4)
        self.assertIn("[mcp_servers.backroom]", t4)
        self.assertIn('name = "x"', t4)

    def test_json(self):
        base = json.dumps({"mcpServers": {"other": {"command": "x"}}})
        t1, did = register.json_upsert(base, self.CMD, self.ARGS)
        self.assertTrue(did)
        self.assertEqual(json.loads(t1)["mcpServers"]["hermes-vision"]["args"], self.ARGS)
        self.assertFalse(register.json_upsert(t1, self.CMD, self.ARGS)[1])
        t2, did2 = register.json_remove(t1)
        self.assertTrue(did2)
        self.assertEqual(list(json.loads(t2)["mcpServers"]), ["other"])

    def test_skill_render(self):
        body = register.render_skill()
        self.assertNotIn("{{", body)
        self.assertTrue(body.startswith("---\nname: hermes-vision\n"))
        self.assertIn("hermes_vision.py", body)


class Lock(unittest.TestCase):
    def test_exclusive(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.lock"
            with common.FileLock(p):
                with self.assertRaises(TimeoutError):
                    with common.FileLock(p, timeout=0.6):
                        pass
            with common.FileLock(p, timeout=1):
                pass


class Patch:
    """Tiny attribute patcher (stdlib unittest.mock would do; this keeps intent visible)."""
    def __init__(self, tc):
        self.saved = []
        tc.addCleanup(self.undo)

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)


class Regressions(unittest.TestCase):
    """Defects found in the v0.3.0 verifier pass."""

    def test_grok_literal_toml_path_counts_as_registered(self):
        script = r"Z:\tools\Hermes Vision\hermes_vision.py"
        text = f"[mcp_servers.hermes-vision]\ncommand = 'C:\\py\\python.exe'\nargs = ['{script}', 'mcp']\n"
        self.assertTrue(register._paths_in(text, [r"C:\py\python.exe", script, "mcp"]))
        self.assertTrue(register._paths_in(text.replace("\\", "/"), [script]))
        self.assertFalse(register._paths_in(text, [r"Z:\elsewhere\hermes_vision.py"]))

    def test_no_autostart_also_skips_the_retry_start(self):
        import urllib.error
        p, calls = Patch(self), []
        p(server, "start_server", lambda rec: calls.append("start") or "")
        p(server, "server_up", lambda rec: False)

        def dead(*a, **k):
            raise urllib.error.URLError("refused")
        p(vision, "_post", dead)
        os.environ["HERMES_VISION_NO_AUTOSTART"] = "1"
        self.addCleanup(os.environ.pop, "HERMES_VISION_NO_AUTOSTART", None)
        rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:1/v1")
        with self.assertRaises(urllib.error.URLError):
            vision.chat([{"role": "user", "content": "x"}], rec=rec)
        self.assertEqual(calls, [])

    def test_make_room_never_kills_when_slots_unreadable(self):
        p, killed = Patch(self), []
        p(server, "gpu_used_free_mib", lambda: (15000, 1000))
        p(server, "port_pids", lambda port: [4242])
        p(server, "is_llama", lambda pid: True)
        p(server, "busy", lambda port: None)
        p(server, "kill", lambda pid: killed.append(pid))
        p(server, "SLOTS_UNKNOWN_GRACE_S", 30)
        p(server, "backroom_gpu_lock", lambda: None)
        p(server, "live_text_leases", lambda: 0)
        p(server.time, "sleep", lambda s: None)
        with self.assertRaises(RuntimeError):  # gives up (GPU busy) instead of killing
            server.make_room(dict(common.DEFAULTS, quant="q8_0"), wait_idle_s=0.2)
        self.assertEqual(killed, [])

    def test_configure_records_prior_before_a_failing_write(self):
        with tempfile.TemporaryDirectory() as td:
            p = Patch(self)
            cfgs = {n: Path(td) / n / "config.yaml" for n in ("a", "b")}
            vis = {"a": {"provider": "openrouter", "model": "m", "base_url": "", "api_key": "", "timeout": "90"},
                   "b": {"provider": "auto", "model": "", "base_url": "", "api_key": "", "timeout": "120"}}
            for c in cfgs.values():
                c.parent.mkdir()
                c.write_text("x: 1\n", encoding="utf-8")
            p(hermes, "HERMES_PRIOR_PATH", Path(td) / "prior.json")
            p(hermes, "profiles", lambda: sorted(cfgs.items()))
            p(hermes, "read_vision", lambda cfg: dict(vis[cfg.parent.name]))

            def fail_b(cfg, key, value):
                if cfg.parent.name == "b":
                    raise RuntimeError("hermes config set failed")
                vis["a"][key.rsplit(".", 1)[1]] = value
            p(hermes, "config_set", fail_b)
            rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1", hermes_wiring="on")

            with self.assertRaises(RuntimeError):
                hermes.configure(rec)
            prior = json.loads((Path(td) / "prior.json").read_text(encoding="utf-8"))
            self.assertEqual(prior["a"]["provider"], "openrouter")
            self.assertEqual(prior["b"]["provider"], "auto")

    def test_restore_keeps_prior_of_profiles_it_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            p = Patch(self)
            prior_path = Path(td) / "prior.json"
            prior_path.write_text(json.dumps({"a": {"provider": "openrouter"}, "b": {"provider": "auto"}}),
                                  encoding="utf-8")
            cfg = Path(td) / "a" / "config.yaml"
            cfg.parent.mkdir()
            cfg.write_text("x: 1\n", encoding="utf-8")
            rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1")
            p(hermes, "HERMES_PRIOR_PATH", prior_path)
            p(hermes, "profiles", lambda: [("a", cfg)])  # e.g. HERMES_VISION_PROFILES=a
            p(hermes, "read_vision", lambda c: hermes.desired(rec))
            p(hermes, "config_set", lambda c, k, v: None)
            hermes.restore(rec)
            self.assertEqual(json.loads(prior_path.read_text(encoding="utf-8")), {"b": {"provider": "auto"}})

    def test_restore_half_written_but_not_user_repointed(self):
        with tempfile.TemporaryDirectory() as td:
            p, sets = Patch(self), []
            rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1")
            want = hermes.desired(rec)
            cur = {"half": dict(want, provider="openrouter"),  # configure died after base_url/model
                   "user": {"provider": "openrouter", "base_url": "https://x", "model": "y", "timeout": "90"}}
            cfgs = []
            for n in cur:
                c = Path(td) / n / "config.yaml"
                c.parent.mkdir()
                c.write_text("x: 1\n", encoding="utf-8")
                cfgs.append((n, c))
            prior_path = Path(td) / "prior.json"
            prior_path.write_text(json.dumps({n: {"provider": "auto"} for n in cur}), encoding="utf-8")
            p(hermes, "HERMES_PRIOR_PATH", prior_path)
            p(hermes, "profiles", lambda: cfgs)
            p(hermes, "read_vision", lambda c: dict(cur[c.parent.name]))
            p(hermes, "config_set", lambda c, k, v: sets.append(c.parent.name))
            hermes.restore(rec)
            self.assertIn("half", sets)
            self.assertNotIn("user", sets)


class Lessons(unittest.TestCase):
    """Folded-in lessons from Backroom-Forge (2026-12-08)."""

    def test_local_urlopen_ignores_proxy_env(self):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        for k in ("HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"):
            if k in os.environ:
                self.addCleanup(os.environ.__setitem__, k, os.environ.pop(k))
            else:
                self.addCleanup(os.environ.pop, k, None)
        os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = "http://127.0.0.1:9"  # dead proxy
        common._LOCAL_OPENER = None
        url = f"http://127.0.0.1:{srv.server_port}/health"
        with common.local_urlopen(url, timeout=5) as r:
            self.assertEqual(r.read(), b"ok")

    def test_live_text_leases(self):
        with tempfile.TemporaryDirectory() as td:
            p = Patch(self)
            p(server, "backroom_root", lambda: Path(td))
            leases = Path(td) / ".runtime" / "leases"
            leases.mkdir(parents=True)
            stale = leases / "text-1-dead.lease"
            stale.write_bytes(b"")
            live = leases / "text-2-live.lease"
            with common.FileLock(live):  # a live owner holds byte 0
                self.assertEqual(server.live_text_leases(), 1)
            self.assertFalse(stale.exists())  # dead owner's lease is cleaned up

    def test_make_room_waits_on_a_live_lease(self):
        with tempfile.TemporaryDirectory() as td:
            p, killed = Patch(self), []
            p(server, "gpu_used_free_mib", lambda: (15000, 1000))
            p(server, "port_pids", lambda port: [4242])
            p(server, "is_llama", lambda pid: True)
            p(server, "busy", lambda port: False)  # idle on /slots...
            p(server, "live_text_leases", lambda: 1)  # ...but its caller holds a lease
            p(server, "backroom_gpu_lock", lambda: Path(td) / "gpu.lock")
            p(server, "spawned_by_backroom", lambda: False)
            p(server, "kill", lambda pid: killed.append(pid))
            p(server.time, "sleep", lambda s: None)
            with self.assertRaises(RuntimeError):
                server.make_room(dict(common.DEFAULTS, quant="q8_0"), wait_idle_s=0.2)
            self.assertEqual(killed, [])

    def test_make_room_skips_the_lock_when_backroom_is_the_parent(self):
        with tempfile.TemporaryDirectory() as td:
            p, killed = Patch(self), []
            lock = Path(td) / "gpu.lock"
            p(server, "gpu_used_free_mib", lambda: (15000, 1000))
            p(server, "port_pids", lambda port: [4242] if not killed else [])
            p(server, "is_llama", lambda pid: True)
            p(server, "busy", lambda port: False)
            p(server, "live_text_leases", lambda: 0)
            p(server, "backroom_gpu_lock", lambda: lock)
            p(server, "spawned_by_backroom", lambda: True)
            p(server, "kill", lambda pid: killed.append(pid))
            p(server.time, "sleep", lambda s: None)
            with common.FileLock(lock):  # held by the Backroom parent
                server.make_room(dict(common.DEFAULTS, quant="q8_0"), wait_idle_s=0.6)
            self.assertEqual(killed, [4242])

    def test_make_room_gives_up_while_backroom_holds_its_gpu_lock(self):
        with tempfile.TemporaryDirectory() as td:
            p, killed = Patch(self), []
            lock = Path(td) / "gpu.lock"
            p(server, "gpu_used_free_mib", lambda: (15000, 1000))
            p(server, "port_pids", lambda port: [4242])
            p(server, "is_llama", lambda pid: True)
            p(server, "busy", lambda port: False)
            p(server, "live_text_leases", lambda: 0)
            p(server, "backroom_gpu_lock", lambda: lock)
            p(server, "spawned_by_backroom", lambda: False)
            p(server, "kill", lambda pid: killed.append(pid))
            with common.FileLock(lock):  # Backroom mid-swap
                with self.assertRaises(RuntimeError):
                    server.make_room(dict(common.DEFAULTS, quant="q8_0"), wait_idle_s=0.6)
            self.assertEqual(killed, [])


class DeclaredProfiles(unittest.TestCase):
    def test_configure_wires_only_the_declared_set_and_unwires_the_rest(self):
        with tempfile.TemporaryDirectory() as td:
            p, sets = Patch(self), []
            rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1", hermes_profiles=["creative"],
                       hermes_wiring="on")

            want = hermes.desired(rec)
            vis = {"creative": {"provider": "auto"}, "code": dict(want)}  # code was wired by an old install
            cfgs = []
            for n in vis:
                c = Path(td) / n / "config.yaml"
                c.parent.mkdir()
                c.write_text("x: 1\n", encoding="utf-8")
                cfgs.append((n, c))
            p(hermes, "HERMES_PRIOR_PATH", Path(td) / "prior.json")
            p(hermes, "profiles", lambda: cfgs)
            p(hermes, "read_vision", lambda c: dict(vis[c.parent.name]))

            def cs(c, key, value):
                vis[c.parent.name][key.rsplit(".", 1)[1]] = value
                sets.append(c.parent.name)
            p(hermes, "config_set", cs)
            hermes.configure(rec)
            self.assertTrue(hermes.is_wired(vis["creative"], rec))
            self.assertFalse(hermes.is_wired(vis["code"], rec))
            self.assertEqual(vis["code"]["provider"], "auto")  # Hermes default (no recorded prior)
            rep = {r["profile"]: r for r in hermes.wiring_report(rec)}
            self.assertTrue(rep["creative"]["declared"])
            self.assertFalse(rep["code"]["declared"])


class WiringOptIn(unittest.TestCase):
    """Lesson (2026-12-13): local vision must never be forced as Hermes `auxiliary.vision`.
    An explicit auxiliary backend hands the main model a text description instead of the
    pixels (agent/image_routing.py), so the default is the provider's own vision."""

    def test_missing_key_counts_as_off(self):
        self.assertEqual(hermes.wiring_mode(dict(common.DEFAULTS)), "off")  # a 0.7 record
        self.assertEqual(hermes.wiring_mode(dict(common.DEFAULTS, hermes_wiring="on")), "on")
        self.assertFalse(hermes.wiring_enabled(dict(common.DEFAULTS, hermes_wiring="off")))

    def test_configure_refuses_without_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            p = Patch(self)
            cfg = Path(td) / "a" / "config.yaml"
            cfg.parent.mkdir()
            cfg.write_text("x: 1\n", encoding="utf-8")
            p(hermes, "profiles", lambda: [("a", cfg)])
            p(hermes, "read_vision", lambda c: {"provider": "auto"})
            p(hermes, "config_set", lambda c, k, v: self.fail("wrote auxiliary.vision without opt-in"))
            with self.assertRaises(RuntimeError) as e:
                hermes.configure(dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1"))
            self.assertIn("opt-in", str(e.exception))

    def test_install_flag_matrix(self):
        import argparse
        from hvforge.cli import _wiring_choice
        ns = lambda **kw: argparse.Namespace(**kw)  # noqa: E731
        old, on = dict(common.DEFAULTS), dict(common.DEFAULTS, hermes_wiring="on")
        self.assertEqual(_wiring_choice(old, ns()), "off")  # upgrade from 0.7 stops forcing it
        self.assertEqual(_wiring_choice(on, ns()), "on")  # an earlier opt-in is kept
        self.assertEqual(_wiring_choice(old, ns(wire_hermes=True)), "on")
        self.assertEqual(_wiring_choice(on, ns(no_wire_hermes=True)), "off")
        self.assertEqual(_wiring_choice(old, ns(hermes_profiles="all")), "on")
        self.assertEqual(_wiring_choice(on, ns(wire_hermes=True, no_wire_hermes=True)), "on")

    def test_unwire_restores_and_turns_off(self):
        with tempfile.TemporaryDirectory() as td:
            p, sets = Patch(self), []
            cfg = Path(td) / "a" / "config.yaml"
            cfg.parent.mkdir()
            cfg.write_text("x: 1\n", encoding="utf-8")
            prior = Path(td) / "prior.json"
            prior.write_text(json.dumps({"a": {"provider": "openrouter"}}), encoding="utf-8")
            rec = dict(common.DEFAULTS, base_url="http://127.0.0.1:8080/v1", hermes_wiring="on")
            p(hermes, "HERMES_PRIOR_PATH", prior)
            p(hermes, "profiles", lambda: [("a", cfg)])
            p(hermes, "read_vision", lambda c: hermes.desired(rec))
            p(hermes, "config_set", lambda c, k, v: sets.append((k, v)))
            hermes.unwire(rec)
            self.assertEqual(rec["hermes_wiring"], "off")
            self.assertIn(("auxiliary.vision.provider", "openrouter"), sets)

    def test_skill_and_mcp_put_own_vision_first(self):
        skill = (common.ROOT / "skills" / "hermes-vision" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Read the image yourself first", skill)
        for word in ("uncensored", "START HERE", "instead of guessing"):
            self.assertNotIn(word, skill)
        from hvforge import mcp
        init = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        text = json.dumps(mcp.TOOLS) + (init or {}).get("result", {}).get("instructions", "")
        self.assertIn("read them yourself first", text)
        for word in ("uncensored", "START HERE", "described plainly"):
            self.assertNotIn(word, text)


    def test_aggregator_entry_is_not_missing_registration(self):
        """A client whose MCP goes through a toolbox aggregator (uabs-toolbox)
        reaches these tools; doctor must not tell the user to register twice."""
        agg = {"toolbox": {"command": r"C:\Users\x\.local\bin\uabs-toolbox.exe", "args": []},
               "context7": {"command": "npx", "args": ["-y", "@upstash/context7-mcp"]}}
        self.assertEqual(register._aggregator_names(agg), ["toolbox"])
        self.assertEqual(register._aggregator_names({"other": {"command": "x"}}), [])


class SkillOptIn(unittest.TestCase):
    """0.8.1: the routing skill is not installed into provider dirs by default
    (the Ultimate AI Starter Bundle parks any external copy), and a client
    already reached through a toolbox aggregator gets no duplicate direct
    MCP entry."""

    def test_skill_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as td, \
             unittest.mock.patch.object(register, "skill_roots", lambda: [Path(td)]), \
             unittest.mock.patch.dict(os.environ):
            os.environ.pop("HERMES_VISION_INSTALL_SKILL", None)
            out = register.register(apps={"skills"}, install_skill=False)
            self.assertFalse((Path(td) / "hermes-vision" / "SKILL.md").exists())
            self.assertTrue(any("not installed" in line for line in out))

    def test_skill_installed_when_named(self):
        with tempfile.TemporaryDirectory() as td, \
             unittest.mock.patch.object(register, "skill_roots", lambda: [Path(td)]), \
             unittest.mock.patch.dict(os.environ):
            os.environ.pop("HERMES_VISION_INSTALL_SKILL", None)
            register.register(apps={"skills"})  # naming 'skills' opts in
            body = (Path(td) / "hermes-vision" / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("{{PYTHON}}", (register.SKILL_SRC.read_text(encoding="utf-8")))  # source keeps placeholders
            self.assertNotIn("{{SCRIPT}}", body)  # installed copy is rendered

    def test_toml_aggregators_parsing(self):
        text = ('[mcp_servers.toolbox]\ncommand = "uabs-toolbox.exe"\n'
                '[mcp_servers.hermes-vision]\ncommand = "python"\n'
                '[mcp_servers.context7]\ncommand = "npx"\n')
        self.assertEqual(register._toml_aggregators(text), ["toolbox"])
        self.assertEqual(register._toml_aggregators("[mcp_servers.hermes-vision]\n"), [])

    def test_direct_entry_skipped_under_aggregator(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.toml"
            p.write_text('[mcp_servers.toolbox]\ncommand = "uabs-toolbox.exe"\n', encoding="utf-8")
            target = [{"app": "Codex", "path": p, "kind": "toml"}]
            with unittest.mock.patch.object(register, "_file_targets", lambda: target):
                out = register.register(apps={"codex"})
            after = p.read_text(encoding="utf-8")
            self.assertNotIn("mcp_servers.hermes-vision", after)
            self.assertTrue(any("aggregator" in line for line in out))

    def test_direct_entry_added_without_aggregator(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.toml"
            p.write_text('[mcp_servers.context7]\ncommand = "npx"\n', encoding="utf-8")
            target = [{"app": "Codex", "path": p, "kind": "toml"}]
            with unittest.mock.patch.object(register, "_file_targets", lambda: target):
                register.register(apps={"codex"})
            self.assertIn("mcp_servers.hermes-vision", p.read_text(encoding="utf-8"))

    def test_skill_report_is_descriptive_when_absent(self):
        with tempfile.TemporaryDirectory() as td, \
             unittest.mock.patch.object(register, "skill_roots", lambda: [Path(td)]), \
             unittest.mock.patch.object(Path, "home", lambda: Path(td)):
            state = register.registration_report()["skills"]
            self.assertTrue(state.startswith("none"), state)
            self.assertIn("bundle parks", state)


if __name__ == "__main__":
    unittest.main()

