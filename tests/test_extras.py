"""Reverse-search parsers, tagger merge and accurate-model plumbing (offline)."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("HERMES_VISION_FILE_LOG", "0")

from hvforge import common, server, tagger, websearch  # noqa: E402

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
        self.assertIn("error: HTTP 503", text)
        self.assertIn("skipped: no key", text)
        self.assertIn("no match (n)", text)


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
