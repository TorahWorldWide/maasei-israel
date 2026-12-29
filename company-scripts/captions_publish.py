"""Maasei Israel: puts the captions job's finished results on their branch while the job keeps running.
Runs from a second folder (a git worktree) and only reads the job's own folder (--live).
Why: the running job holds its queue file open, so on Windows its own "git pull" stops half way and its push fails.

Each round: takes the branch as it is on GitHub, adds every result file that the job has committed or written, and
pushes. Files in video-captions/ only. It never deletes a result, never forces, and pushes only to the captions branch.
Standard library only. Asks YouTube nothing.
"""
import argparse, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRANCH, RESULTS = "video-captions-2026-12-28", "video-captions"
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")      # never waits for a sign-in window


def git(*args):
    p = subprocess.run(["git", "-c", "gc.auto=0", *args], cwd=HERE, env=ENV, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return p.returncode, (p.stdout + p.stderr).strip()


def whole(path):
    """False for a file that is still being written."""
    if not path.endswith(".json"):
        return path.endswith((".md", ".txt"))
    try:
        with open(path, encoding="utf-8") as f:
            json.load(f)
        return True
    except (OSError, ValueError):
        return False


def one_round(live, dry):
    code, text = git("fetch", "origin", BRANCH)
    if code:
        return "fetch failed: " + text[-200:]
    code, text = git("checkout", "--force", "--detach", "FETCH_HEAD")     # this second folder only
    if code:
        return "checkout failed: " + text[-200:]
    # results that the job committed on this computer, oldest first, so a file that was lost later comes back
    code, text = git("rev-list", "--reverse", "HEAD..refs/heads/" + BRANCH)
    for commit in text.split() if not code else []:
        git("checkout", commit, "--", RESULTS)
    # results in the job's folder now
    top = os.path.join(live, RESULTS)
    for folder, _, files in os.walk(top):
        for name in files:
            src = os.path.join(folder, name)
            if whole(src):
                dest = os.path.join(HERE, RESULTS, os.path.relpath(src, top))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(src, dest)
    git("add", "--", RESULTS)
    names = git("diff", "--cached", "--name-only")[1].split("\n")
    names = [n for n in names if n.startswith(RESULTS + "/")]
    if not names:
        return "nothing new"
    if dry:
        return f"dry run: {len(names)} files would be sent"
    code, text = git("commit", "-m", f"Video captions: {len(names)} result files", "--", RESULTS)
    if code:
        return "commit failed: " + text[-200:]
    code, text = git("push", "origin", "HEAD:refs/heads/" + BRANCH)
    return "push failed, next round tries again: " + text[-300:] if code else f"sent {len(names)} files"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", required=True, help="the running job's folder, only read")
    ap.add_argument("--until", default="", help='"YYYY-MM-DD HH:MM"; without it, one round')
    ap.add_argument("--every", type=int, default=15, help="minutes")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    live = os.path.abspath(a.live)
    if os.path.normcase(live) == os.path.normcase(HERE) or not os.path.isfile(os.path.join(HERE, ".git")):
        ap.error("run this from the second folder that git worktree made, never from the job's folder")
    if not os.path.isdir(os.path.join(live, RESULTS)):
        ap.error("--live has no " + RESULTS)
    until = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M")) if a.until else 0
    while True:
        try:
            said = one_round(live, a.dry)
        except (OSError, subprocess.TimeoutExpired) as e:
            said = "round failed: " + str(e)[:200]
        print(time.strftime("%Y-%m-%d %H:%M"), said, flush=True)
        if time.time() + a.every * 60 > until:
            return 0
        time.sleep(a.every * 60)


if __name__ == "__main__":
    sys.exit(main())
