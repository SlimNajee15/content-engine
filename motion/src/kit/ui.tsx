// Shared motion pieces for hand-built graphics. Everything is drawn in one 1080x1920 SVG space.
// Keep the bottom ~560 px clear: burned-in captions sit there.
import React from "react";
import {AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from "remotion";
import {brand} from "../brand";

export const RED = "#C4523C"; // conflict / cost only

export const clamp = {extrapolateLeft: "clamp", extrapolateRight: "clamp"} as const;

/** 0 -> 1 between frames a and b with an ease-out. */
export const ramp = (f: number, a: number, b: number) =>
  interpolate(f, [a, b], [0, 1], {...clamp, easing: Easing.out(Easing.cubic)});

export const useSpringAt = (delay: number) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  return spring({frame: frame - delay, fps, config: {damping: 200}});
};

/** Dark warm field, olive glow along the bottom, slow dust. */
export const Stage: React.FC<{children: React.ReactNode}> = ({children}) => {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const dust = Array.from({length: 36}, (_, i) => {
    const r = (n: number) => (Math.sin(i * 999 + n * 77.7) + 1) / 2;
    const y = (((r(2) * height - frame * (0.3 + r(3) * 0.6)) % height) + height) % height;
    return {x: r(1) * width, y, s: 2 + r(4) * 3, o: 0.12 + r(5) * 0.25};
  });
  return (
    <AbsoluteFill style={{backgroundColor: brand.charcoal, fontFamily: brand.font}}>
      <AbsoluteFill style={{background: `radial-gradient(ellipse 120% 30% at 50% 104%, ${brand.olive}99 0%, transparent 70%)`}} />
      <AbsoluteFill style={{background: `radial-gradient(ellipse 70% 45% at 50% 38%, ${brand.deepOlive}40 0%, transparent 75%)`}} />
      {dust.map((d, i) => (
        <div key={i} style={{position: "absolute", left: d.x, top: d.y, width: d.s, height: d.s,
          borderRadius: "50%", background: brand.cream, opacity: d.o}} />
      ))}
      <AbsoluteFill>
        <svg viewBox="0 0 1080 1920" width={1080} height={1920}>
          <defs>
            {/* userSpaceOnUse: glow also works on perfectly straight lines (zero-width boxes) */}
            <filter id="glow" filterUnits="userSpaceOnUse" x={0} y={0} width={1080} height={1920}>
              <feGaussianBlur stdDeviation="7" result="b" />
              <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
            <filter id="softglow" filterUnits="userSpaceOnUse" x={0} y={0} width={1080} height={1920}>
              <feGaussianBlur stdDeviation="16" result="b" />
              <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
          </defs>
          {children}
        </svg>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/** Small uppercase label. */
export const Kicker: React.FC<{x?: number; y: number; text: string; o?: number; color?: string}> =
  ({x = 540, y, text, o = 1, color = brand.divider}) => (
    <text x={x} y={y} textAnchor="middle" fill={color} opacity={o} fontSize={40} fontWeight={600}
      letterSpacing={7} style={{fontFamily: brand.font}}>{text}</text>
  );

/** Two-line hierarchy: bold glowing line, light line under it. */
export const TwoLine: React.FC<{y: number; a: string; b?: string; o?: number; size?: number}> =
  ({y, a, b, o = 1, size = 84}) => (
    <g opacity={o} style={{fontFamily: brand.font}}>
      <text x={540} y={y} textAnchor="middle" fill={brand.cream} fontSize={size} fontWeight={800}
        filter="url(#glow)">{a}</text>
      {b ? <text x={540} y={y + size * 0.85} textAnchor="middle" fill={brand.divider}
        fontSize={size * 0.68} fontWeight={300}>{b}</text> : null}
    </g>
  );

/** Glass card: olive edge glow on a dark olive tint. */
export const Card: React.FC<{x: number; y: number; w: number; h: number; o?: number; edge?: string}> =
  ({x, y, w, h, o = 1, edge = brand.olive}) => (
    <g opacity={o}>
      <rect x={x} y={y} width={w} height={h} rx={30} fill={brand.deepOlive} fillOpacity={0.35}
        stroke={edge} strokeWidth={4} filter="url(#glow)" />
      <rect x={x + 3} y={y + 3} width={w - 6} height={h * 0.45} rx={27} fill={brand.cream} fillOpacity={0.04} />
    </g>
  );

/** Jigsaw piece, 220 x 220 body with tabs top/right and sockets bottom/left; cream with wood grain. */
export const PIECE =
  "M0 0 H80 C80 -35 140 -35 140 0 H220 V80 C255 80 255 140 220 140 V220 H140 C140 185 80 185 80 220 H0 V140 C35 140 35 80 0 80 Z";

export const Piece: React.FC<{id: string; x: number; y: number; label: string; rot?: number; s?: number; o?: number;
  glow?: boolean}> = ({id, x, y, label, rot = 0, s = 1, o = 1, glow = false}) => (
  <g transform={`translate(${x} ${y}) rotate(${rot} 110 110) scale(${s})`} opacity={o}>
    <clipPath id={`clip-${id}`}><path d={PIECE} /></clipPath>
    <path d={PIECE} fill={brand.cream} stroke={glow ? brand.olive : brand.warmGray} strokeWidth={glow ? 6 : 2}
      filter={glow ? "url(#softglow)" : undefined} />
    <g clipPath={`url(#clip-${id})`} stroke={brand.divider} strokeWidth={3} fill="none" opacity={0.9}>
      {[20, 55, 95, 130, 170, 200].map((yy, i) => (
        <path key={i} d={`M-40 ${yy} C 40 ${yy - 14 + i * 3}, 140 ${yy + 16 - i * 2}, 260 ${yy - 6}`} />
      ))}
    </g>
    <text x={110} y={124} textAnchor="middle" fill={brand.charcoal} fontSize={label.length > 6 ? 31 : 42}
      fontWeight={800} style={{fontFamily: brand.font}}>{label}</text>
  </g>
);
