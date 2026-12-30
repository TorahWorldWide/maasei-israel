"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { yearLabel, type CardEntry } from "@/lib/card";
import { entryCategories } from "@/lib/data";
import { useLang } from "@/components/LangProvider";
import { t, pick, categoryLabel } from "@/lib/i18n";
import CitationList from "./CitationList";

function normalizeVideoUrl(url: string): string {
  const ytMatch = url.match(
    /(?:youtube\.com\/watch\?v=|youtu\.be\/)([a-zA-Z0-9_-]+)/
  );
  if (ytMatch) return `https://www.youtube.com/embed/${ytMatch[1]}`;
  return url;
}

interface SlideshowProps {
  entries: CardEntry[];
  initialIndex?: number;
  onClose: () => void;
}

export default function Slideshow({
  entries,
  initialIndex = 0,
  onClose,
}: SlideshowProps) {
  const { lang } = useLang();
  const [index, setIndex] = useState(initialIndex);
  const touchStartX = useRef<number | null>(null);
  const entry = entries[index];

  const prev = useCallback(() => {
    setIndex((i) => (i === 0 ? entries.length - 1 : i - 1));
  }, [entries.length]);

  const next = useCallback(() => {
    setIndex((i) => (i === entries.length - 1 ? 0 : i + 1));
  }, [entries.length]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") next();
      if (e.key === "ArrowRight") prev();
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [prev, next, onClose]);

  const handleTouchStart = (e: React.TouchEvent) => {
    touchStartX.current = e.touches[0].clientX;
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    if (touchStartX.current === null) return;
    const dx = e.changedTouches[0].clientX - touchStartX.current;
    if (dx > 50) prev();
    else if (dx < -50) next();
    touchStartX.current = null;
  };

  if (!entry) return null;

  const embedUrl =
    entry.media_type === "video_embed" && entry.media_url
      ? normalizeVideoUrl(entry.media_url)
      : null;

  return (
    <div
      className="fixed inset-0 z-50 bg-blue-950 flex flex-col items-center overflow-y-auto py-16"
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
      role="dialog"
      aria-modal="true"
      aria-label={t(lang, "slideshowLabel")}
    >
      {/* Close */}
      <button
        onClick={onClose}
        aria-label={t(lang, "ariaClose")}
        className="fixed top-4 left-4 z-10 text-white/70 hover:text-white bg-white/10 hover:bg-white/20 rounded-full p-2.5 transition-colors"
      >
        <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
        </svg>
      </button>

      {/* Counter */}
      <div className="fixed top-5 right-5 text-white/50 text-sm tabular-nums z-10">
        {index + 1} / {entries.length}
      </div>

      {/* Content */}
      <div className="w-full max-w-4xl px-6 md:px-12 flex flex-col gap-6 my-auto">
        {/* Media */}
        {embedUrl ? (
          <div className="relative w-full aspect-video rounded-xl overflow-hidden bg-black">
            <iframe
              src={embedUrl}
              title={pick(lang, entry.title, entry.title_en)}
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
              className="absolute inset-0 w-full h-full border-0"
            />
          </div>
        ) : entry.media_url && entry.media_type === "video_upload" ? (
          <div className="relative w-full aspect-video rounded-xl overflow-hidden bg-black">
            <video
              src={entry.media_url}
              controls
              autoPlay
              playsInline
              className="absolute inset-0 w-full h-full object-contain"
            />
          </div>
        ) : entry.media_url && entry.media_type === "image" ? (
          <div className="relative w-full aspect-video rounded-xl overflow-hidden bg-black">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={entry.media_url}
              alt={pick(lang, entry.title, entry.title_en)}
              className="absolute inset-0 w-full h-full object-contain"
            />
          </div>
        ) : (
          <div className="relative w-full aspect-video rounded-xl overflow-hidden bg-blue-900/40 flex items-center justify-center">
            <svg
              viewBox="0 0 100 100"
              className="w-28 h-28 opacity-20"
              aria-hidden="true"
            >
              <polygon points="50,5 5,85 95,85" fill="none" stroke="white" strokeWidth="2" />
              <polygon points="50,95 95,15 5,15" fill="none" stroke="white" strokeWidth="2" />
            </svg>
          </div>
        )}

        {/* Text */}
        <div className="text-white text-center">
          <div className="flex items-center justify-center gap-3 mb-3 flex-wrap">
            {entryCategories(entry).map((cat) => (
              <span key={cat} className="text-xs bg-white/20 text-white/90 px-3 py-1 rounded-full">
                {categoryLabel(lang, cat)}
              </span>
            ))}
            {yearLabel(entry, lang) && (
              <span className="text-white/40 text-sm">{yearLabel(entry, lang)}</span>
            )}
          </div>
          <h2 className="text-2xl md:text-3xl font-bold mb-3 leading-snug">
            {pick(lang, entry.title, entry.title_en)}
          </h2>
          <p className="text-white/75 text-base md:text-lg leading-relaxed max-w-2xl mx-auto">
            {pick(lang, entry.description, entry.description_en)}
          </p>
          <a
            href={entry.source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 mt-4 text-sky-300 hover:text-sky-100 text-sm underline underline-offset-2 transition-colors"
          >
            <svg
              className="w-3.5 h-3.5"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
              />
            </svg>
            {t(lang, "source")}: {pick(lang, entry.source_label, entry.source_label_en) || entry.source_url}
          </a>
        </div>

        {/* Citations — the hard proof, each jumps to the exact spot in its source */}
        {entry.citations && entry.citations.length > 0 && (
          <div className="max-w-2xl mx-auto w-full">
            <div className="gold-rule mb-5" />
            <CitationList citations={entry.citations} />
          </div>
        )}
      </div>

      {/* Prev (RTL: right side = previous) */}
      <button
        onClick={prev}
        aria-label={t(lang, "ariaPrev")}
        className="absolute right-3 md:right-6 top-1/2 -translate-y-1/2 text-white/60 hover:text-white bg-white/10 hover:bg-white/20 rounded-full p-3 transition-colors"
      >
        <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
        </svg>
      </button>

      {/* Next (RTL: left side = next) */}
      <button
        onClick={next}
        aria-label={t(lang, "ariaNext")}
        className="absolute left-3 md:left-6 top-1/2 -translate-y-1/2 text-white/60 hover:text-white bg-white/10 hover:bg-white/20 rounded-full p-3 transition-colors"
      >
        <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
        </svg>
      </button>
    </div>
  );
}
