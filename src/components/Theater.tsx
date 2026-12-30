"use client";

import { useState, useRef, useEffect, useLayoutEffect, useMemo, useCallback } from "react";
import type { CSSProperties } from "react";
import { yearLabel, type CardEntry } from "@/lib/card";
import { entryCategories } from "@/lib/data";
import { useLang } from "@/components/LangProvider";
import { t, pick, categoryLabel } from "@/lib/i18n";
import type { Lang } from "@/lib/i18n";
import { ytId, loadYouTubeApi, YT_UNPLAYABLE_ERRORS } from "@/lib/youtube";
import Slideshow from "./Slideshow";
import "./theater-stage.css"; // 9.12: the room ends on a stage (Tomer picked look 13)
import "./reel-phone.css"; // 13.12: phones get a full-screen reel (Tomer picked design 2)

interface TheaterProps {
  entries: CardEntry[];
  // 13.12: phones show the site's one-line intro above the reel, so it needs the counts
  stats?: { deeds: number; sources: number };
}

const HINT_KEY = "maasei-reel-hint-seen";
const PHOTO_MS = 14000; // how long a picture stays on the screen while the show is running

// Four moods — totally different feels. Mood 1 is the default (the one Tomer liked).
const MOODS = [
  { num: 1, key: "mood1" as const, file: "/audio/inspire.mp3" },
  { num: 2, key: "mood2" as const, file: "/audio/uplift.mp3" },
  { num: 3, key: "mood3" as const, file: "/audio/calm.mp3" },
  { num: 4, key: "mood4" as const, file: "/audio/epic.mp3" },
];

function moodLabel(lang: Lang, i: number): string {
  return t(lang, MOODS[i].key);
}

const GOLD = "#6b4426"; // 26.11 album palette: sepia replaces gold
const GOLD_BRIGHT = "#8a5a34";
const CLAMP: CSSProperties = {
  display: "-webkit-box",
  WebkitBoxOrient: "vertical",
  WebkitLineClamp: 9,
  overflow: "hidden",
};

// 27.11 (Tomer): a different opening every visit. Unseen videos first (remembered in this
// browser), shuffled, and arranged so neighbours differ in category; when all were seen, start over.
const SEEN_KEY = "maasei-reel-seen";
function shuffled<T>(a: T[]): T[] {
  const b = a.slice();
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [b[i], b[j]] = [b[j], b[i]];
  }
  return b;
}
function spreadByCategory(list: CardEntry[]): CardEntry[] {
  const left = list.slice();
  const out: CardEntry[] = [];
  while (left.length) {
    const prev = out.length ? entryCategories(out[out.length - 1])[0] : null;
    let k = left.findIndex((e) => entryCategories(e)[0] !== prev);
    if (k < 0) k = 0;
    out.push(left.splice(k, 1)[0]);
  }
  return out;
}
function readSeen(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(SEEN_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}
function personalOrder(pool: CardEntry[]): CardEntry[] {
  const ids = new Set(pool.map((e) => e.id));
  let seen = readSeen().filter((id) => ids.has(id));
  if (seen.length >= pool.length) {
    seen = [];
    try { localStorage.setItem(SEEN_KEY, "[]"); } catch {}
  }
  const seenSet = new Set(seen);
  const fresh = spreadByCategory(shuffled(pool.filter((e) => !seenSet.has(e.id))));
  const byId = new Map(pool.map((e) => [e.id, e] as const));
  const old = spreadByCategory(seen.map((id) => byId.get(id)!).filter(Boolean)); // oldest seen first
  // the show opens on a video when there is one; pictures come after it
  const list = [...fresh, ...old];
  const k = list.findIndex((e) => e.media_type !== "image");
  if (k > 0) list.unshift(...list.splice(k, 1));
  return list;
}

// 9.12: YouTube thumbnail fallback chain. maxres (1280) is missing for some videos and YouTube then
// sends a 120px grey stand-in (or an error); sd (640) and hq (480) are 4:3 with black bars that
// object-cover crops away exactly.
const THUMBS = ["maxresdefault", "sddefault", "hqdefault"];
function nextThumb(im: HTMLImageElement, id: string) {
  const i = Number(im.dataset.fb || 0) + 1;
  if (i >= THUMBS.length) return;
  im.dataset.fb = String(i);
  im.src = `https://i.ytimg.com/vi/${id}/${THUMBS[i]}.jpg`;
}

// The picture that stands in for a video: whole, never cropped, with what it shows and whose it is.
function PhotoSlide({ entry, src, lang, backdrop }: { entry: CardEntry; src: string; lang: Lang; backdrop?: boolean }) {
  const caption = entry.photo_caption ? pick(lang, entry.photo_caption, entry.photo_caption_en) : "";
  return (
    <figure className="photo-slide">
      {backdrop && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" aria-hidden="true" className="photo-slide-bg" />
      )}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={caption || pick(lang, entry.title, entry.title_en)} className="photo-slide-img" />
      {(caption || entry.photo_credit) && (
        <figcaption className="photo-slide-cap">
          {caption && <span>{caption}</span>}
          {entry.photo_credit && <bdi className="photo-slide-credit">{entry.photo_credit}</bdi>}
        </figcaption>
      )}
    </figure>
  );
}

