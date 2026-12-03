// Generic building blocks for the stacked-explainer style. Brand comes from the plan (brands/<slug>/brand.json).
import React from "react";
import {AbsoluteFill, Easing, interpolate, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig} from "remotion";

export type Word = {t0: number; t1: number; w: string};
export type Brand = {
  name: string; font: string; logo_base: string;
  colors: Record<string, string>; logo: Record<string, string>;
};
/** Brand palette for graphics: every colour a template uses comes from brand.json (plug-and-play). */
export type Pal = {cream: string; paper: string; ink: string; cardDark: string; line: string; grain: string;
  muted: string; mid: string};
export type Theme = {
  dark: boolean; bg: string; fg: string; muted: string; accent: string; accentDeep: string;
  surface: string; problem: string; font: string; pal: Pal;
};

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
/** mix two #rrggbb colours: k=0 -> a, k=1 -> b */
export const blend = (a: string, b: string, k: number) =>
  "#" + hex(a).map((v, i) => Math.round(v + (hex(b)[i] - v) * k).toString(16).padStart(2, "0")).join("");

export const themeOf = (brand: Brand, name: string): Theme => {
  const c = brand.colors;
  const dark = name !== "light";
  return {
    dark, font: brand.font,
    bg: dark ? c.dark_bg : c.light_bg,
    fg: dark ? c.on_dark : c.on_light,
    muted: dark ? c.muted_on_dark : c.muted_on_light,
    accent: c.accent, accentDeep: c.accent_deep, problem: c.problem,
    surface: dark ? "rgba(245,241,232,0.06)" : c.surface_light,
    pal: {
      cream: c.light_bg, paper: c.surface_light, ink: c.dark_bg, line: c.muted_on_dark, muted: c.muted_on_light,
      cardDark: blend(c.dark_bg, c.light_bg, 0.07), grain: blend(c.surface_light, c.muted_on_dark, 0.5),
      mid: blend(c.muted_on_dark, c.muted_on_light, 0.35),
    },
  };
};

export const clamp = {extrapolateLeft: "clamp", extrapolateRight: "clamp"} as const;
export const useT = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  return f / fps;
};
/** 0->1 from second a to second b, eased. */
export const rampS = (t: number, a: number, b: number) =>
  interpolate(t, [a, b], [0, 1], {...clamp, easing: Easing.out(Easing.cubic)});

// Layout zones (1080 x 1920). Instagram/TikTok UI covers roughly the bottom 250 px and right edge.
export const Z = {
  titleY: 205, band: {y: 400, h: 760}, captionY: 1205,
  win: {x: 40, y: 1240, w: 1000, h: 562},
};

/** Backgrounds: dark = warm charcoal, dot texture, vignette, accent glow at the bottom.
 *  light = cream, faint halftone, grid that fades out toward the middle. */
export const Backdrop: React.FC<{th: Theme}> = ({th}) => (
  <AbsoluteFill style={{backgroundColor: th.bg}}>
    {th.dark ? (
      <>
        <AbsoluteFill style={{backgroundImage: "radial-gradient(rgba(245,241,232,0.07) 1.6px, transparent 1.8px)",
          backgroundSize: "22px 22px"}} />
        <AbsoluteFill style={{background: `radial-gradient(ellipse 120% 28% at 50% 104%, ${th.accent}88 0%, transparent 70%)`}} />
        <AbsoluteFill style={{background: "radial-gradient(ellipse 85% 70% at 50% 45%, transparent 55%, rgba(0,0,0,0.55) 100%)"}} />
      </>
    ) : (
      <>
        <AbsoluteFill style={{backgroundImage:
          "linear-gradient(rgba(28,26,23,0.07) 1.5px, transparent 1.5px), linear-gradient(90deg, rgba(28,26,23,0.07) 1.5px, transparent 1.5px)",
          backgroundSize: "90px 90px",
          WebkitMaskImage: "radial-gradient(ellipse 60% 45% at 50% 45%, transparent 30%, black 85%)"}} />
        <AbsoluteFill style={{backgroundImage: "radial-gradient(rgba(28,26,23,0.06) 1.2px, transparent 1.4px)",
          backgroundSize: "14px 14px", opacity: 0.6}} />
      </>
    )}
  </AbsoluteFill>
);

