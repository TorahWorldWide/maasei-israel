"""python test/test_ytt.py [-k part]   Runs the tool against fake_ytdlp.py. No network. About half a minute."""
import json, os, subprocess, sys, tempfile, time, unittest, warnings
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "ytt.py")


class T(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter("ignore", ResourceWarning)
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.d = self.t.name
        self.log = os.path.join(self.d, "log")
        self.env = dict(os.environ, YTT_HOME=os.path.join(self.d, "store"), YTT_EXE=os.path.join(HERE, "fake_ytdlp.py"), FAKE_LOG=self.log,
                        YTT_SPACING="0.05", YTT_PAUSE="0", YTT_SLEEP="0", PYTHONUTF8="0")

    def tearDown(self):
        self.t.cleanup()

    def cmd(self, *a, **env):
        p = subprocess.run([sys.executable, TOOL, *a], env={**self.env, **env}, capture_output=True, timeout=60)
        self.out = p.stdout.decode("utf-8")
        self.err = p.stderr.decode("utf-8")
        self.assertNotIn("Traceback", self.err)
        return p.returncode

    def calls(self):
        return [json.loads(x) for x in open(self.log)] if os.path.exists(self.log) else []

    def mode(self, m):
        open(self.log + ".mode", "w").write(m)

    def test_one_link_is_asked_once(self):
        self.assertEqual(self.cmd("get", "https://youtu.be/abcdefghijk?si=xx"), 0)
        self.assertIn("[00:00:00] hello Lise Meitner physics & war the café in Berlin", self.out)
        self.assertEqual(len(self.calls()), 2)
        for x in ("https://www.youtube.com/watch?list=PL1&v=abcdefghijk&t=3s", "abcdefghijk", "https://youtube.com/shorts/abcdefghijk"):
            self.assertEqual(self.cmd("get", x), 0)
        self.assertEqual(len(self.calls()), 2)

    def test_hebrew_and_dash_id(self):
        self.assertEqual(self.cmd("get", "heb00000001", "-ab_defghij"), 0)
        self.assertIn("2 of 2", self.out)
        self.assertEqual(self.cmd("find", "תל אביב"), 0)
        self.assertIn("&t=3s", self.out)
        self.assertEqual(self.cmd("find", "אביב", "Berlin"), 1)
        self.assertEqual(self.cmd("find", "cafe", "war the"), 0)      # accents, and a phrase across two lines
        self.assertEqual(self.cmd("find", "eitner"), 1)

    def test_no_captions_gone_and_age(self):
        self.assertEqual(self.cmd("get", "none0000001", "priv0000001", "age00000001"), 1)
        n = len(self.calls())
        self.assertIn("none ", self.out); self.assertEqual(self.out.count("| gone"), 2)
        self.cmd("get", "none0000001", "priv0000001", "age00000001")
        self.assertEqual(len(self.calls()), n)
        self.cmd("get", "none0000001", "--again")
        self.assertEqual(len(self.calls()), n + 1)

    def sql(self, q, *v):
        import sqlite3
        c = sqlite3.connect(os.path.join(self.env["YTT_HOME"], "transcripts.db"))
        out = c.execute(q, v).fetchall(); c.commit(); c.close()
        return out

    def test_failed_video_is_tried_three_times_an_hour_apart(self):
        for n in (1, 2, 3, 3):
            self.cmd("get", "fail0000001"); self.cmd("get", "fail0000001")
            self.assertEqual(len(self.calls()), n)
            self.sql("UPDATE videos SET at=at-3700")
        self.cmd("get", "nofile00001")
        self.assertIn("not received", self.out)

    def test_captions_held_back_without_a_word(self):
        self.assertEqual(self.cmd("get", "none0000001", "blank000001", "blank000002", "abcdefghijk", "blank000003", "blank000004"), 0)
        self.assertEqual(self.sql("SELECT count(*) FROM videos WHERE status='none'"), [(1,)])     # good answers between: no rest
        self.assertEqual(self.cmd("get", "blank000005", "abcdefghij2"), 4)                       # the third in a row
        self.assertIn("YouTube refused (no player details for 3 videos", self.out)
        self.assertEqual(self.sql("SELECT DISTINCT status,tries FROM videos WHERE id LIKE 'blank%'"), [("error", 0)])
        n = len(self.calls()); self.cmd("topic", "x"); self.assertEqual(len(self.calls()), n)
        self.rest_over()
        self.mode("blank"); self.assertEqual(self.cmd("topic", "x", "-n", "2"), 4)               # the search works, the first video is still held back
        self.assertEqual(len(self.calls()), n + 2)
        self.assertEqual(json.loads(self.sql("SELECT v FROM meta WHERE k='stop'")[0][0])["refusals"], 2)
        self.rest_over(); self.mode("")
        self.cmd("resume"); self.assertEqual(self.cmd("get", "abcdefghij2"), 0)
        self.assertEqual(self.sql("SELECT v FROM meta WHERE k='stop'"), [("{}",)])
        self.assertEqual(self.cmd("get", "part0000001"), 1); self.assertIn("only part", self.out)

    def rest_over(self):
        s = json.loads(self.sql("SELECT v FROM meta WHERE k='stop'")[0][0])
        self.sql("UPDATE meta SET v=? WHERE k='stop'", json.dumps({**s, "until": 0}))

    def test_daily_limit_and_early_return(self):
        self.assertEqual(self.cmd("get", "abcdefghij1", "abcdefghij2", "abcdefghij3", YTT_DAILY="2"), 4)
        self.assertIn("2 is the most", self.out); self.assertIn("2 of 3", self.out)
        self.sql("UPDATE videos SET at=at-90000")
        self.assertEqual(self.cmd("run", YTT_DAILY="2"), 0); self.assertEqual(self.sql("SELECT count(*) FROM videos WHERE status='ok'"), [(3,)])
        t = time.time()                                          # the next turn is a minute away: no waiting in front of the user
        self.assertEqual(self.cmd("get", "abcdefghij4", "abcdefghij5", YTT_SPACING="60", **{"YTT_DAILY": "9"}), 4)
        self.assertLess(time.time() - t, 5); self.assertIn("1 of 2", self.out)
        self.cmd("pause", "--until", "2099-01-01 10:00")          # ends the background run at its next look

    def test_five_failures_stop(self):
        self.cmd("get", *(f"fail{i:07d}" for i in range(9)))
        self.assertIn("in a row failed", self.out)
        self.assertEqual(len(self.calls()), 5)

    def test_topic(self):
        self.assertEqual(self.cmd("topic", "Lise", "Meitner", "-n", "4"), 0)
        self.assertIn("4 of 4", self.out)
        got = [x.split(" ")[0] for x in self.out.splitlines() if x.startswith("vid")]
        self.assertEqual(got, ["vid00000000", "vid00000002", "vid00000004", "vid00000005"])     # 1 is live, 3 has no captions
        n = len(self.calls())
        self.cmd("topic", "Lise Meitner", "-n", "4")
        self.assertEqual(len(self.calls()), n)
        self.cmd("topic", "Lise Meitner", "-n", "2", "--by", "views", "--min-minutes", "3")
        self.assertNotIn("vid00000002", self.out)
        self.cmd("list", "--by", "views", "--all", "-n", "3")
        self.assertIn("2023-", self.out)

    def test_channel_playlist_and_nothing(self):
        self.assertEqual(self.cmd("get", "https://www.youtube.com/@somebody", "-n", "2"), 0)
        self.assertTrue(self.calls()[0][1][-1].endswith("/@somebody/videos"))
        self.assertEqual(self.cmd("topic", "nothing"), 3)
        self.assertEqual(self.cmd("get", "https://example.com/x"), 2)

    def test_refusals_close_the_gate(self):
        for vid in ("sub42900001", "limit000001"):
            self.assertEqual(self.cmd("get", vid), 4)
            self.assertIn("YouTube refused", self.out)
            n = len(self.calls())
            self.cmd("get", "abcdefghijk"); self.cmd("topic", "x"); self.cmd("run"); self.assertEqual(self.cmd("resume"), 3)
            self.cmd("pause", "--until", "2020-01-01 10:00")
            self.assertEqual(self.cmd("get", "abcdefghijk"), 4)
            self.assertEqual(len(self.calls()), n)
            self.tearDown(); self.setUp()

    def test_refusal_rest_grows_and_ends(self):
        self.mode("refuse"); self.cmd("get", "abcdefghijk")
        import sqlite3
        def stop(until=None):
            c = sqlite3.connect(os.path.join(self.env["YTT_HOME"], "transcripts.db"))
            s = json.loads(c.execute("SELECT v FROM meta WHERE k='stop'").fetchone()[0])
            if until is not None:
                c.execute("UPDATE meta SET v=? WHERE k='stop'", (json.dumps({**s, "until": until}),)); c.commit()
            c.close(); return s
        self.assertAlmostEqual(stop(0)["until"] - time.time(), 24 * 3600, delta=60)
        self.cmd("get", "abcdefghijk")
        self.assertAlmostEqual(stop(0)["until"] - time.time(), 72 * 3600, delta=60)
        self.mode(""); self.assertEqual(self.cmd("get", "abcdefghijk"), 0)
        self.assertEqual(stop(), {})

    def test_offline_keeps_the_request(self):
        self.mode("offline"); self.assertEqual(self.cmd("get", "abcdefghijk"), 4)
        self.cmd("get", "abcdefghijk"); self.cmd("status"); self.assertEqual(self.out.count("Waiting:"), 1)
        self.mode(""); self.assertEqual(self.cmd("run"), 0)
        n = len(self.calls()); self.assertEqual(self.cmd("get", "abcdefghijk"), 0); self.assertEqual(len(self.calls()), n)

    def test_old_request_goes_on_after_the_next_one(self):
        self.cmd("pause", "--until", "2099-01-01 10:00"); self.cmd("get", "abcdefghijk"); self.cmd("resume")
        self.assertEqual(self.cmd("get", "abcdefghij2"), 0)
        for _ in range(60):
            time.sleep(.2); self.cmd("status")
            if "not running" in self.out and "Waiting" not in self.out: break
        self.assertIn("in the store: 2 ", self.out)

    def test_pause_then_run_waits(self):
        t = time.time() + 61
        self.cmd("pause", "--until", time.strftime("%Y-%m-%d %H:%M", time.localtime(t)))
        self.assertEqual(self.cmd("get", "abcdefghijk"), 4)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.cmd("resume"), 0)
        self.assertEqual(self.cmd("run"), 0)
        self.assertEqual(len(self.calls()), 2)

    def test_background_and_no_double_work(self):
        self.assertEqual(self.cmd("topic", "a", "-n", "12", "--wait", "0"), 4)
        self.assertIn("background", self.out)
        ps = [subprocess.Popen([sys.executable, TOOL, "topic", "a", "-n", "12"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(3)]
        for p in ps: p.wait(60)
        for _ in range(60):
            self.cmd("status")
            if "not running" in self.out: break
            time.sleep(.3)
        asked = [a[-1] for _, a in self.calls() if "--load-info-json" not in a and "--version" not in a]
        self.assertEqual(len(asked), len(set(asked)))
        self.assertEqual(self.cmd("topic", "a", "-n", "12"), 0); self.assertIn("12 of 12", self.out)

    def test_spacing_between_programs(self):
        env = {**self.env, "YTT_SPACING": "1"}
        ps = [subprocess.Popen([sys.executable, TOOL, "get", f"abcdefghij{i}"], env=env, stdout=subprocess.DEVNULL) for i in range(4)]
        for p in ps: self.assertEqual(p.wait(60), 0)
        t = [x for x, a in self.calls() if "--load-info-json" not in a]
        self.assertEqual(len(t), 4)
        self.assertTrue(all(b - a > .9 for a, b in zip(t, t[1:])), t)

    def test_import(self):
        k = os.path.join(self.d, "keep"); r = os.path.join(self.d, "res", "wide-A"); os.makedirs(k); os.makedirs(r)
        def put(p, x): open(p, "w", encoding="utf-8").write(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))
        put(k + "/kept0000001.json", {"id": "kept0000001", "title": "K", "channel": "C", "captions": "automatic", "language": "en-orig", "lines": [["00:00:01", "salt &amp; sea"]]})
        put(k + "/half0000001.json", '{"id": "half00')
        put(r + "/p.json", {"slug": "p", "list": [{"id": "seen0000001", "title": "S", "views": 9}], "videos": [
            {"id": "kept0000001", "title": "K", "view_count": 77, "date": "20200101", "captions": "automatic", "caption_lines": 1},
            {"id": "none0000009", "captions": "none", "embeddable": True, "view_count": 1}, {"id": "held0000009", "captions": "none", "embeddable": None, "view_count": 2}, {"id": "err00000001", "error": "timeout"}]})
        self.assertEqual(self.cmd("import", k, os.path.join(self.d, "res")), 0)
        self.assertIn("1 transcripts taken in", self.out); self.assertIn("1 files could not be read", self.out)
        self.cmd("import", os.path.join(self.d, "res"), k); self.assertIn("0 transcripts taken in, 1 were already here", self.out)
        self.assertEqual(self.cmd("get", "kept0000001"), 0)
        self.assertIn("77 views", self.out); self.assertIn("salt & sea", self.out); self.assertIn("2020-01-01", self.out)
        self.cmd("get", "none0000009"); self.assertEqual([a for _, a in self.calls() if "--version" not in a], [])
        self.assertEqual(self.sql("SELECT status FROM videos WHERE id='held0000009'"), [("seen",)])
        out = os.path.join(self.d, "o"); self.cmd("get", "kept0000001", "--json", "--out", out)
        d = json.load(open(out + "/kept0000001.json", encoding="utf-8"))
        self.assertEqual((d["captions"], d["lines"]), ("automatic", [["00:00:01", "salt & sea"]]))

    def test_long_transcript_goes_to_a_file(self):
        k = os.path.join(self.d, "keep"); os.makedirs(k)
        with open(k + "/long0000001.json", "w", encoding="utf-8") as f:
            json.dump({"id": "long0000001", "title": "L", "lines": [[f"00:{i // 60:02d}:{i % 60:02d}", f"word{i} " * 10] for i in range(3000)]}, f)
        self.cmd("import", k); self.cmd("get", "long0000001")
        self.assertLess(len(self.out), 3000)
        self.assertIn("word2999", open(self.out.strip().split(" is in ")[1], encoding="utf-8").read())
        self.cmd("get", "long0000001", "--print"); self.assertIn("word2999", self.out)

    def test_file_of_links_and_json_out(self):
        p = os.path.join(self.d, "l.txt"); open(p, "w", encoding="utf-8-sig").write("https://youtu.be/abcdefghijk\n# no\n\nabcdefghij2 second\n")
        self.assertEqual(self.cmd("get", "--file", p, "--json"), 0)
        self.assertEqual([json.loads(x)["id"] for x in self.out.splitlines()], ["abcdefghijk", "abcdefghij2"])


if __name__ == "__main__":
    unittest.main()
