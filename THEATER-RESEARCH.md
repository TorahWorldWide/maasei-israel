# Theater research: dark "screening room" sections and the move into a light page (9.12.2026, evening)

Follows section 3.1 of `THEATER-HANDOFF.md`. Sources: live pages inspected in a browser (computed CSS read on
9.12, marked **[live]**), linked articles and code, and Tomer's design library `C:\Users\tomer\open-design`.

---

## 1. The finding that matters most

**No big brand uses a long dark-to-light gradient band.** Apple, A24, MUBI, Criterion, Netflix Tudum, MoMA and the
Rijksmuseum all put a **hard edge** between a dark section and a light one. Gradients appear only:
- between two almost identical tones (Apple `#fff → #f5f5f7`);
- *inside* the dark block, to dissolve a picture into that block's own colour (Netflix, Rijksmuseum);
- as eased text scrims over photos.

The design library says the same thing in its own words:
- **apple**: "binary section rhythm: deep black scenes alternating with pale neutral fields"; "section transitions
  rely more on surface changes than decorative separators"; no decorative gradients.
- **ferrari**: "chiaroscuro rhythm, darkness yielding to light"; "no explicit gradients"; depth comes from "the binary
  contrast between black and white surfaces".
- **bugatti**, **runwayml**: "Gradient system: none."
- **kami** and **warm-editorial**, the paper systems closest to our album look: gradient-free; "no gradients".

## 2. Why our current border looks muddy (measured)

The border today is a 220px `linear-gradient(#1a130c → transparent)` over the paper `#ebe4d5`.
- Both end colours are almost grey. In OKLab saturation, `#1a130c` is 0.018 and `#ebe4d5` is 0.021.
- Every route between two near-greys crosses about 100px of mid-tone taupe. The midpoint is `#827c70`: brightness
  0.59, saturation 0.019. That taupe is the "grey-brown mud".
- Switching to `linear-gradient(in oklch, …)` **does not fix it**. The OKLab midpoint `#7a7267` is just as grey. A
  better colour space only helps between two *saturated* colours.
- A plain two-stop ramp also shows a crease where it starts and where it ends (Larsen, "Easing Linear Gradients").
- Contrast: in the middle of the band, neither cream text nor dark text reaches 4.5:1. A band that is half-way bright
  fails both kinds of text.

**What actually fixes it** (any one of these):
- a hard cut;
- a cut with a drawn element on it (a line of light, a hem, a paper edge, a stage lip);
- a ramp that passes through a *saturated* warm amber, eased, with film grain;
- or no band at all: the whole window changes colour as you scroll, so no frame ever shows a band.

## 3. What each real site does

| Site | Dark ↔ light border | Detail |
|---|---|---|
| **Apple** AirPods Pro [live] | Hard colour stop | `linear-gradient(#f5f5f7 85%, #000 0)`: a hard stop, with a full-bleed photo laid across the split so the photo carries the eye |
| **Apple** iPad Pro [live] | Hard edges | `#000` / `#161617` sections; the nav goes dark through a body class |
| **A24** [live] | Hard edges + sticky stacking | `.theme--light` `#fff` / `.theme--dark` `#0e0e0d`; hero slides are `position:sticky; top:0`, and the next one slides over; nav text tweens `color .25s` |
| **MUBI** [live] | Hard cut | Full-bleed stills, then a white block; "rejects gradient washes" |
| **Criterion** [live] | Hard edges | 100vh full-bleed features on `#252525`; fixed dark header |
| **Netflix Tudum** [live] | Hard top and bottom edges on a 700px black band | Gradients only *inside* the band: `mask-image` fades the photo into its own black |
| **Rijksmuseum** [live] | Hard edges | Eased text scrim with many stops, hand-built |
| **MoMA** [live] | Hard edges | white → black → `#eee` → `#444`, no gradients |
| **Google Arts & Culture** stories | Fade, wipe or direct cut between full-screen slides | No gradient seam is offered at all |

Yad Vashem and the Israel Museum online exhibitions had no inspectable documentation of their seams.

## 4. Techniques, with code