/** Top title: short line, emphasised phrase underlined in the accent colour. */
export const Title: React.FC<{text: string; emph?: string; th: Theme; start?: number; end?: number; onVideo?: boolean}> =
  ({text, emph, th, start = 0, end = 9999, onVideo}) => {
    const t = useT();
    if (!text) return null;
    const k = rampS(t, start, start + 0.25);
    const out = 1 - rampS(t, end - 0.12, end);
    const u = rampS(t, start + 0.2, start + 0.55);
    const i = emph ? text.toLowerCase().indexOf(emph.toLowerCase()) : -1;
    const parts = i >= 0 ? [text.slice(0, i), text.slice(i, i + emph!.length), text.slice(i + emph!.length)] : [text, "", ""];
    const color = onVideo ? "#FFFFFF" : th.fg;
    return (
      <div style={{position: "absolute", top: Z.titleY - 30, left: 60, right: 60, textAlign: "center",
        fontFamily: th.font, fontSize: 66, fontWeight: 800, lineHeight: 1.12, color, letterSpacing: -0.5,
        opacity: k * out, transform: `translateY(${(1 - k) * 16}px)`,
        textShadow: onVideo ? "0 3px 18px rgba(0,0,0,0.75)" : th.dark ? "0 0 22px rgba(245,241,232,0.25)" : "none"}}>
        {parts[0]}
        {parts[1] ? (
          <span style={{position: "relative", whiteSpace: "nowrap"}}>
            {parts[1]}
            <span style={{position: "absolute", left: 0, bottom: -6, height: 7, borderRadius: 4,
              width: `${u * 100}%`, background: th.accent, boxShadow: `0 0 14px ${th.accent}`}} />
          </span>
        ) : null}
        {parts[2]}
      </div>
    );
  };

/** Short caption chunks (<= 3 words); the word being spoken is tinted with the accent. */
export const Captions: React.FC<{words: Word[]; th: Theme; y: number; onVideo?: boolean}> = ({words, th, y, onVideo}) => {
  const t = useT();
  const chunks: Word[][] = [];
  let cur: Word[] = [];
  for (const w of words) {
    if (cur.length && (cur.length >= 3 || w.t0 - cur[cur.length - 1].t1 > 0.35)) {chunks.push(cur); cur = [];}
    cur.push(w);
    if (/[.?!,]$/.test(w.w)) {chunks.push(cur); cur = [];}
  }
  if (cur.length) chunks.push(cur);
  const idx = chunks.findIndex((c, i) => {
    const next = chunks[i + 1];
    const end = next && next[0].t0 - c[c.length - 1].t1 < 0.4 ? next[0].t0 : c[c.length - 1].t1 + 0.15;
    return t >= c[0].t0 - 0.05 && t < end;
  });
  if (idx < 0) return null;
  const c = chunks[idx];
  const pop = rampS(t, c[0].t0 - 0.05, c[0].t0 + 0.08);
  const base = onVideo ? "#FFFFFF" : th.fg;
  return (
    <div style={{position: "absolute", top: y, left: 40, right: 40, textAlign: "center", fontFamily: th.font,
      fontSize: onVideo ? 70 : 54, fontWeight: 800, color: base, transform: `scale(${0.9 + 0.1 * pop})`,
      textShadow: onVideo || th.dark ? "0 3px 14px rgba(0,0,0,0.8)" : "none"}}>
      {c.map((w, i) => {
        // active word: accent pill behind light text (readable on video, dark and light themes)
        const on = t >= w.t0 && t < w.t1 + 0.05;
        return (
          <React.Fragment key={i}>
            <span style={{color: on ? th.pal.cream : base, background: on ? th.accent : "transparent",
              borderRadius: 12, padding: "0 10px", textShadow: on ? "none" : undefined,
              boxShadow: on ? `0 0 18px ${th.accent}99` : undefined}}>
              {w.w.replace(/,$/, "")}
            </span>
            {i < c.length - 1 ? " " : ""}
          </React.Fragment>
        );
      })}
    </div>
  );
};

/** Rounded video window for the speaker (stacked layout). */
export const SpeakerWindow: React.FC<{clip: string; th: Theme; muted?: boolean}> = ({clip, th, muted}) => {
  const t = useT();
  const k = rampS(t, 0, 0.2);
  return (
    <div style={{position: "absolute", left: Z.win.x, top: Z.win.y, width: Z.win.w, height: Z.win.h, borderRadius: 22,
      overflow: "hidden", opacity: 0.6 + 0.4 * k,
      boxShadow: th.dark ? `0 0 0 2px ${th.accent}66, 0 18px 50px rgba(0,0,0,0.6)` : "0 14px 40px rgba(28,26,23,0.25)"}}>
      <OffthreadVideo src={staticFile(clip)} muted={muted} style={{width: "100%", height: "100%", objectFit: "cover"}} />
    </div>
  );
};

/** The visual band in the middle of the stacked layout: an SVG in band coordinates (1080 x 760). */
export const Band: React.FC<{children: React.ReactNode; full?: boolean}> = ({children, full}) => (
  <div style={{position: "absolute", left: 0, top: full ? 580 : Z.band.y, width: 1080, height: Z.band.h}}>
    <svg viewBox={`0 0 1080 ${Z.band.h}`} width={1080} height={Z.band.h} style={{overflow: "visible"}}>
      <defs>
        <filter id="glow" filterUnits="userSpaceOnUse" x={-200} y={-200} width={1480} height={1160}>
          <feGaussianBlur stdDeviation="6" result="b" />
          <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
        <filter id="shadow" filterUnits="userSpaceOnUse" x={-200} y={-200} width={1480} height={1160}>
          <feDropShadow dx="0" dy="8" stdDeviation="10" floodColor="#1C1A17" floodOpacity="0.22" />
        </filter>
      </defs>
      {children}
    </svg>
  </div>
);
