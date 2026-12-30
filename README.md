# YouTube transcript tool

One file, `ytt.py`, for one person's own computer. Give it a link or a topic; it keeps every transcript in a store and never downloads one twice.
It needs Python 3.10 or newer and yt-dlp (one program file) in the store folder. Nothing else is installed.

- How to use it: `skill/SKILL.md`, or `python ytt.py -h`.
- The store: `youtube-transcripts-store` in the home folder. One file, `transcripts.db` (SQLite). Copy that file for a backup.
- Tests, with a stand-in for yt-dlp and no network: `python test/test_ytt.py`.
- It is an unofficial way to read captions. YouTube's own interface gives captions only to those who may edit the video, and its terms
  don't allow automated downloads without permission. So it is slow on purpose, uses no sign-in, and rests for 12 hours or more after a refusal.
- This branch holds only the tool. No transcripts belong here. `vercel.json` keeps the branch from being built as a site.
