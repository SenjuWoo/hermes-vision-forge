"""Integration: configure -> restore round trip through the REAL `hermes` CLI.

Uses two throwaway profiles made with `hermes profile create` in the real Hermes
home (a temp HERMES_HOME makes Hermes bootstrap a whole runtime and time out),
narrows wiring to them with HERMES_VISION_PROFILES, and removes them with
`hermes profile delete -y`. The user's own profiles are never touched.
Opt-in, ~1-2 min: HVF_HERMES_IT=1.
"""
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

os.environ["HERMES_VISION_FILE_LOG"] = "0"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hvforge import common, hermes  # noqa: E402

VISION = """
auxiliary:
  vision:
    provider: {provider}
    model: 'google/gemini-flash'
    base_url: ''
    api_key: ''
    timeout: 90
"""


def _hermes(*args: str, timeout: int = 180):
    return common.run([hermes.hermes_exe(), *args], timeout=timeout)


@unittest.skipUnless(os.environ.get("HVF_HERMES_IT") == "1" and shutil.which("hermes"),
                     "set HVF_HERMES_IT=1 (needs hermes)")
class HermesRoundTrip(unittest.TestCase):
    def setUp(self):
        tag = uuid.uuid4().hex[:6]
        self.names = [f"zz-hvf-it-{tag}-a", f"zz-hvf-it-{tag}-b"]
        self.td = tempfile.TemporaryDirectory()
        self.orig_prior = hermes.HERMES_PRIOR_PATH
        hermes.HERMES_PRIOR_PATH = Path(self.td.name) / "prior.json"
        os.environ["HERMES_VISION_PROFILES"] = ",".join(self.names)
        for n, provider in zip(self.names, ("openrouter", "auto")):
            r = _hermes("profile", "create", n, "--no-alias", "--no-credentials", "--no-skills")
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-400:])
            cfg = hermes.hermes_root() / "profiles" / n / "config.yaml"
            text = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
            # replace any vision block the template wrote with a known starting point
            cfg.write_text(text.split("\nauxiliary:")[0].rstrip() + "\n" + VISION.format(provider=provider),
                           encoding="utf-8")

    def tearDown(self):
        for n in self.names:
            _hermes("profile", "delete", "-y", n)
        hermes.HERMES_PRIOR_PATH = self.orig_prior
        os.environ.pop("HERMES_VISION_PROFILES", None)
        self.td.cleanup()

    def test_configure_restore(self):
        rec = dict(common.DEFAULTS, hermes_wiring="on")  # opt-in (0.8.0)
        rec["base_url"] = common.base_url(rec)
        found = hermes.profiles()
        self.assertEqual(sorted(n for n, _ in found), sorted(self.names))
        before = {n: hermes.read_vision(c) for n, c in found}

        res = hermes.configure(rec)
        self.assertTrue(all(r["ok"] for r in res), res)
        for n, c in hermes.profiles():
            self.assertTrue(hermes.is_wired(hermes.read_vision(c), rec), n)
        self.assertTrue(hermes.HERMES_PRIOR_PATH.exists())

        # idempotent: a second run changes nothing and keeps the first prior
        self.assertTrue(all(not r["changed"] for r in hermes.configure(rec)))

        hermes.restore(rec)
        for n, c in hermes.profiles():
            after = hermes.read_vision(c)
            for k in ("provider", "model", "base_url", "timeout"):
                self.assertEqual(str(after.get(k, "")), str(before[n].get(k, "")), f"{n}.{k}")
            self.assertFalse(hermes.is_wired(after, rec), n)
            self.assertLessEqual(len(list(c.parent.glob("config.yaml.bak-hermesvision-*"))), 2)
        self.assertFalse(hermes.HERMES_PRIOR_PATH.exists())


if __name__ == "__main__":
    unittest.main()
