# Maasei Israel — the "theater" home page: play-by-play and handoff (9.12.2026)

Read this whole file before touching the home-page theater again. It records what Tomer asked for, in what order, what
was built, what he said about each version, and what the next session must do.

---

## 0. Where everything is

| What | Where |
|---|---|
| Live site | https://maasei-israel.vercel.app (the only live address) |
| GitHub repo | `TorahWorldWide/maasei-israel` (push to `main` = Vercel production deploy) |
| Working folder (git worktree) | `C:\Users\tomer\maasei-deploy-26.11`, local branch `deploy-26.11` |
| Test branch with ALL the work below | `sound-fix-2026-12-09` (pushed to GitHub, NOT live) — latest commit `2e2639b` |
| Files that matter | `src/components/Theater.tsx` (the whole theater), `src/app/globals.css` (bottom: "9.12 the dark theater room"), `src/components/SiteHeader.tsx` + `LangToggle.tsx` (header colors follow the room), `src/app/page.tsx`, `src/lib/i18n.ts` (`startWatching`) |
| Design library ("the aesthetics of the huge companies") | `C:\Users\tomer\open-design\` — `CATALOG.md` lists 152 design systems, each in `design-systems/<name>/DESIGN.md` (apple, netflix-like dark ones: runwayml, elevenlabs, bugatti, ferrari, luxury, dramatic, sanity, shopify; paper/editorial ones: atelier-zero, kami, warm-editorial, editorial, publication, storytelling, totality-festival, vintage) |

### What is LIVE right now
Production on Vercel still serves commit `9d51c75` (from 29.11). Every production build since then FAILED with
`Can't resolve '@vercel/turbopack-next/internal/font/google/font'` — a stale Vercel build cache (preview builds and
local `next build` pass). Fix = one production redeploy WITHOUT the build cache (Vercel dashboard → Deployments →
latest → Redeploy → untick "Use existing Build Cache"). Needs Tomer's OK. Note: commits a3b8042…ba038cd ARE on `main`
already (pushed with Tomer's "Yes, push live"), so the moment a production build succeeds, the OLD theater versions
from `main` go live — the newer dark-room work is only on `sound-fix-2026-12-09`.

### How to run it locally
1. `cp C:\Users\tomer\maasei-israel\.env.local C:\Users\tomer\maasei-deploy-26.11\.env.local` (git-ignored; delete after)
2. Start with the project folder as the working directory (the reel is read from `process.cwd()/data/museum/reel.json`;
   wrong cwd = only images, no videos): `node node_modules/next/dist/bin/next dev -p 3123` → http://localhost:3123
   (a real `node_modules` is installed in the worktree; Turbopack refuses a junctioned one).
3. ⚠️ SOUND RULE: Tomer heard background music twice because a test tab autoplayed the video with sound. While
   testing, temporarily set `autoplay: 0` and remove `pl.playVideo();` in `onReady` (Theater.tsx), and put them back
   before committing. Close every test tab you open. Never leave a tab that can play sound.

### Standing rules from Tomer
- Show changes LOCALLY first (in his Chrome, localhost:3123). Commit to the test branch only.
- Never push to `main` or redeploy without his explicit OK in chat.
- "רק תבדוק" = investigate only, change nothing.

---

## 1. How the theater looked before 9.12
- Long ago (before 26.11) the theater was a dark navy stage with gold spotlight beams, haze, curtains and a vignette.
- On 26.11 that was retired for the "album" look: cream paper page (`#ebe4d5`), the video mounted like a printed photo
  (10px white mat + thin sepia line), sepia/brown palette, David serif font. The old dark classes are still in
  globals.css but forced off with `display:none !important`.
- So on 9.12 morning there was NO dimming at all. Above the video sat the line "מה עם ישראל נתן לעולם · 225 מעשים ·
  2,802 מקורות"; the deed title + story were under the video.

## 2. The requests, in order, and what was done

### 2.1 "The first video has no sound — fix it to always have sound"
Cause: browsers block sound on autoplay until the visitor has clicked/tapped the page once.
- `a3b8042` — try to play with sound when the browser allows; a tap ON the video (which lands inside YouTube's iframe)
  is caught through the window `blur` event and turns the sound on. Volume 40%.

### 2.2 "I don't want it to need a click. If it must, a big 'start watching' button with dimmed lights"
It must (no website can force sound). So:
- `ae57d46` — when the browser blocks sound, a dimmed "התחילו לצפות" curtain holds the first video; one tap starts it
  with sound. Detection is instant (a fresh AudioContext is "suspended" when sound is blocked), so the button is shown
  only to visitors who would otherwise get a silent video.
- `e8a7c56` — the "225 deeds" stats line moved from above the video to below the whole video block, so the screen and
  the deed title right under it sit higher and the whole title is visible (Tomer stressed: the title must stay
  directly under the video — it does).

### 2.3 "Dim more craftily around the box, a squarer button stuck to the box, scrolling down escapes the dimming"
- `0430bf3` — the curtain became a spotlight hugging the screen, with a square plate hanging from it; scrolling down
  fades the dimming away without starting the video.

### 2.4 "The button is ugly — use the aesthetics of huge companies; center it on the dimmed, unstarted video"
- `ef5c735` — "streaming-service" play plate (the Netflix / Apple TV+ / Disney+ convention: one solid light rectangle,
  slightly rounded, dark play glyph, no gradient), in the site's cream + sepia + David font, centered on the screen,
  the unstarted video visible but dimmed behind it. Class `.start-plate` in globals.css.

### 2.5 "Push live" → the production build failed (see section 0). `ba038cd` = an empty commit to retry; also failed.
Tomer: "are you breaking my website?" — No: a failed build never replaces the live site; it kept serving 9d51c75.
From then on: show locally first.

### 2.6 Local review #1 — "dim from the very start; the button disappears when I scroll; the dimming should fade
softly over one page of scrolling and come back when scrolling up"
- `26c884c` (test branch) — lights go down immediately with a fade-in, follow the scroll both ways, the button stays on
  the screen.

### 2.7 Local review #2 — "I hear music (stop it). I actually LIKE the dim light — keep it permanently. Light the title
and the description like a stage light over them. Keep it dim after pressing the button. When scrolling, the dimness
should be an AREA you walk in and out of, not the whole screen fading. Craftily and artistically."
- `53f648f` — a permanent dark "room" that is part of the page and scrolls with it:
  `.night-sky` (dark `#1a130c` + faint brown glow) behind the theater; `.night-exit` (a 360px gradient from dark to
  transparent) under it; `.stage-pool` (a big opaque cream ellipse + a trapezoid "beam") behind the title and story;
  `.rail-lamp` glows behind the side texts; `.step-lamp` glows behind the music button and the "all deeds" arrow; a
  `.night-header` dark overlay on the sticky header whose opacity followed how dark the room under it was.
- Music: was a test tab autoplaying; paused and closed.

### 2.8 Tomer's screenshot — "this looks awful, so many imperfections"
What was wrong with 53f648f (all confirmed and fixed):
1. The header overlay made the logo and buttons muddy and unreadable.
2. White smudges beside the arrows (rail-lamps on deeds with no side text).
3. Brown arrows vanishing into the dark.
4. The bright cream/white mat around the video looked like a cheap frame in a dark room.
5. The stage light was a lumpy opaque cream blob with hard edges, glued under the video.
6. The fade into the light page was cut off by the section's `overflow:hidden` → a hard horizontal line.

- `2e2639b` — cleanup: no header overlay; instead the header itself turns dark with cream text (CSS variable `--room`
  on `<html>`, 1 inside the room → 0 outside, `color-mix` in `.site-header` rules); lamps removed; light circular
  arrows; the video without the mat, with a soft warm spill of light around it; title/story in cream text with only a
  faint warm pool under them; music button and "all deeds" arrow moved inside the dark room in light styling; the exit
  fade shortened to 220px and fully inside the section (`EXIT = 220` in Theater.tsx must equal `.night-exit` height).

### 2.9 Tomer, end of 9.12 — "better, but still not good enough"
Specifically still bad: **the border between the dark section and the light section when scrolling.** The current
fade goes from near-black brown `#1a130c` to the paper `#ebe4d5` through a muddy grey-brown band. He also wants the
whole thing to look much more professional.

---

## 3. NEXT SESSION — what Tomer asked for (do it in this order)

1. **Research** (write findings to `THEATER-RESEARCH.md` next to this file):
   - How real cinematic / theater-like / museum websites do dark "screening room" sections and the move from a dark
     section into a light one: film studios and streamers (A24, MUBI, Criterion, Apple TV+, Netflix Tudum),
     museums and exhibitions (online exhibitions of the Israel Museum, Yad Vashem, Smithsonian, Google Arts & Culture
     stories), Apple product pages (they switch black ↔ white sections constantly), award-site (Awwwards) theater
     and storytelling sites.
   - Techniques + real code (GitHub, CodePen): CSS scroll-driven animations (`animation-timeline: view()`), GSAP
     ScrollTrigger background color tweens, "curtain"/"stage" transitions, spotlight follow, light-leak/grain,
     section dividers (a lit edge, a stage floor, a proscenium, a curtain hem, a horizon of light), `mix-blend-mode`.
   - The design library `C:\Users\tomer\open-design\` (read `CATALOG.md`, then the DESIGN.md of the dark/cinematic
     and the paper/editorial systems listed in section 0).
2. **Show Tomer 10 different directions** — each a real, rendered mockup (screenshot at the top of the page AND at the
   dark→light border), a name, one line on the idea, and how the transition between sections works. Make them
   genuinely different (e.g. a cinema auditorium; a museum gallery with a single picture light; a proscenium stage with
   a curtain hem as the divider; dusk-to-day sky; an Apple-style hard black/white cut with a lit edge; a projector beam
   that lands on the paper; a velvet rope / exhibition wall; a film strip edge; candle/menorah warmth; gallery-night
   with a light horizon). Keep the site's identity: Hebrew RTL, David serif, sepia/cream palette.
3. Tomer picks (or mixes). Build the pick on the test branch, test silently (sound rule!), show locally in his Chrome.
4. Only on his OK: merge to `main` and do the no-cache production redeploy (section 0).

## 4. Loose ends
- The dev server was stopped and `.env.local` deleted at the end of 9.12; follow "How to run it locally" to start again.
- Remote test branch `sound-fix-2026-12-09` can be deleted once merged.
- Pre-existing lint errors in Theater.tsx (~lines 101, 102, 134) are not from this work.

## 5. 9.12 evening — what was done after this handoff
- Research written to `THEATER-RESEARCH.md` (big brands cut dark→light hard; our 220px fade is mud because both
  colours are near-grey).
- `?look=0..12` on the home page switches the border design, with a floating switcher bar (only when `?look=` is in
  the address; `src/components/LookSwitcher.tsx` + `src/components/theater-looks.css`, marked "9.12 DIRECTIONS
  (temporary)"). Boards in `theater-directions/`.
- Tomer asked to mix 3 + 4 → look 11 (valance on top, side curtains, stage front with footlights) and look 12 (the
  curtain falls to the stage, gold hem, footlights). He said "this will do for now" — NOT yet made the default.
- The unstarted video is now clearly dimmed (overlay .66→.85) until "התחילו לצפות" / "Start watching" is pressed.
- Checked on a 390px phone (looks 11/12 tuned for phones) and the HE↔EN switch, live and after reload.
- Next: when Tomer picks 11 or 12, make it the default (move its CSS out of `html[data-look]`, delete the other
  looks + LookSwitcher), then his OK → merge to main + no-cache redeploy.

## 6. 9.12 night — look 13 is the default
- Tomer picked look 13 ("the full stage") and said "Yes, make 13 default".
- `src/components/theater-stage.css` replaces `theater-looks.css`; `LookSwitcher.tsx` and looks 0–12 are deleted, and `?look=` does nothing on the home page now. The museum page's own `?look=` is separate and untouched.
- The old `.night-exit` gradient is gone from globals.css; the header shading reads `--dark-end` (EXIT 48px).
- Textures: `public/theater/*.webp`; re-render with `scripts/render-theater.py`.
- The boards in `theater-directions/` still show all the directions for reference.
- NEXT, only with Tomer's OK: merge `sound-fix-2026-12-09` into main and do a no-cache Vercel redeploy.
- DONE 9.12 night (Tomer: "Yes, deploy it"): main fast-forwarded to 2fed847; the production build passed WITH the cache, so no no-cache redeploy was needed. The stage is live at https://maasei-israel.vercel.app (checked silently). Dev server stopped, .env.local deleted.