export default function Theater({ entries, stats }: TheaterProps) {
  const { lang } = useLang();
  // Pool = anything with playable video, and (28.12, Tomer) a deed for which no video exists at
  // all, which shows its best picture instead; fall back to any media; then all.
  const pool = useMemo(() => {
    const vids = entries.filter(
      (e) =>
        (e.media_type === "video_embed" && ytId(e.media_url || "")) ||
        (e.media_type === "video_upload" && e.media_url) ||
        (e.media_type === "image" && e.href && e.media_url)
    );
    if (vids.length) return vids;
    const media = entries.filter((e) => e.media_url);
    return media.length ? media : entries;
  }, [entries]);

  // Server render keeps the file order; the visitor's own order is set before the first paint.
  const [featured, setFeatured] = useState<CardEntry[]>(pool);
  const [ordered, setOrdered] = useState(false);
  useLayoutEffect(() => {
    const list = personalOrder(pool);
    // ?show=<slug>: the cinema opens on that deed (a direct link to one screen)
    const show = new URLSearchParams(window.location.search).get("show");
    const at = show ? list.findIndex((e) => e.id === `museum-${show}`) : -1;
    if (at > 0) list.unshift(...list.splice(at, 1));
    setFeatured(list);
    setIdx(0);
    setOrdered(true);
  }, [pool]);
  const [idx, setIdx] = useState(0);
  // Video ids that failed to embed (owner-disabled / removed) — we swap in a
  // "watch on YouTube" fallback and skip past them so the stage keeps flowing.
  const [blocked, setBlocked] = useState<Record<string, true>>({});
  const [musicOn, setMusicOn] = useState(false);
  const [trackIdx, setTrackIdx] = useState(0);
  const [pickerHover, setPickerHover] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fadeRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // YouTube player: mount target div + the player instance + a stable ref to `go`.
  const ytMountRef = useRef<HTMLDivElement | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ytPlayerRef = useRef<any>(null);
  const goRef = useRef<(dir: number) => void>(() => {});

  const current = featured[idx];

  // 13.12 (Tomer picked design 2): on phones the stage fills the screen. No count of videos
  // (there are hundreds and more keep coming); the title under the video opens the story.
  const [isPhone, setIsPhone] = useState(false);
  const [hint, setHint] = useState(false);
  useLayoutEffect(() => {
    const mq = window.matchMedia("(max-width: 640px)");
    const on = () => setIsPhone(mq.matches);
    // first visit on this device: a short card explains how the reel works (Tomer 13.12)
    const firstVisit = () => {
      try { setHint(!localStorage.getItem(HINT_KEY)); } catch {}
    };
    on();
    firstVisit();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  const closeHint = () => {
    setHint(false);
    try { localStorage.setItem(HINT_KEY, "1"); } catch {}
  };
  // the story sheet belongs to one deed: moving on closes it
  const [sheetFor, setSheetFor] = useState<string | null>(null);
  const sheetOpen = !!current && sheetFor === current.id;
  const setSheetOpen = (open: boolean) => setSheetFor(open && current ? current.id : null);
  // the reel fills the screen under the sticky header
  const [hdrH, setHdrH] = useState(56);
  useEffect(() => {
    if (!isPhone) return;
    const hd = document.querySelector("header");
    if (!hd) return;
    const up = () => setHdrH(Math.round(hd.getBoundingClientRect().height));
    up();
    const ro = new ResizeObserver(up);
    ro.observe(hd);
    return () => ro.disconnect();
  }, [isPhone]);
  const touchRef = useRef<{ x: number; y: number; t: number; unlocked: boolean } | null>(null);

  // Remember what this visitor has been shown, so the next visit opens on something new.
  useEffect(() => {
    if (!ordered || !current) return;
    try {
      const seen = readSeen().filter((id) => id !== current.id);
      seen.push(current.id);
      localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
    } catch {}
  }, [ordered, current?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = useCallback(
    (dir: number) => {
      setIdx((i) => {
        const n = featured.length;
        if (!n) return 0;
        return (i + dir + n) % n;
      });
    },
    [featured.length]
  );

  // keep a stable ref so the YT event callback always calls the latest `go`
  useEffect(() => {
    goRef.current = go;
  }, [go]);

  const currentYtId =
    current && current.media_type === "video_embed" ? ytId(current.media_url || "") : null;
  const isBlocked = !!(currentYtId && blocked[currentYtId]);
  // 28.12 (Tomer): no video exists for this deed, so the screen shows its best picture, whole
  const photo = current && current.media_type === "image" && current.media_url ? current.media_url : null;

  // 27.11 (Tomer): sound at 40%, never 0. Browsers only allow autoplay WITH sound after the
  // visitor touched the page, so the first video starts muted and the first tap/click/key
  // anywhere turns the sound on at 40%; every later video then starts with sound.
  const soundOkRef = useRef(false);
  const VOL = 40;
  // 9.12 (Tomer): no silent first video. When the browser refuses sound, the video waits and the
  // lights go down around the screen with one "start watching" button on it; that tap starts it
  // WITH sound. The curtain stays until the video really plays with sound.
  const [needsTap, setNeedsTap] = useState(false);
  const screenBoxRef = useRef<HTMLDivElement>(null);
  // 9.12 (Tomer): the dark theater room is part of the PAGE, not a layer on the screen. It
  // scrolls with the content and you walk out of it through a soft gradient. Only the sticky
  // header needs help: it floats, so it is shaded by how dark the room is right under it.
  const nightRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const de = document.documentElement;
    // how far below the stage edge the header keeps darkening
    const EXIT = 48;
    const update = () => {
      const room = nightRef.current;
      const hd = document.querySelector("header");
      if (!room) return;
      const h = hd?.getBoundingClientRect().height ?? 72;
      // where the dark ends under the room: the front of the stage (--dark-end, theater-stage.css)
      const below = parseFloat(getComputedStyle(room).getPropertyValue("--dark-end")) || 24;
      const darkEnd = room.getBoundingClientRect().bottom + below; // viewport coords
      de.style.setProperty("--cw", `${de.clientWidth}px`);
      const f = Math.min(1, Math.max(0, (h - darkEnd) / EXIT)); // 0 = inside the room
      de.style.setProperty("--room", String(1 - f * f * (3 - 2 * f)));
    };
    update();
    const ro = new ResizeObserver(update);
    if (nightRef.current) ro.observe(nightRef.current);
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      ro.disconnect();
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
      ["--room", "--cw"].forEach((p) => de.style.removeProperty(p));
    };
  }, []);

  // Decide at once, not after YouTube loads (Tomer: "it is bright for 2 seconds"). A fresh
  // AudioContext starts "suspended" exactly when the browser would block sound, so it answers
  // right away; YouTube's own result below still confirms or clears it.
  useEffect(() => {
    if (navigator.userActivation?.hasBeenActive) return;
    try {
      const AC = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AC) return;
      const ac = new AC();
      const blocked = ac.state === "suspended";
      ac.close().catch(() => {});
      if (!blocked) return;
      const id = setTimeout(() => { if (!soundOkRef.current) setNeedsTap(true); }, 0);
      return () => clearTimeout(id);
    } catch {}
  }, []);

  // Any touch of the page lets the browser allow sound. It only UNLOCKS sound here; it never
  // starts the video behind the visitor's back. Starting is the button's job (or a tap on the
  // video itself, which YouTube turns into play).
  const unlockSound = useCallback(() => {
    if (soundOkRef.current) return;
    soundOkRef.current = true;
    const p = ytPlayerRef.current;
    try { p?.setVolume?.(VOL); p?.unMute?.(); } catch {}
    document.querySelectorAll<HTMLVideoElement>("video[data-reel]").forEach((v) => {
      v.volume = VOL / 100;
      v.muted = false;
    });
  }, []);
  const startWatching = useCallback(() => {
    unlockSound();
    const p = ytPlayerRef.current;
    try { p?.setVolume?.(VOL); p?.unMute?.(); p?.playVideo?.(); } catch {}
    document.querySelectorAll<HTMLVideoElement>("video[data-reel]").forEach((v) => {
      v.muted = false;
      v.play().catch(() => {});
    });
    setNeedsTap(false);
  }, [unlockSound]);
  useEffect(() => {
    const evs = ["pointerdown", "keydown", "touchstart"] as const;
    evs.forEach((e) => window.addEventListener(e, unlockSound, { passive: true }));
    // A tap ON the video lands inside YouTube's iframe and never reaches window. The iframe
    // taking focus fires window "blur"; the iframe now holds the tap, so unMute() is allowed.
    const onBlur = () => setTimeout(() => {
      if (document.activeElement?.tagName === "IFRAME") unlockSound();
    }, 0);
    window.addEventListener("blur", onBlur);
    return () => {
      evs.forEach((e) => window.removeEventListener(e, unlockSound));
      window.removeEventListener("blur", onBlur);
    };
  }, [unlockSound]);

  // YouTube embeds: build a real Player so we know when the video ENDS, and only
  // then advance. No timer — videos play to their natural end. Manual arrows/dots
  // still work anytime. (Uploaded videos advance via the <video> onEnded handler.)
  useEffect(() => {
    if (!currentYtId) {
      // tearing down (non-YT slide) — destroy any existing player
      if (ytPlayerRef.current) {
        try {
          ytPlayerRef.current.destroy();
        } catch {}
        ytPlayerRef.current = null;
      }
      return;
    }
    if (!ordered) return;
    let cancelled = false;
    loadYouTubeApi().then(() => {
      if (cancelled || !ytMountRef.current) return;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const YT = (window as any).YT;
      if (!YT || !YT.Player) return;
      // Destroy previous player before building a new one.
      if (ytPlayerRef.current) {
        try {
          ytPlayerRef.current.destroy();
        } catch {}
        ytPlayerRef.current = null;
      }
      ytPlayerRef.current = new YT.Player(ytMountRef.current, {
        videoId: currentYtId,
        width: "100%",
        height: "100%",
        playerVars: {
          ...(current?.href ? { start: 8 } : {}),
          autoplay: 1,
          // 9.12: always TRY with sound first. Returning visitors, or anyone the browser
          // already trusts, get sound right away; if the browser blocks it, onReady falls back
          // to muted and the first tap anywhere (including on the video) turns sound on.
          mute: 0,
          controls: 1,
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
        },
        events: {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          onReady: (e: { target: any }) => {
            const pl = e.target;
            try {
              pl.setVolume(VOL);
              pl.unMute();
              pl.playVideo();
            } catch {}
            if (soundOkRef.current) return;
            // Sound blocked → the video sits unstarted (or the player muted itself).
            // Then hold it and raise the curtain; the visitor's tap starts it with sound.
            setTimeout(() => {
              try {
                if (soundOkRef.current || ytPlayerRef.current !== pl) return;
                const st = pl.getPlayerState(); // 1 playing, 3 buffering
                if ((st !== 1 && st !== 3) || pl.isMuted()) {
                  if (st === 1 || st === 3) pl.pauseVideo();
                  setNeedsTap(true);
                }
              } catch {}
            }, 1500);
          },
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          onStateChange: (e: { data: number; target: any }) => {
            // playing WITH sound → the show has started, raise the lights
            if (e.data === 1) {
              try { if (!e.target.isMuted()) setNeedsTap(false); } catch {}
            }
            // 0 === YT.PlayerState.ENDED → advance to the next video
            if (e.data === 0) goRef.current(1);
          },
          onError: (e: { data: number }) => {
            // Owner disabled embedding / video removed → show fallback + skip.
            if (YT_UNPLAYABLE_ERRORS.has(e.data) && currentYtId) {
              setBlocked((prev) => (prev[currentYtId] ? prev : { ...prev, [currentYtId]: true }));
            }
          },
        },
      });
    });
    return () => {
      cancelled = true;
      if (ytPlayerRef.current) {
        try {
          ytPlayerRef.current.destroy();
        } catch {}
        ytPlayerRef.current = null;
      }
    };
  }, [currentYtId, ordered, isPhone]);

  // keyboard arrows (RTL: ArrowRight = previous, ArrowLeft = next).
  // Disabled while the depth modal is open — it owns the keyboard then.
  useEffect(() => {
    if (modalOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, modalOpen]);

  // 26.11: the reel moves on only when a video really ends (or by the arrows).

  // A blocked (un-embeddable) video can't play — after a short beat, move on so
  // the stage never gets stuck. Only when there's somewhere else to go.
  useEffect(() => {
    if (!isBlocked || featured.length <= 1 || modalOpen) return;
    const tid = setTimeout(() => goRef.current(1), 6500);
    return () => clearTimeout(tid);
  }, [isBlocked, featured.length, modalOpen, current?.id]);

  // A picture has no end of its own: once the visitor has started the show, it gives way to the
  // next deed after a while, unless the story sheet is open. Before that it waits for the arrows.
  useEffect(() => {
    if (!photo || featured.length <= 1 || modalOpen || sheetOpen) return;
    const tid = setTimeout(() => { if (soundOkRef.current && !document.hidden) goRef.current(1); }, PHOTO_MS);
    return () => clearTimeout(tid);
  }, [photo, featured.length, modalOpen, sheetOpen, current?.id]);

  const fadeTo = useCallback((target: number) => {
    const a = audioRef.current;
    if (!a) return;
    if (fadeRef.current) clearInterval(fadeRef.current);
    fadeRef.current = setInterval(() => {
      const diff = target - a.volume;
      if (Math.abs(diff) < 0.06) {
        a.volume = target;
        if (fadeRef.current) clearInterval(fadeRef.current);
        return;
      }
      a.volume = Math.min(1, Math.max(0, a.volume + (diff > 0 ? 0.05 : -0.07)));
    }, 110);
  }, []);

  // Play a specific mood (switch track + play with fade).
  const playMood = useCallback(
    (i: number) => {
      const a = audioRef.current;
      if (!a) return;
      const changing = i !== trackIdx;
      setTrackIdx(i);
      if (changing) {
        a.src = MOODS[i].file;
      }
      a.volume = 0;
      a.play()
        .then(() => {
          setMusicOn(true);
          fadeTo(0.6);
        })
        .catch(() => setMusicOn(false));
    },
    [trackIdx, fadeTo]
  );

  // Main button: toggle play/pause. Turning ON plays the current mood AND
  // (because musicOn becomes true) reveals the 4 mood buttons.
  const toggleMusic = useCallback(() => {
    const a = audioRef.current;
    if (!a) return;
    if (musicOn) {
      a.pause();
      setMusicOn(false);
    } else {
      playMood(trackIdx);
    }
  }, [musicOn, trackIdx, playMood]);

  // Open the depth modal on the current deed; pause the ambient music so the
  // deed's own video/audio isn't fighting it.
  const openModal = useCallback(() => {
    const a = audioRef.current;
    if (a && musicOn) {
      a.pause();
      setMusicOn(false);
    }
    setModalOpen(true);
  }, [musicOn]);

  useEffect(() => {
    return () => {
      if (fadeRef.current) clearInterval(fadeRef.current);
      if (audioRef.current) audioRef.current.pause();
    };
  }, []);

  if (!current) return null;

  // Show the 4 mood buttons whenever playing, or while hovering the control (desktop).
  const showPicker = musicOn || pickerHover;

  // Poetic two-part split shown in the rails flanking the screen (desktop only).
  // The side panels are a teaser; the deed page carries the full text, which
  // since the standard pass can run to several paragraphs.
  const year = yearLabel(current, lang);
  const spark = pick(lang, current.act, current.act_en);
  const light = pick(lang, current.ripple, current.ripple_en);

  // ---------------------------------------------------------------- 13.12 phones: the reel
  // Round 2 (Tomer): the whole video, never cropped; no jumping; far fewer things on screen.
  // Style: OpenDesign "apple" system: a black stage, the picture carries the drama, thin quiet
  // controls in circles and capsules, blue only for actions.
  if (isPhone) {
    const en = lang === "en";
    const title = pick(lang, current.title, current.title_en);
    const story = current.description ? pick(lang, current.description, current.description_en) : "";
    const backdrop = currentYtId
      ? `https://i.ytimg.com/vi/${currentYtId}/hqdefault.jpg`
      : current.media_type === "image" ? current.media_url : null;
    const chevron = (d: string, cls = "w-5 h-5") => (
      <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d={d} />
      </svg>
    );
    return (
      <section className="reel" style={{ "--hdr": `${hdrH}px` } as CSSProperties}>
        <div ref={nightRef} className="reel-frame" style={{ "--dark-end": "0px" } as CSSProperties}>
          {/* the same picture, blurred, fills the screen behind the whole video */}
          {backdrop && (
            // eslint-disable-next-line @next/next/no-img-element
            <img key={`bd-${current.id}`} src={backdrop} alt="" aria-hidden="true" className="reel-backdrop" />
          )}
          <div className="reel-veil" aria-hidden="true" />

          {/* a sideways swipe anywhere off the video moves to another deed */}
          <div
            className="reel-touch"
            aria-hidden="true"
            onPointerDown={(e) => { touchRef.current = { x: e.clientX, y: e.clientY, t: Date.now(), unlocked: soundOkRef.current }; }}
            onPointerCancel={() => { touchRef.current = null; }}
            onPointerUp={(e) => {
              const s = touchRef.current;
              touchRef.current = null;
              if (!s) return;
              const dx = e.clientX - s.x;
              const dy = e.clientY - s.y;
              if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.4) go((en ? dx < 0 : dx > 0) ? 1 : -1);
            }}
          />

          <div className="reel-body">
            {/* round 5 (Tomer): one title only. The header says the name; this thin line, in the
                header's own colour, only adds what the site is and how big it is */}
            <div className="reel-intro">
              <p className="reel-intro-line">
                <span className="reel-intro-tag">{en ? "What the people of Israel gave the world" : "מה עם ישראל נתן לעולם"}</span>
                {stats && stats.deeds > 0 && (
                  <span className="reel-intro-count">
                    {stats.deeds.toLocaleString(en ? "en-US" : "he-IL")} {en ? "deeds" : "מעשים"}
                    {" · "}
                    {stats.sources.toLocaleString(en ? "en-US" : "he-IL")} {en ? "sources" : "מקורות"}
                  </span>
                )}
              </p>
              <button
                onClick={toggleMusic}
                className={`reel-music${musicOn ? " is-on" : ""}`}
                aria-label={musicOn ? `${t(lang, "nowPlaying")} · ${moodLabel(lang, trackIdx)}` : t(lang, "playMusic")}
                aria-pressed={musicOn}
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 18V6l11-2v12" />
                  <circle cx="6.5" cy="18" r="2.5" />
                  <circle cx="17.5" cy="16" r="2.5" />
                </svg>
              </button>
            </div>
            {/* the whole video, at its own shape, with its own controls */}
            <div className={`reel-screen${photo ? " is-photo" : ""}`}>
              {currentYtId ? (
                <div key={current.id} className="absolute inset-0">
                  <div ref={ytMountRef} className="w-full h-full" />
                </div>
              ) : current.media_type === "video_upload" && current.media_url ? (
                <video
                  key={current.id}
                  src={current.media_url}
                  autoPlay
                  playsInline
                  controls
                  data-reel=""
                  ref={(v) => {
                    if (!v || v.dataset.tried) return;
                    v.dataset.tried = "1";
                    v.volume = VOL / 100;
                    v.muted = false;
                    v.play().catch(() => {
                      if (!soundOkRef.current) setNeedsTap(true);
                    });
                  }}
                  onPlaying={(e) => { if (!e.currentTarget.muted) setNeedsTap(false); }}
                  onEnded={() => go(1)}
                  className="absolute inset-0 w-full h-full object-contain bg-black"
                />
              ) : photo ? (
                <PhotoSlide key={current.id} entry={current} src={photo} lang={lang} />
              ) : null}

              {isBlocked && (
                <div className="reel-blocked">
                  <p>{t(lang, "videoUnavailable")}</p>
                  <a href={current.media_url} target="_blank" rel="noopener noreferrer" className="reel-cta">
                    {t(lang, "watchOnYoutube")}
                  </a>
                </div>
              )}

              {needsTap && !photo && (
                <>
                  {currentYtId && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      key={currentYtId}
                      src={`https://i.ytimg.com/vi/${currentYtId}/maxresdefault.jpg`}
                      alt=""
                      aria-hidden="true"
                      onClick={startWatching}
                      onLoad={(e) => { if (e.currentTarget.naturalWidth <= 120) nextThumb(e.currentTarget, currentYtId); }}
                      onError={(e) => nextThumb(e.currentTarget, currentYtId)}
                      className="absolute inset-0 w-full h-full object-cover bg-black"
                      style={{ zIndex: 24 }}
                    />
                  )}
                  <div aria-hidden="true" className="absolute inset-0 pointer-events-none" style={{ zIndex: 25, background: "rgba(0,0,0,0.62)" }} />
                  <button
                    type="button"
                    onClick={startWatching}
                    className="start-plate flex items-center gap-2"
                    style={{ position: "absolute", top: "50%", left: "50%", zIndex: 30 }}
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true" className="start-plate-icon">
                      <path d="M7 4.6v14.8c0 .8.9 1.3 1.6.9l11.6-7.4c.6-.4.6-1.4 0-1.8L8.6 3.7C7.9 3.3 7 3.8 7 4.6z" fill="currentColor" />
                    </svg>
                    <span>{t(lang, "startWatching")}</span>
                  </button>
                </>
              )}
            </div>

            {/* under the video: the title (a tap opens the story) and the way to the next deed */}
            <div key={`info-${current.id}`} className="reel-info panel-rise">
              <div className="reel-info-top">
                <button type="button" className="reel-title-btn" onClick={() => setSheetOpen(true)} aria-expanded={sheetOpen}>
                  <span className="reel-title">{title}</span>
                  <span className="reel-meta">
                    {year && <span>{year}</span>}
                    {year && <span aria-hidden="true">·</span>}
                    <span className="reel-more">{en ? "The full story" : "לסיפור המלא"}</span>
                  </span>
                </button>
                {featured.length > 1 && (
                  <div className="reel-nav">
                    <button onClick={() => go(-1)} aria-label={t(lang, "ariaPrev")} className="reel-circle">
                      {chevron(en ? "M15 19l-7-7 7-7" : "M9 5l7 7-7 7")}
                    </button>
                    <button onClick={() => go(1)} aria-label={t(lang, "ariaNext")} className="reel-circle">
                      {chevron(en ? "M9 5l7 7-7 7" : "M15 19l-7-7 7-7")}
                    </button>
                  </div>
                )}
              </div>
              {/* round 5 (Tomer): as much of the story as the screen holds, fading out at the
                  bottom when it runs longer; a tap opens all of it */}
              {story && (
                <div className="reel-preview" onClick={() => setSheetOpen(true)}>
                  {story}
                </div>
              )}
            </div>
          </div>

          {/* the way down to the rest of the site: one quiet line, nothing moves on its own */}
          <a href="#catalog" className="reel-cue">
            <span>{en ? "More of the site below" : "עוד באתר למטה"}</span>
            {chevron("M19 9l-7 7-7-7", "w-4 h-4")}
          </a>

          {/* first visit only: how the reel works; any tap closes it for good (Tomer 13.12, idea 3) */}
          {hint && (
            <div className="reel-hint" role="dialog" aria-modal="true" onClick={closeHint}>
              <div className="reel-hint-card">
                <p className="reel-hint-title">{en ? "Welcome to Maasei Israel" : "ברוכים הבאים למעשי ישראל"}</p>
                <p className="reel-hint-sub">
                  {en ? "Short videos of good deeds by Jews and Israelis." : "סרטונים קצרים על מעשים טובים של יהודים וישראלים."}
                </p>
                <ul className="reel-hint-list">
                  <li>
                    <span className="reel-hint-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}><path strokeLinecap="round" strokeLinejoin="round" d="M8 7l-4 5 4 5M16 7l4 5-4 5M4 12h16" /></svg>
                    </span>
                    {en ? "Swipe sideways for the next deed" : "החליקו הצידה למעשה הבא"}
                  </li>
                  <li>
                    <span className="reel-hint-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}><path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 11h16M4 16h10" /></svg>
                    </span>
                    {en ? "Tap the title for the full story" : "לחצו על הכותרת לסיפור המלא"}
                  </li>
                  <li>
                    <span className="reel-hint-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}><path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m0 0l-6-6m6 6l6-6" /></svg>
                    </span>
                    {en ? "Scroll down for all the deeds" : "גללו למטה לכל המעשים"}
                  </li>
                </ul>
                <button type="button" className="reel-cta" onClick={(e) => { e.stopPropagation(); closeHint(); }}>
                  {en ? "Got it" : "הבנתי"}
                </button>
              </div>
            </div>
          )}

          {sheetOpen && (
            <>
              <div className="reel-sheet-back" onClick={() => setSheetOpen(false)} aria-hidden="true" />
              <div className="reel-sheet" role="dialog" aria-modal="true" aria-label={title}>
                <span className="reel-sheet-handle" aria-hidden="true" />
                <button className="reel-sheet-close" onClick={() => setSheetOpen(false)} aria-label={en ? "Close" : "סגירה"}>
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                    <path strokeLinecap="round" strokeWidth={2.2} d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
                <h2 className="reel-sheet-title">{title}</h2>
                {year && <p className="reel-sheet-year">{year}</p>}
                <div className="reel-sheet-body">{story && <p>{story}</p>}</div>
                {current.href ? (
                  <a href={current.href} className="reel-cta">{en ? "Read the whole deed" : "לקריאת המעשה המלא"}</a>
                ) : (
                  <button onClick={() => { setSheetOpen(false); openModal(); }} className="reel-cta">
                    {t(lang, "proofAndSources")}
                  </button>
                )}
              </div>
            </>
          )}
        </div>

        {modalOpen && <Slideshow entries={featured} initialIndex={idx} onClose={() => setModalOpen(false)} />}
        <audio ref={audioRef} src={MOODS[0].file} loop preload="none" />
      </section>
    );
  }

  return (
    <section className="stage relative overflow-hidden">
      {/* stage lighting — dimmed house */}
      <div className="stage-beam stage-beam-r" aria-hidden="true" />
      <div className="stage-beam stage-beam-l" aria-hidden="true" />
      <div className="stage-haze" aria-hidden="true" />
      <div className="stage-vignette" aria-hidden="true" />

      <div className="relative z-10 mx-auto px-0 sm:px-6 pt-3 sm:pt-4 pb-[15rem]">
        {/* THE STAGE — title crowns it, the screen is the show, story sits below.
            On wide desktops the poetic spark/light flank the screen in the margins. */}
        <div ref={nightRef} className="night-room relative">
        <div className="night-sky" aria-hidden="true" />
        {/* 9.12: the stage the room ends on (theater-stage.css): drapes, curtain, boards, edge */}
        <div className="nx nx-t1" aria-hidden="true" />
        <div className="nx nx-a" aria-hidden="true" />
        <div className="nx nx-b" aria-hidden="true" />
        <div className="nx nx-c" aria-hidden="true" />
        <div className="nx nx-d" aria-hidden="true" />
        <div className="nx nx-f" aria-hidden="true" />
        {/* 14.12 (Tomer): every computer gets the same stage; the screen scales with the window
            (theater-stage.css). The side notes only show where they fit beside it. */}
        <div className="stage-row mx-auto">
          {/* SPARK — reading-start side; flips automatically with dir (rtl/ltr) */}
          <aside key={`spark-${current.id}`} className="stage-side relative justify-self-end max-w-[17rem] panel-rise" style={{ textAlign: "end" }}>
            {spark && (
              <div className="pe-6" style={{ borderInlineEnd: "1px solid rgba(239,229,210,0.16)" }}>
                <p className="text-[11px] tracking-[0.14em] uppercase mb-2.5" style={{ color: "#c4a27a" }}>
                  {t(lang, "actLabel")}
                </p>
                <p className="text-[13.5px] leading-relaxed" style={{ ...CLAMP, color: "rgba(239,229,210,0.7)" }}>{spark}</p>
              </div>
            )}
          </aside>

        <div className="stage-screen relative mx-auto">
          {/* the screen + arrows (arrows centered on the screen itself) */}
          <div className="relative" ref={screenBoxRef}>
            {needsTap && !photo && (
              <>
                {/* 9.12 (Tomer): before the tap only the video's own picture shows, not YouTube's
                    title bar and buttons. Its thumbnail covers the player; a tap on it starts the
                    video like the button. See nextThumb for the fallback chain. */}
                {currentYtId && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    key={currentYtId}
                    src={`https://i.ytimg.com/vi/${currentYtId}/maxresdefault.jpg`}
                    alt=""
                    aria-hidden="true"
                    onClick={startWatching}
                    onLoad={(e) => { if (e.currentTarget.naturalWidth <= 120) nextThumb(e.currentTarget, currentYtId); }}
                    onError={(e) => nextThumb(e.currentTarget, currentYtId)}
                    className="absolute inset-0 w-full h-full object-cover rounded-none sm:rounded-2xl cursor-pointer bg-black"
                    style={{ zIndex: 24 }}
                  />
                )}
                {/* the unstarted video (or its thumbnail) shows through, dimmed, behind the button */}
                <div
                  aria-hidden="true"
                  className="lights-down absolute inset-0 rounded-none sm:rounded-2xl pointer-events-none"
                  style={{
                    zIndex: 25,
                    background: "radial-gradient(ellipse at center, rgba(14,9,5,0.66) 0%, rgba(14,9,5,0.85) 100%)", // 9.12: clearly dim until "start watching"
                  }}
                />
                {/* 9.12: the streaming-service play button (Netflix / Apple TV+ / Disney+ all use
                    one solid light plate with a dark glyph), in the museum's paper and sepia.
                    It lives INSIDE the screen box so the sticky header covers it like the video. */}
                <button
                  type="button"
                  onClick={startWatching}
                  className="start-plate flex items-center gap-3"
                  style={{
                    position: "absolute",
                    top: "50%",
                    left: "50%",
                    zIndex: 30,
                    fontFamily: 'var(--font-david), "David Libre", Georgia, serif',
                  }}
                >
                  <svg viewBox="0 0 24 24" aria-hidden="true" className="start-plate-icon">
                    <path d="M7 4.6v14.8c0 .8.9 1.3 1.6.9l11.6-7.4c.6-.4.6-1.4 0-1.8L8.6 3.7C7.9 3.3 7 3.8 7 4.6z" fill="currentColor" />
                  </svg>
                  <span>{t(lang, "startWatching")}</span>
                </button>
              </>
            )}
            {featured.length > 1 && (
              <>
                <button
                  onClick={() => go(1)}
                  aria-label={t(lang, "ariaPrev")}
                  className="absolute z-30 right-1 sm:right-2 md:-right-6 top-1/2 -translate-y-1/2 rounded-full p-2 sm:p-3 md:p-4 backdrop-blur-sm transition-all hover:scale-110"
                  style={{ background: "rgba(239,229,210,0.06)", color: "#efe5d2", border: "1px solid rgba(239,229,210,0.22)" }}
                >
                  <svg className="w-5 h-5 sm:w-7 sm:h-7 md:w-9 md:h-9" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                  </svg>
                </button>
                <button
                  onClick={() => go(-1)}
                  aria-label={t(lang, "ariaNext")}
                  className="absolute z-30 left-1 sm:left-2 md:-left-6 top-1/2 -translate-y-1/2 rounded-full p-2 sm:p-3 md:p-4 backdrop-blur-sm transition-all hover:scale-110"
                  style={{ background: "rgba(239,229,210,0.06)", color: "#efe5d2", border: "1px solid rgba(239,229,210,0.22)" }}
                >
                  <svg className="w-5 h-5 sm:w-7 sm:h-7 md:w-9 md:h-9" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                  </svg>
                </button>
              </>
            )}

            <div className="screen-glow relative rounded-none sm:rounded-2xl overflow-hidden bg-black aspect-video">
              {currentYtId ? (
                <div key={current.id} className="absolute inset-0 w-full h-full">
                  <div ref={ytMountRef} className="w-full h-full" />
                </div>
              ) : current.media_type === "video_upload" && current.media_url ? (
                <video
                  key={current.id}
                  src={current.media_url}
                  autoPlay
                  data-reel=""
                  ref={(v) => {
                    if (!v || v.dataset.tried) return;
                    v.dataset.tried = "1";
                    v.volume = VOL / 100;
                    // 9.12: try with sound; if the browser refuses, play muted until the first tap.
                    v.muted = false;
                    v.play().catch(() => {
                      if (!soundOkRef.current) setNeedsTap(true);
                    });
                  }}
                  onPlaying={(e) => {
                    if (!e.currentTarget.muted) setNeedsTap(false);
                  }}
                  playsInline
                  controls
                  onEnded={() => go(1)}
                  className="absolute inset-0 w-full h-full object-contain bg-black"
                />
              ) : photo ? (
                <PhotoSlide key={current.id} entry={current} src={photo} lang={lang} backdrop />
              ) : (
                <div className="absolute inset-0 flex items-center justify-center" style={{ background: "#e0d7c4" }}>
                  <svg viewBox="0 0 100 100" className="w-32 h-32" style={{ opacity: 0.25 }} aria-hidden="true">
                    <polygon points="50,5 5,85 95,85" fill="none" stroke={GOLD} strokeWidth="2" />
                    <polygon points="50,95 95,15 5,15" fill="none" stroke={GOLD} strokeWidth="2" />
                  </svg>
                </div>
              )}

              {/* video can't be embedded (owner-disabled / removed) → graceful fallback */}
              {isBlocked && (
                <div className="absolute inset-0 z-[15] flex flex-col items-center justify-center gap-5 text-center px-6" style={{ background: "#e0d7c4" }}>
                  <svg className="w-14 h-14" viewBox="0 0 24 24" fill="none" stroke={GOLD} strokeWidth={1.4} aria-hidden="true">
                    <rect x="2" y="5" width="20" height="14" rx="3" />
                    <path strokeLinecap="round" strokeLinejoin="round" d="M10 9l5 3-5 3V9z" fill={GOLD} />
                  </svg>
                  <p className="text-sm max-w-xs" style={{ color: GOLD_BRIGHT }}>{t(lang, "videoUnavailable")}</p>
                  <a
                    href={current.media_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full font-semibold text-sm transition-all hover:scale-[1.04]"
                    style={{ background: `linear-gradient(to bottom, ${GOLD_BRIGHT}, ${GOLD})`, color: "#f6f1e6" }}
                  >
                    <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" /></svg>
                    {t(lang, "watchOnYoutube")}
                  </a>
                </div>
              )}

              {/* expand → depth modal (sits above the iframe so the corner stays clickable) */}
              {!current.href && <button
                onClick={openModal}
                aria-label={t(lang, "ariaExpand")}
                className="absolute z-20 top-3 left-3 rounded-full p-2 backdrop-blur-md transition-all hover:scale-110"
                style={{ background: "rgba(246,241,230,0.9)", color: GOLD_BRIGHT, border: "1px solid rgba(107,68,38,0.4)" }}
              >
                <svg className="w-4 h-4 md:w-5 md:h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
                </svg>
              </button>}

              {/* position counter — scales to any number of deeds (replaces the dots) */}
              <div
                className="absolute z-20 top-3 right-3 text-[11px] tabular-nums px-2.5 py-1 rounded-full backdrop-blur-md"
                style={{ background: "rgba(246,241,230,0.9)", color: GOLD_BRIGHT, border: "1px solid rgba(107,68,38,0.3)" }}
              >
                {idx + 1} / {featured.length}
              </div>
            </div>
            {/* footlight glow spilling up from the floor */}
            <div className="footlight" aria-hidden="true" />
          </div>
        </div>

          {/* LIGHT — reading-end side */}
          <aside key={`light-${current.id}`} className="stage-side relative justify-self-start max-w-[17rem] panel-rise" style={{ textAlign: "start" }}>
            {light && (
              <div className="ps-6" style={{ borderInlineStart: "1px solid rgba(239,229,210,0.16)" }}>
                <p className="text-[11px] tracking-[0.14em] uppercase mb-2.5" style={{ color: "#c4a27a" }}>
                  {t(lang, "rippleLabel")}
                </p>
                <p className="text-[13.5px] leading-relaxed" style={{ ...CLAMP, color: "rgba(239,229,210,0.7)" }}>{light}</p>
              </div>
            )}
          </aside>
        </div>

        {/* STORY — the full explanation, right under the screen */}
        <div
          key={`desc-${current.id}`}
          className="stage-story panel-rise relative mt-5 sm:mt-6 mx-auto max-w-2xl px-5 text-center"
        >
          {/* the stage light: a warm pool on the title and story, falling from above */}
          <div className="stage-pool" aria-hidden="true" />
          {/* TITLE — 27.11: under the screen, so the video is seen first */}
          <div key={`ttl-${current.id}`} className="mb-3 text-center">
            <div className="flex items-center justify-center gap-x-2.5 gap-y-1 flex-wrap">
              {(current.href ? [] : entryCategories(current)).map((cat) => (
                <span
                  key={cat}
                  className="text-[11px] px-2.5 py-0.5 rounded-full flex-shrink-0"
                  style={{ color: "#e2cfae", background: "rgba(239,229,210,0.05)", border: "1px solid rgba(239,229,210,0.22)" }}
                >
                  {categoryLabel(lang, cat)}
                </span>
              ))}
              <h2
                className="text-lg md:text-3xl font-bold leading-tight"
                style={{ fontFamily: "var(--font-david), serif", color: "#f6eddc" }}
                title={pick(lang, current.title, current.title_en)}
              >
                {pick(lang, current.title, current.title_en)}
              </h2>
              {year && <span className="text-xs flex-shrink-0" style={{ color: "rgba(239,229,210,0.5)" }}>{year}</span>}
            </div>
          </div>

          {current.description && (
            <p className="text-[15px] sm:text-base leading-relaxed" style={{ color: "rgba(239,229,210,0.8)" }}>
              {pick(lang, current.description, current.description_en)}
            </p>
          )}

          {current.href ? (
            <a
              href={current.href}
              className="mt-4 inline-flex items-center gap-1.5 px-5 py-2 rounded-full font-semibold text-sm transition-all hover:scale-[1.04]"
              style={{ background: `linear-gradient(to bottom, ${GOLD_BRIGHT}, ${GOLD})`, color: "#f6f1e6", boxShadow: "0 8px 22px -10px rgba(107,68,38,0.5)" }}
            >
              {lang === "en" ? "Read the whole deed" : "לקריאת המעשה המלא"}
              <svg className="w-3.5 h-3.5 ltr:rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
              </svg>
            </a>
          ) : (
          <button
            onClick={openModal}
            className="mt-4 inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full font-semibold text-sm transition-all hover:scale-[1.04]"
            style={{ background: `linear-gradient(to bottom, ${GOLD_BRIGHT}, ${GOLD})`, color: "#f6f1e6", boxShadow: "0 8px 22px -10px rgba(107,68,38,0.5)" }}
          >
            {t(lang, "proofAndSources")}
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </button>
          )}
        </div>


        {/* music */}
        <div className="relative mt-7 flex flex-col items-center gap-4">
          {/* Music control — main button + 4-mood picker */}
          <div
            className="relative flex flex-col items-center"
            onMouseEnter={() => setPickerHover(true)}
            onMouseLeave={() => setPickerHover(false)}
          >
            <div
              className={`flex items-center gap-2 mb-3 transition-all duration-200 ${
                showPicker ? "opacity-100 translate-y-0 pointer-events-auto" : "opacity-0 translate-y-2 pointer-events-none"
              }`}
              aria-hidden={!showPicker}
            >
              {MOODS.map((m, i) => {
                const active = musicOn && i === trackIdx;
                return (
                  <button
                    key={m.num}
                    onClick={() => playMood(i)}
                    className={`flex flex-col items-center justify-center rounded-xl px-3 py-2 min-w-[3.4rem] transition-all ${showPicker ? "pop-in" : ""}`}
                    style={{
                      animationDelay: `${i * 0.05}s`,
                      background: active
                        ? `linear-gradient(to bottom, ${GOLD_BRIGHT}, ${GOLD})`
                        : "#f6f1e6",
                      color: active ? "#0a1834" : GOLD_BRIGHT,
                      border: `1px solid ${active ? GOLD : "rgba(107,68,38,0.3)"}`,
                    }}
                    aria-label={`${t(lang, "playMusic")} ${m.num} — ${moodLabel(lang, i)}`}
                  >
                    <span className="text-base font-bold leading-none">{m.num}</span>
                    <span className="text-[10px] mt-0.5 leading-none">{moodLabel(lang, i)}</span>
                  </button>
                );
              })}
            </div>

            <button
              onClick={toggleMusic}
              className="group flex items-center gap-2.5 px-6 py-3 rounded-full font-semibold text-sm transition-all shadow-lg"
              style={
                musicOn
                  ? { background: `linear-gradient(to bottom, ${GOLD_BRIGHT}, ${GOLD})`, color: "#f6f1e6", boxShadow: "0 10px 30px -8px rgba(107,68,38,0.5)" }
                  : { background: "rgba(239,229,210,0.06)", color: "#efe5d2", border: "1px solid rgba(239,229,210,0.3)" }
              }
            >
              {musicOn ? (
                <>
                  <span className="flex items-end gap-0.5 h-4" aria-hidden="true">
                    <span className="w-1 rounded-full animate-pulse" style={{ height: "60%", background: "#f6f1e6" }} />
                    <span className="w-1 rounded-full animate-pulse" style={{ height: "100%", background: "#f6f1e6", animationDelay: "0.15s" }} />
                    <span className="w-1 rounded-full animate-pulse" style={{ height: "40%", background: "#f6f1e6", animationDelay: "0.3s" }} />
                  </span>
                  {t(lang, "nowPlaying")} · {moodLabel(lang, trackIdx)}
                </>
              ) : (
                <>
                  <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M8 5v14l11-7z" />
                  </svg>
                  {t(lang, "playMusic")}
                </>
              )}
            </button>
          </div>
        </div>

        {/* scroll hint — minimal */}
        <div className="relative mt-6 text-center">
          <a href="#catalog" className="inline-flex flex-col items-center transition-colors" style={{ color: "rgba(239,229,210,0.5)" }}>
            <span className="text-xs mb-0.5">{t(lang, "allDeeds")}</span>
            <svg className="w-5 h-5 arrow-nudge" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 14l-7 7m0 0l-7-7m7 7V3" />
            </svg>
          </a>
        </div>
        </div>
        {/* /night room */}
      </div>

      {/* depth modal — the "separate window" for going deep (media + description + citations) */}
      {modalOpen && (
        <Slideshow entries={featured} initialIndex={idx} onClose={() => setModalOpen(false)} />
      )}

      {/* hidden audio element — src starts on mood 1, swapped when switching */}
      <audio ref={audioRef} src={MOODS[0].file} loop preload="none" />
    </section>
  );
}
