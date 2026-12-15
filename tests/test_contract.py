"""The agent contract in AGENTS.md, held true (no GPU, no network, no model load)."""
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

os.environ["HERMES_VISION_FILE_LOG"] = "0"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ENTRY = str(ROOT / "hermes_vision.py")
CEILING = 8 * 1024

from hvforge import accurate, cli, common, doctor, register, server  # noqa: E402


def run(*args, timeout=120, env=None):
    return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                          env={**os.environ, "HERMES_VISION_NO_AUTOSTART": "1", **(env or {})})


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Speed(unittest.TestCase):
    def test_health_down_is_fast(self):
        """Windows retries SYN on a refused loopback port (~2 s per urllib call);
        the socket pre-probe answers 'down' well inside a second."""
        port = free_port()
        t0 = time.time()
        self.assertEqual(server.health(port), "down")
        self.assertLess(time.time() - t0, 1.0)
        self.assertFalse(server.port_open(port))


class Surface(unittest.TestCase):
    def test_help_has_no_internal_leak(self):
        r = run("--help")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("SUPPRESS", r.stdout)
        self.assertNotIn("swap-back", r.stdout)
        self.assertIn("capabilities", r.stdout)

    def test_capabilities_bounded_and_complete(self):
        r = run("capabilities")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(len(r.stdout.encode("utf-8")), CEILING)
        doc = json.loads(r.stdout)
        names = {c["name"]: c for c in doc["commands"]}
        for cmd in ("doctor", "status", "start", "stop", "restart", "test", "cache", "describe", "identify",
                    "install-accurate", "register", "version", "capabilities"):
            self.assertTrue(names[cmd]["json"], cmd)
        self.assertNotIn("swap-back", names)
        self.assertEqual(set(doc["exit_codes"]), {"0", "1", "2", "130"})
        full = json.loads(run("capabilities", "--full").stdout)
        self.assertTrue(all("usage" in c for c in full["commands"]))
        self.assertNotIn("\n", r.stdout.strip())  # compact when piped

    def test_doctor_and_status_bounded(self):
        for args in (("doctor", "--json"), ("status", "--json")):
            r = run(*args, timeout=180)
            self.assertLess(len(r.stdout.encode("utf-8")), CEILING, args)
            json.loads(r.stdout)

    def test_usage_error_envelope(self):
        for argv, nxt in ((("start", "--bogus", "--json"), "start --help"),
                          (("doctor", "--deep", "x", "--json"), "doctor --help"),
                          (("install-accurate", "--quant", "q9", "--json"), "install-accurate --help"),
                          (("strat", "--json"), "start --help")):
            r = run(*argv)
            self.assertEqual(r.returncode, 2, argv)
            self.assertEqual(r.stderr, "", argv)
            doc = json.loads(r.stdout)
            self.assertEqual(doc["error"], "usage")
            self.assertFalse(doc["ok"])
            self.assertTrue(doc["fix"] and doc["message"])
            self.assertTrue(doc["next"].endswith(nxt), doc["next"])
        r = run("start", "--bogus")  # without --json: argparse's text on stderr
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage: hermes_vision.py", r.stderr)

    def test_json_outputs_parse(self):
        self.assertEqual(json.loads(run("version", "--json").stdout)["version"], cli.__version__)
        self.assertIn("entries", json.loads(run("cache", "--json").stdout))

    def test_help_and_version_start_nothing(self):
        for name in ("start", "stop", "restart", "test", "install-accurate"):
            r = run(name, "--help")
            self.assertEqual(r.returncode, 0)
            self.assertIn(f"usage: hermes_vision.py {name}", r.stdout)
            self.assertNotIn("[hermes-vision]", r.stdout + r.stderr)  # nothing logged = nothing ran

    def test_saucenao_key_never_prompts_without_a_console(self):
        r = run("saucenao-key", timeout=30)
        self.assertEqual(r.returncode, 2)
        self.assertIn("HERMES_VISION_SAUCENAO_KEY", r.stdout + r.stderr)


