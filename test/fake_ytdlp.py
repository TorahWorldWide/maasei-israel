"""A stand-in for yt-dlp: no network. The video id says how it behaves. FAKE_MODE=refuse|offline|broken changes all answers."""
import json, os, sys, time
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps([time.time(), a]) + "\n")
mode = os.environ.get("FAKE_MODE") or (open(os.environ["FAKE_LOG"] + ".mode").read().strip() if os.path.exists(os.environ["FAKE_LOG"] + ".mode") else "")
if "--version" in a:
    print("fake"); sys.exit()
def die(x):
    print("ERROR: [youtube] " + x, file=sys.stderr); sys.exit(1)
if mode == "refuse": die("abc: Sign in to confirm you’re not a bot. Use --cookies-from-browser")
if mode == "offline": die("Unable to download API page: Failed to resolve 'www.youtube.com' ([Errno 11001] getaddrinfo failed)")
if mode == "broken": die("abc: Failed to extract any player response")
AUTO = """WEBVTT
Kind: captions
Language: en

00:00:00.160 --> 00:00:02.389 align:start position:0%
 
hello<00:00:00.480><c> Lise</c><00:00:00.900><c> Meitner</c>

00:00:02.389 --> 00:00:02.399 align:start position:0%
hello Lise Meitner
 

00:00:02.399 --> 00:00:04.230 align:start position:0%
hello Lise Meitner
physics<00:00:03.000><c> &amp; war</c>

01:02:04.230 --> 01:02:06.000 align:start position:0%
physics &amp; war
the caf\u00e9 in Berlin

"""
HEB = "WEBVTT\n\n00:01.000 --> 00:03.000\nשלום לכולם\n\n00:03.000 --> 00:05.000\nהגענו לתל אביב\n\n"
if "--flat-playlist" in a:
    n = int(a[a.index("--playlist-end") + 1])
    if "nothing" in a[-1]: print(json.dumps({"entries": []})); sys.exit()
    rows = [{"id": f"vid{i:08d}", "title": f"T{i}", "channel": "C", "duration": 30 + 60 * i, "view_count": (i * 37) % 101, "timestamp": 1700000000 + i * 86400,
             "live_status": "is_live" if i == 1 else None} for i in range(n)]
    print(json.dumps({"entries": [{"id": "UCx", "entries": rows}] if "youtube.com/@" in a[-1] else rows})); sys.exit()
if "--load-info-json" in a:
    info = json.load(open(a[a.index("--load-info-json") + 1], encoding="utf-8"))
    if info["id"].startswith("sub429"): die("Unable to download video subtitles for 'en-orig': HTTP Error 429: Too Many Requests")
    if info["id"].startswith("nofile"): sys.exit()
    lang = a[a.index("--sub-langs") + 1].strip("^$").replace("\\", "")
    out = a[a.index("-o") + 1].replace("%(ext)s", lang + ".vtt")
    open(out, "w", encoding="utf-8").write(HEB if lang.startswith(("iw", "he")) else AUTO); sys.exit()
v = a[-1].split("v=")[1]
if v.startswith("priv"): die(v + ": Private video. Sign in if you've been granted access to this video")
if v.startswith("fail"): die(v + ": Unable to download webpage: The read operation timed out")
info = {"id": v, "title": "Title " + v, "channel": "Chan", "duration": 100, "view_count": 5, "upload_date": "20240102", "description": "d", "language": "en",
        "like_count": 3, "playable_in_embed": True, "subtitles": {}, "automatic_captions": {"en-orig": [{}], "en": [{}], "fr": [{}]}}
if v.startswith("limit"):
    info["automatic_captions"] = {}
    print("WARNING: [youtube] This content isn't available, try again later. The current session has been rate-limited by YouTube for up to an hour.", file=sys.stderr)
if v.startswith("age"):
    info["automatic_captions"] = {}
    print("WARNING: [youtube] Sign in to confirm your age. This video may be inappropriate for some users.", file=sys.stderr)
if v.startswith("blank") or mode == "blank":
    info.update(automatic_captions={}, duration=None, playable_in_embed=None)
    print("WARNING: No video formats found!", file=sys.stderr)
if v.startswith("part"): info.update(automatic_captions={}, playable_in_embed=None)
if v.startswith("none") or v == "vid00000003": info["automatic_captions"] = {}
if v.startswith("heb"): info.update(language="iw", automatic_captions={"iw-orig": [{}], "en": [{}]})
print(json.dumps(info))
