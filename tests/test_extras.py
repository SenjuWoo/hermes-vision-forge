"""Reverse-search parsers, tagger merge and accurate-model plumbing (offline)."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("HERMES_VISION_FILE_LOG", "0")

from hvforge import common, server, tagger, vision, websearch  # noqa: E402

IQDB_PAGE = """<div><table><tr><th>Your image</th></tr></table></div>
<div><table><tr><th>Best match</th></tr><tr><td class='image'><a href="//danbooru.donmai.us/posts/8079477">
<img src='/x.jpg' alt="Rating: e Score: 2 Tags: 1girl hatsune_miku nude" title="t"></a></td></tr>
<tr><td><img alt="icon" src="/icon/danbooru.ico" class="service-icon">Danbooru <span class="el">
<a href="//gelbooru.com/index.php?page=post&s=list&md5=abc">Gelbooru</a></span></td></tr>
<tr><td>627&times;1075 [Explicit]</td></tr><tr><td>96% similarity</td></tr></table></div>
<div><table><tr><th>Possible match</th></tr><tr><td class='image'><a href="//yande.re/post/show/1">
<img alt="Rating: s" src='/y.jpg'></a></td></tr><tr><td>yande.re</td></tr><tr><td>500&times;500</td></tr>
<tr><td>61% similarity</td></tr></table></div>"""


class Parsers(unittest.TestCase):
    def test_iqdb(self):
        r = websearch.parse_iqdb(IQDB_PAGE)
        self.assertEqual(len(r["results"]), 2)
        best = r["results"][0]
        self.assertEqual(best["url"], "https://danbooru.donmai.us/posts/8079477")
        self.assertEqual(best["similarity"], 96.0)
        self.assertEqual(best["rating"], "explicit")
        self.assertIn("hatsune_miku", best["tags"])
        self.assertEqual(best["more_urls"], ["https://gelbooru.com/index.php?page=post&s=list&md5=abc"])

    def test_saucenao(self):
        doc = {"header": {"short_remaining": 3, "long_remaining": 99},
               "results": [{"header": {"similarity": "93.1", "index_name": "Index #5: Pixiv Images - 1.jpg"},
                            "data": {"ext_urls": ["https://www.pixiv.net/artworks/1"], "title": "t",
                                     "member_name": "artist", "pixiv_id": 1}},
                           {"header": {"similarity": "91", "index_name": "Index #9: Danbooru - x"},
                            "data": {"ext_urls": ["https://danbooru.donmai.us/post/show/2"], "creator": ["a", "b"],
                                     "characters": "hatsune miku", "material": "vocaloid",
                                     "source": "https://twitter.com/x/status/3"}},
                           {"header": {"similarity": "20"}, "data": {}}]}
        r = websearch.parse_saucenao(doc)
        self.assertEqual([x["similarity"] for x in r["results"]], [93.1, 91.0])
        self.assertEqual(r["results"][0]["artist"], "artist")
        self.assertEqual(r["results"][0]["site"], "Pixiv Images")
        self.assertEqual(r["results"][1]["artist"], "a, b")
        self.assertEqual(r["results"][1]["characters"], "hatsune miku")
        self.assertIn("quota", r["note"])

    def test_tracemoe(self):
        doc = {"result": [{"anilist": {"id": 21, "title": {"romaji": "One Piece", "english": None, "native": "x"},
                                       "isAdult": False}, "episode": 5, "from": 3725.2, "at": 3726.0,
                           "similarity": 0.97},
                          {"anilist": 1, "similarity": 0.5}]}
        r = websearch.parse_tracemoe(doc)
        self.assertEqual(len(r["results"]), 1)
        self.assertEqual(r["results"][0]["title"], "One Piece")
        self.assertEqual(r["results"][0]["at"], "1:02:06")
        self.assertEqual(r["results"][0]["url"], "https://anilist.co/anime/21")
        self.assertIn("no anime frame", websearch.parse_tracemoe({"result": []})["note"])

    def test_yandex(self):
        import html
        import json
        state = {"initialState": {"cbirSites": {"sites": [
            {"title": "Weizhi Danbooru", "url": "https://danbooru.donmai.us/posts?tags=weizhi&utm_source=y",
             "domain": "danbooru.donmai.us", "description": "d", "originalImage": {"width": 627, "height": 1075}},
            {"title": "dup", "url": "https://danbooru.donmai.us/posts?tags=weizhi&utm_medium=z", "domain": "x"}]}}}
        page = f'<div data-state="{html.escape(json.dumps(state))}"></div>'
        r = websearch.parse_yandex(page)
        self.assertEqual(len(r["results"]), 1)
        self.assertEqual(r["results"][0]["url"], "https://danbooru.donmai.us/posts?tags=weizhi")
        self.assertEqual(r["results"][0]["size"], "627x1075")

    def test_ehentai(self):
        page = ('<table class="itg"><tr><td><div class="cn ct2">Doujinshi</div></td><td>2024-01-02 03:04</td>'
                '<td><a href="https://e-hentai.org/g/123/abcdef0123/"><div class="glink">[Artist] Title</div>'
                '</a></td><td><div>24 pages</div></td></tr></table>Similarity Scan was disabled')
        r = websearch.parse_ehentai(page)
        self.assertEqual(r["results"][0]["title"], "[Artist] Title")
        self.assertEqual(r["results"][0]["category"], "Doujinshi")
        self.assertEqual(r["results"][0]["pages"], "24")
        self.assertIn("exact-file", r["note"])

    def test_ascii2d_items(self):
        items = [{"links": [], "site": "", "external": "", "info": "query"},
                 {"links": [["miku x cinnamoroll", "https://www.pixiv.net/artworks/116754148"],
                            ["weizhi", "https://www.pixiv.net/users/3556445"]], "site": "pixiv",
                  "external": "", "info": "627x1075 JPEG"}]
        r = websearch.parse_ascii2d_items(items)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["artist"], "weizhi")
        self.assertEqual(r[0]["url"], "https://www.pixiv.net/artworks/116754148")

    def test_engines(self):
        self.assertEqual(websearch.parse_engines(None), list(websearch.DEFAULT_ENGINES))
        self.assertEqual(websearch.parse_engines("trace, sauce,iqdb,iqdb"), ["tracemoe", "saucenao", "iqdb"])
        self.assertEqual(websearch.parse_engines("all"), list(websearch.ENGINES))
        with self.assertRaises(ValueError):
            websearch.parse_engines("bing")

    def test_saucenao_without_key_is_skipped(self):
        old_env, old_path = os.environ.pop("HERMES_VISION_SAUCENAO_KEY", None), websearch.KEYS_PATH
        websearch.KEYS_PATH = Path(os.devnull + "-missing")
        try:
            self.assertIn("skipped", websearch.search_saucenao(b"x", "image/jpeg"))
        finally:
            websearch.KEYS_PATH = old_path
            if old_env is not None:
                os.environ["HERMES_VISION_SAUCENAO_KEY"] = old_env

    def test_key_store_roundtrip_not_cleartext(self):
        import tempfile
        old_env, old_path = os.environ.pop("HERMES_VISION_SAUCENAO_KEY", None), websearch.KEYS_PATH
        with tempfile.TemporaryDirectory() as d:
            websearch.KEYS_PATH = Path(d) / "keys.json"
            try:
                websearch.set_saucenao_key("abc123def456")
                self.assertEqual(websearch.saucenao_key(), "abc123def456")
                if os.name == "nt":
                    self.assertNotIn(b"abc123def456", websearch.KEYS_PATH.read_bytes())
                websearch.set_saucenao_key("")
                self.assertEqual(websearch.saucenao_key(), "")
            finally:
                websearch.KEYS_PATH = old_path
                if old_env is not None:
                    os.environ["HERMES_VISION_SAUCENAO_KEY"] = old_env

    def test_format_marks_errors_and_skips(self):
        out = {"image": "a.png", "seconds": 1.0,
               "engines": {"iqdb": {"error": "HTTP 503"}, "saucenao": {"skipped": "no key"},
                           "tracemoe": {"results": [], "note": "n"}}}
        text = websearch.format_search(out)
        self.assertIn("iqdb: error (HTTP 503)", text)
        self.assertIn("saucenao: skipped (no key)", text)
        self.assertIn("tracemoe: no match (n)", text)
        brief = websearch.format_search(out, brief=True)
        self.assertIn("No confident match", brief)
        self.assertIn("saucenao: skipped", brief)

    def test_best_matches(self):
        out = {"engines": {
            "iqdb": {"results": [{"url": "https://danbooru.donmai.us/posts/1", "similarity": 96.0, "site": "Danbooru"},
                                 {"url": "https://x/2", "similarity": 60.0}]},
            "saucenao": {"results": [{"url": "https://pixiv.net/artworks/9", "similarity": 75.0, "artist": "weizhi"}]},
            "ascii2d": {"results": [{"url": "https://pixiv.net/artworks/9b", "artist": "weizhi"},
                                    {"url": "https://x/3", "artist": "nobody"}]},
            "tracemoe": {"results": [{"url": "https://anilist.co/anime/1", "similarity": 86.0}]},
            "yandex": {"results": [{"url": "https://y/1"}]}}}
        b = websearch.best_matches(out)
        self.assertEqual([x["url"] for x in b], ["https://danbooru.donmai.us/posts/1", "https://anilist.co/anime/1",
                                                 "https://pixiv.net/artworks/9", "https://pixiv.net/artworks/9b"])
        self.assertEqual([x["confidence"] for x in b], ["high", "medium", "medium", "medium"])


class CacheAndApi(unittest.TestCase):
    def setUp(self):
        import tempfile
        from hvforge import cache
        self.td = tempfile.TemporaryDirectory()
        self.old = cache.CACHE_DIR
        cache.CACHE_DIR = Path(self.td.name)
        os.environ.pop("HERMES_VISION_NO_CACHE", None)

    def tearDown(self):
        from hvforge import cache
        cache.CACHE_DIR = self.old
        self.td.cleanup()

    def test_cache_roundtrip_ttl(self):
        from hvforge import cache
        d = cache.image_digest("data:image/png;base64,AAAA")
        self.assertIsNone(cache.get("tags", d, {"m": 1}))
        cache.put("tags", d, {"m": 1}, {"x": 1})
        self.assertEqual(cache.get("tags", d, {"m": 1}), {"x": 1, "cached": True})
        self.assertIsNone(cache.get("tags", d, {"m": 2}))
        cache.put("search", d, {}, {"y": 1})
        f = next(Path(self.td.name, "search").glob("*.json"))
        import json
        doc = json.loads(f.read_text(encoding="utf-8"))
        doc["_t"] -= 4 * 86400
        f.write_text(json.dumps(doc), encoding="utf-8")
        self.assertIsNone(cache.get("search", d, {}))
        self.assertEqual(cache.clear(), 2)

    def test_batch_resume_and_sidecar(self):
        import json
        import tempfile
        from unittest import mock
        from hvforge import api
        with tempfile.TemporaryDirectory() as d:
            for n in ("a.png", "b.jpg", "c.webp", "notes.txt"):
                Path(d, n).write_bytes(b"x")
            fake_tags = lambda imgs, fresh=False: {"results": [{"rating": "general", "characters": [{"name": "miku"}],
                                                                "tags": [{"name": "1girl"}, {"name": "aqua_hair"}]}]}
            fake_desc = lambda imgs, mode, ground_tags=False, fresh=False: {"answer": f"cap of {Path(imgs[0]).name}"}
            with mock.patch.object(api, "tags", fake_tags), mock.patch.object(api, "describe", fake_desc):
                r1 = api.batch(d, limit=2, sidecar="both", trigger="tw")
                self.assertEqual((r1["processed"], r1["remaining"], r1["total"]), (2, 1, 3))
                r2 = api.batch(d, limit=2, sidecar="both", trigger="tw")
                self.assertEqual((r2["processed"], r2["remaining"]), (1, 0))
                self.assertIn("folder complete", r2["text"])
            rows = [json.loads(x) for x in Path(d, "hermes-vision.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(sorted(r["file"] for r in rows), ["a.png", "b.jpg", "c.webp"])
            self.assertEqual(Path(d, "a.txt").read_text(encoding="utf-8"), "tw\nmiku, 1girl, aqua hair\ncap of a.png")

    def test_plan_routes_requests(self):
        from hvforge import cli
        for request, command in (("who is this character", "identify"), ("find the artist and source", "search"),
                                 ("booru tags please", "tags"), ("caption every image in a folder", "batch"),
                                 ("describe this image", "describe"), ("caption this picture", "describe"),
                                 ("tag this image", "tags"), ("what tags does this have", "tags"),
                                 ("find the source of this picture", "search")):
            self.assertIn(f" {command} ", cli.plan(request)["next"], request)
        self.assertEqual(cli.plan("zzz")["routes"], [])

    def test_batch_retries_failed_images(self):
        import json
        import tempfile
        from unittest import mock
        from hvforge import api
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.png").write_bytes(b"x")
            good = {"results": [{"rating": "general", "characters": [], "tags": [{"name": "1girl"}]}]}
            with mock.patch.object(api, "tags", mock.Mock(side_effect=RuntimeError("GPU busy"))):
                r1 = api.batch(d, ops="tags")
            self.assertEqual((r1["ok"], len(r1["errors"])), (0, 1))
            with mock.patch.object(api, "tags", lambda imgs, fresh=False: good):
                r2 = api.batch(d, ops="tags")
                r3 = api.batch(d, ops="tags")
            self.assertEqual((r2["processed"], r2["ok"], r2["retried"], r2["already_done"]), (1, 1, 1, 0))
            self.assertEqual((r3["processed"], r3["already_done"]), (0, 1))
            rows = [json.loads(x) for x in Path(d, "hermes-vision.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([("error" in r, r["tags"]) for r in rows], [(False, ["1girl"])])

    def test_batch_limit_and_line_separators(self):
        import tempfile
        from unittest import mock
        from hvforge import api
        with tempfile.TemporaryDirectory() as d:
            for n in ("a.png", "b.png"):
                Path(d, n).write_bytes(b"x")

            def fake(imgs, fresh=False):
                if imgs[0].endswith("a.png"):
                    raise RuntimeError("broken")
                return {"results": [{"rating": "general", "characters": [], "tags": [{"name": "x\u2028y"}]}]}
            with mock.patch.object(api, "tags", fake):
                first = api.batch(d, ops="tags", limit=1)
                second = api.batch(d, ops="tags", limit=1)
                before = Path(d, "hermes-vision.jsonl").read_bytes().split(b"\n")[1]
                third = api.batch(d, ops="tags", limit=1)
            self.assertEqual((first["ok"], second["ok"], third["retried"]), (0, 1, 1))
            self.assertIn("1 retried", third["text"])
            self.assertEqual(Path(d, "hermes-vision.jsonl").read_bytes().split(b"\n")[0], before)

    def test_mcp_legacy_and_format(self):
        from unittest import mock
        from hvforge import mcp
        fake = {"text": "short", "answer": "long", "images": ["a"]}
        with mock.patch("hvforge.api.describe", lambda *a, **k: fake):
            r = mcp.call_tool("vision_describe", {"image": "a", "format": "json"})
            self.assertEqual(r["structuredContent"], {"answer": "long", "images": ["a"]})
            r = mcp.call_tool("vision_describe", {"image": "a"})
            self.assertEqual(r["content"][0]["text"], "short")
            self.assertNotIn("structuredContent", r)
        resp = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "vision_server", "arguments": {"action": "bogus"}}})
        self.assertTrue(resp["result"]["isError"])
        self.assertIn("vision_lens", mcp.LEGACY)

    def test_identify_format(self):
        from hvforge import api
        o = {"image": "x/miku.png", "seconds": 3.2, "characters": [{"name": "hatsune_miku", "score": 0.99}],
             "rating": "general", "best": [{"confidence": "high", "engine": "iqdb", "similarity": 96.0,
                                            "url": "https://d/1", "title": "t"}],
             "description": "a girl", "tags": ["1girl"], "errors": {"search": "timeout"}}
        t = api.format_identify(o)
        for want in ("IDENTIFY miku.png", "CHARACTERS: hatsune_miku (0.99)", "[high, iqdb 96%] title: t https://d/1",
                     "DESCRIPTION: a girl", "TAGS: 1girl", "[search unavailable: timeout]"):
            self.assertIn(want, t)


class PromptStrength(unittest.TestCase):
    """Guard against sneaky watering-down of the local prompts (v0.4.2 repair)."""
    def test_prompts_stay_direct(self):
        self.assertIn("without softening", vision.MODES["describe"])
        self.assertIn("Plain, explicit wording", vision.MODES["caption"])
        self.assertIn("euphemistically or skipped", vision.VERIFY_PROMPT)
        self.assertIn("Do not refuse, soften, omit or euphemise", vision.FRANK_SYSTEM)
        smoke_src = (Path(__file__).resolve().parent.parent / "hvforge" / "smoke.py").read_text(encoding="utf-8")
        self.assertIn("no fade to black", smoke_src)


class TaggerMerge(unittest.TestCase):
    def test_merge(self):
        raw = {"wd": [["explicit", 9, 0.99], ["general", 9, 0.01], ["silvervale", 4, 0.98], ["miku", 4, 0.2],
                      ["1girl", 0, 0.99], ["nude", 0, 0.30], ["wd_only", 0, 0.6]],
               "kagami": [["1girl", 0, 0.97], ["nude", 0, 0.70], ["kg_only", 0, 0.5], ["weak", 0, 0.3]]}
        m = tagger.merge(raw, {"1girl", "nude", "wd_only", "weak"}, {"1girl", "nude", "kg_only", "weak"})
        self.assertEqual(m["rating"], "explicit")
        self.assertEqual([c["name"] for c in m["characters"]], ["silvervale"])
        names = [t["name"] for t in m["tags"]]
        self.assertEqual(names[0], "1girl")
        self.assertIn("nude", names)      # mean 0.50 >= 0.45
        self.assertIn("wd_only", names)   # only WD knows it: its own score counts
        self.assertIn("kg_only", names)
        self.assertNotIn("weak", names)   # 0.15 mean: WD knows it and scored 0

    def test_thresholds(self):
        raw = {"wd": [["a", 0, 0.5], ["c", 4, 0.45]], "kagami": [["a", 0, 0.5]]}
        m = tagger.merge(raw, {"a"}, {"a"}, {"general": 0.6, "character": 0.4})
        self.assertEqual(m["tags"], [])
        self.assertEqual(m["characters"][0]["name"], "c")


class Accurate(unittest.TestCase):
    def test_record_view(self):
        rec = common.load_record()
        rec.update({"accurate_quant": "iq3_m", "port": 8080, "main_gguf": "main.gguf"})
        a = common.accurate_record(rec)
        self.assertEqual(a["role"], "accurate")
        self.assertEqual(a["port"], 8082)
        self.assertEqual(a["main_gguf"], "UNSEEN_Gemma_4_26B_NSFW_IQ3_M.gguf")
        self.assertEqual(common.model_spec(a).key, "gemma4-26b")
        self.assertEqual(server.state_path(a), common.ACCURATE_STATE_PATH)
        self.assertEqual(server.state_path(rec), common.SERVER_STATE_PATH)
        args = server.build_server_args("x", a, Path("m"), Path("p"))
        self.assertIn("--reasoning-budget", args)
        self.assertEqual(args[args.index("--port") + 1], "8082")
        self.assertEqual(args[args.index("--image-max-tokens") + 1], "1120")
        with self.assertRaises(AssertionError):
            common.save_record(a)  # never written over the install record

    def test_not_installed(self):
        rec = common.load_record()
        rec["accurate_quant"] = None
        with self.assertRaises(RuntimeError):
            common.accurate_record(rec)

    def test_quant_pick(self):
        self.assertEqual(common.pick_accurate_quant(16376), "q4_k_m")
        self.assertEqual(common.pick_accurate_quant(12288), "iq3_m")


if __name__ == "__main__":
    unittest.main()