@unittest.skipUnless(os.name == "nt", "Windows launchers")
class Launchers(unittest.TestCase):
    """START-VISION.bat / STOP-VISION.bat are what the bundle's start-vision and
    stop-vision PATH commands run: they must forward arguments, answer --help
    and --version without loading anything, and never pause off a console."""

    def bat(self, folder: Path, name: str, *args, timeout=60):
        env = {**os.environ, "HERMES_VISION_PYTHON": sys.executable, "HERMES_VISION_NO_AUTOSTART": "1"}
        env.pop("HVF_NO_PAUSE", None)
        return subprocess.run(["cmd", "/d", "/c", str(folder / name), *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL, env=env, encoding="utf-8",
                              errors="replace")

    def test_help_and_version_on_the_real_bats(self):
        for name, sub in (("START-VISION.bat", "start"), ("STOP-VISION.bat", "stop")):
            for flag in ("--help", "/?"):
                r = self.bat(ROOT, name, flag)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn(f"usage: hermes_vision.py {sub}", r.stdout)
            r = self.bat(ROOT, name, "--version")
            self.assertEqual(r.returncode, 0)
            self.assertIn(f"Hermes-Vision-Forge {cli.__version__}", r.stdout)

    def test_full_cli_launcher(self):
        r = self.bat(ROOT, "HERMES-VISION.cmd", "version", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["version"], cli.__version__)
        r = self.bat(ROOT, "HERMES-VISION.cmd", "start", "--bogus", "--json")
        self.assertEqual(r.returncode, 2)

    def test_install_dry_run_as_documented(self):
        r = self.bat(ROOT, "INSTALL.bat", "--dry-run", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("dry run:", r.stdout)

    def test_forwarding_and_no_pause_off_console(self):
        """A stub hermes_vision.py beside copies of the bats records what it got;
        stdin is not a console, so the no-argument run must not pause."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for name in ("START-VISION.bat", "STOP-VISION.bat"):
                shutil.copy2(ROOT / name, d / name)
            (d / "hermes_vision.py").write_text(
                "import json, sys\nprint('ARGS=' + json.dumps(sys.argv[1:]))\nsys.exit(3 if '--fail' in sys.argv else 0)\n",
                encoding="utf-8")
            r = self.bat(d, "START-VISION.bat", timeout=20)  # would hang on `pause` if it paused
            self.assertIn('ARGS=["start"]', r.stdout)
            self.assertEqual(r.returncode, 0)
            r = self.bat(d, "START-VISION.bat", "--json", "a b", "--fail", timeout=20)
            self.assertIn('ARGS=["start", "--json", "a b", "--fail"]', r.stdout)
            self.assertEqual(r.returncode, 3)  # the exit code comes back
            r = self.bat(d, "STOP-VISION.bat", timeout=20)
            self.assertIn('ARGS=["stop"]', r.stdout)
            for name in ("START-VISION.bat", "STOP-VISION.bat"):
                # no blind second start after a real failure (`... start || py -3 ... start`)
                self.assertNotRegex((ROOT / name).read_text(encoding="utf-8"), r"hermes_vision\.py\"? (start|stop)[^\n]*\|\|")


class Doctor(unittest.TestCase):
    def test_missing_model_is_a_named_warning_and_the_record_forgets_it(self):
        spec = common.model_spec("qwen35-9b")
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            models.mkdir()
            rec_path = Path(td) / "install.json"
            stale = {spec.quants["q8_0"].name: [1, 2, "x"], spec.mmproj.name: [1, 2, "y"], "gone.gguf": [1, 2, "z"]}
            rec_path.write_text(json.dumps({"model": "qwen35-9b", "quant": "q8_0", "port": free_port(),
                                            "main_gguf": spec.quants["q8_0"].name, "mmproj": spec.mmproj.name,
                                            "verified": stale, "hermes_wiring": "off"}), encoding="utf-8")
            buf = io.StringIO()
            with mock.patch.object(doctor, "MODELS_DIR", models), mock.patch.object(common, "RECORD_PATH", rec_path), \
                    mock.patch.object(doctor, "registration_report", lambda: {}), redirect_stdout(buf):
                doctor.doctor(as_json=True)
            checks = {c["check"]: c for c in json.loads(buf.getvalue())["checks"]}
            self.assertEqual(checks["model files"]["level"], "warn")
            self.assertEqual(checks["model files"]["fix"], "python hermes_vision.py download")
            self.assertIn(spec.quants["q8_0"].name, checks["model files"]["detail"])
            self.assertEqual(checks["server"]["level"], "ok")  # idle is normal when wiring is off
            self.assertIn("starts on the first", checks["server"]["detail"])
            saved = json.loads(rec_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["verified"], {})  # no hash vouches for a file that is gone
            self.assertEqual(saved["main_gguf"], spec.quants["q8_0"].name)  # Backroom contract key stays

    def test_configured_paths(self):
        with mock.patch.dict(os.environ, {"HERMES_VISION_BACKROOM_ROOT": str(ROOT / "no-such-folder")}):
            self.assertTrue(any("HERMES_VISION_BACKROOM_ROOT" in m for m in doctor.configured_paths_missing()))
        with mock.patch.dict(os.environ, {"HERMES_VISION_BACKROOM_ROOT": str(ROOT)}):
            self.assertFalse(any("BACKROOM" in m for m in doctor.configured_paths_missing()))


class SkillDrift(unittest.TestCase):
    def test_content_hash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "agent" / "skills"
            dest = root / register.SKILL_NAME / "SKILL.md"
            dest.parent.mkdir(parents=True)
            dest.write_text(register.render_skill(), encoding="utf-8")  # platform line endings
            with mock.patch.object(register, "skill_roots", lambda: [root]):
                self.assertEqual(register.skill_drift(), {"agent": True})
                dest.write_text(register.render_skill() + "\nedited\n", encoding="utf-8")
                self.assertEqual(register.skill_drift(), {"agent": False})

    def test_toml_sub_table_is_not_a_second_aggregator(self):
        text = '[mcp_servers.toolbox]\ncommand = "t.exe"\n[mcp_servers.toolbox.env]\nA = "1"\n'
        self.assertEqual(register._toml_aggregators(text), ["toolbox"])


class AccurateRemove(unittest.TestCase):
    def test_remove_deletes_files_and_record_keys(self):
        spec = common.ACCURATE_MODELS[common.ACCURATE_MODEL]
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            models.mkdir()
            main_q = spec.quants["q4_k_m"].name
            (models / main_q).write_bytes(b"x" * 100)
            (models / spec.mmproj.name).write_bytes(b"y" * 10)
            (models / "keep-me.gguf").write_bytes(b"z")
            rec_path = Path(td) / "install.json"
            rec_path.write_text(json.dumps({"model": "qwen35-9b", "quant": "q8_0", "accurate_quant": "q4_k_m",
                                            "main_gguf": "main.gguf", "verified": {main_q: [100, 1, "a"],
                                                                                   "main.gguf": [1, 1, "b"]}}),
                                encoding="utf-8")
            with mock.patch.object(common, "MODELS_DIR", models), mock.patch.object(common, "RECORD_PATH", rec_path), \
                    mock.patch.object(accurate, "_stop_accurate", lambda rec: "not running"), \
                    mock.patch.object(accurate, "LAST_USE", Path(td) / "last-use"):
                r = accurate.remove()
            self.assertEqual(sorted(r["removed"]), sorted([main_q, spec.mmproj.name]))
            self.assertEqual(r["freed_bytes"], 110)
            self.assertTrue((models / "keep-me.gguf").exists())
            saved = json.loads(rec_path.read_text(encoding="utf-8"))
            self.assertIsNone(saved.get("accurate_quant"))
            self.assertEqual(saved["verified"], {"main.gguf": [1, 1, "b"]})
            self.assertEqual(saved["main_gguf"], "main.gguf")


class Docs(unittest.TestCase):
    def test_agent_files(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertLess(len(agents.encode("utf-8")), 6 * 1024)
        self.assertEqual((ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
        skill = register.SKILL_SRC.read_text(encoding="utf-8")
        self.assertNotIn("Exit codes", skill)  # the contract has one home
        for cmd in re.findall(r"`(?:python hermes_vision\.py |HERMES-VISION\.cmd )?([a-z][a-z-]+) --json`", agents):
            self.assertIn(cmd, cli._commands(cli.build_parser()), cmd)

    def test_release_archive_holds_every_named_file(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import build_release
        with tempfile.TemporaryDirectory() as td:
            try:
                z = build_release.build(Path(td), allow_dirty=True)
            except (OSError, subprocess.CalledProcessError) as e:
                self.skipTest(f"not a git checkout ({e})")
            with zipfile.ZipFile(z) as zf:
                names = {n.split("/", 1)[1] for n in zf.namelist()}
        maintainer = {"STATE.md", "PLAN.md", "QUALITY.md", "WORKSPACE_OWNERSHIP.md"}
        runtime = ("models/", ".runtime/", "logs/", "tests_out/", "dist/")
        texts = [ROOT / "AGENTS.md", ROOT / "README.md", register.SKILL_SRC, ROOT / "docs" / "RELEASE.md"]
        token = re.compile(r"[A-Za-z0-9_./-]+\.(?:py|md|bat|cmd|json|vbs|png|jpg)\b")
        for doc in texts:
            for ref in set(token.findall(doc.read_text(encoding="utf-8"))):
                ref = ref.lstrip("./")
                if ref in maintainer or ref.startswith(runtime) or not (ROOT / ref).is_file():
                    continue
                self.assertIn(ref, names, f"{doc.name} names {ref}, missing from the release archive")
        for must in ("hermes_vision.py", "hvforge/cli.py", "AGENTS.md", "CLAUDE.md", "HERMES-VISION.cmd",
                     "START-VISION.bat", "STOP-VISION.bat", "INSTALL.bat", "uabs-companion.json",
                     "skills/hermes-vision/SKILL.md", "LICENSE"):
            self.assertIn(must, names)
        self.assertFalse([n for n in names if n.startswith((".github/",) + runtime) or n in maintainer])


if __name__ == "__main__":
    unittest.main()