- **CSS scroll-driven animations**: `animation-timeline: view() | scroll()` + `animation-range: entry … exit …`.
  Chrome 115+, Safari 26, Firefox 159. Feature-detect with
  `@supports ((animation-timeline: scroll()) and (animation-range: 0% 100%))`; animate only transform/opacity.
  - https://developer.chrome.com/docs/modern-web-guidance/guides/ui-behaviors/scrollytelling
  - https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Scroll-driven_animations/Timeline_range_names
  - https://webkit.org/blog/17101/a-guide-to-scroll-driven-animations-with-just-css/
- **Whole-window colour tween (GSAP ScrollTrigger)**: one trigger per section, tween `body` background
  (`immediateRender:false`).
  - https://codepen.io/degenta/pen/VwMmmva
  - Cheaper than repainting `background-color` every frame: cross-fade the opacity of a fixed cream layer.
- **Curtain / sticky stacking**: the dark section is sticky and the next section slides over it. In production at A24.
  - https://codeshack.io/smooth-sticky-section-reveal-css/
  - https://codepen.io/bramus/pen/powOWyr
  - https://codyhouse.co/tutorials/revealing-hero-effect
- **clip-path / mask reveals**:
  - https://emilkowal.ski/ui/the-magic-of-clip-path
  - https://ishadeed.com/article/clip-path/
  - Codrops SVG mask transitions
- **Easing gradients ("scrim")**: Larsen's 13-stop curve (alpha 1, .738@19%, .541@34%, .382@47%, .278@56.5%,
  .194@65%, .126@73%, .075@80.2%, .042@86.1%, .021@91%, .008@95.2%, .002@98.2%, 0).
  - https://css-tricks.com/easing-linear-gradients/
  - https://larsenwork.com/easing-gradients
- **Banding and grain**: browsers do not dither gradients. An SVG `feTurbulence` noise tile at 3–14% opacity with
  `mix-blend-mode: overlay` hides banding, and it suits a film / sepia identity.
  - https://frontendmasters.com/blog/grainy-gradients/
- **Header crossing the border**: section `data-theme` + IntersectionObserver, or a CSS `scroll-state()` query.
  Tween only `color`, about 0.25s; never walk the header background through mud.
  - https://smashingmagazine.com/2021/07/dynamic-header-intersection-observer

## 5. Rules of thumb we will follow

1. **The default is a hard cut**, or a cut with one drawn object on it. Never a 100–300px dark-to-light band.
2. If anything fades, it is the **content fading into the room's own colour**, before the cut.
3. If a ramp is used at all, it must:
   - run through a *saturated* amber (oklch chroma about 0.06+);
   - be eased;
   - carry grain;
   - be either very short or long enough (about a whole screen) to read as a sky.
4. **Header**: flips within about 48px of scroll at the edge (it now uses `--room`, EXIT 48 instead of 220).
5. **Motion** respects `prefers-reduced-motion` (fall back to the static cut). Only transform and opacity animate.
6. **Contrast**: text never sits on a mid-tone band.

## 6. The ten directions that came out of this

These are built on the real page as `?look=1..10`. Screenshots are in `theater-directions/`.

| # | Name | Border |
|---|---|---|
| 1 | Apple cut | Hard edge, nothing between; the room a touch deeper |
| 2 | Lit horizon | Hard edge drawn as a thin line of warm light, with a faint bloom above and below |
| 3 | Curtain hem | The room ends in a velvet valance with a scalloped hem and gold piping; side curtains frame the room |
| 4 | Stage lip | The room ends at the wooden front edge of a stage with footlights; light falls onto the paper |
| 5 | Paper rises | The paper page is a sheet with rounded top corners that slides up over the room (A24-style stacking) |
| 6 | Dusk to dawn | A one-screen sky that goes night → amber → day, in OKLab, with film grain (the only ramp, done properly) |
| 7 | Projector beam | A faint beam falls from above, and the paper enters as a lit dome where it lands |
| 8 | Film edge | The room ends in a strip of film (sprocket holes); a strip also frames the top |
| 9 | Deckle edge | A sheet of handmade album paper with a torn edge is laid over the dark table |
| 10 | Room lights up | No line at all: the whole window turns from dark to paper as the border crosses the middle of the screen |
