// Personal sign-off: the creator's name, one word per line (render with --props=<file.json> holding {"name": "Your Name"}).
// Clean Editorial: white, near-black type, one thin accent rule, calm letter-by-letter rise, long hold.
import React from "react";
import {AbsoluteFill, Easing, interpolate, useCurrentFrame} from "remotion";
import {brand} from "../brand";

export const NAME_SIGNATURE_FRAMES = 150; // 5 s

const FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif";
const out = Easing.bezier(0.16, 1, 0.3, 1);
const k = (f: number, a: number, b: number) =>
  interpolate(f, [a, b], [0, 1], {extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: out});

const Line: React.FC<{text: string; start: number; size: number; weight: number; spacing: number; color: string}> = (
  {text, start, size, weight, spacing, color}) => {
  const f = useCurrentFrame();
  return (
    <div style={{fontFamily: FONT, fontSize: size, fontWeight: weight, letterSpacing: spacing, color,
      overflow: "hidden", lineHeight: 1.15, paddingBottom: 4, whiteSpace: "pre"}}>
      {text.split("").map((ch, i) => {
        const p = k(f, start + i * 2.2, start + i * 2.2 + 16);
        return (
          <span key={i} style={{display: "inline-block", transform: `translateY(${(1 - p) * 110}%)`, opacity: p}}>
            {ch === " " ? " " : ch}
          </span>
        );
      })}
    </div>
  );
};

export const NameSignature: React.FC<{name?: string; cta?: string}> = ({name = "Your Name", cta = "Follow for more"}) => {
  const f = useCurrentFrame();
  const rule = k(f, 34, 58);
  return (
    <AbsoluteFill style={{background: "#FFFFFF", alignItems: "center", justifyContent: "center"}}>
      <div style={{display: "flex", flexDirection: "column", alignItems: "center", marginTop: -120}}>
        {name.toUpperCase().split(/\s+/).filter(Boolean).map((w, i) => (
          <Line key={i} text={w} start={6 + i * 8} size={150} weight={700} spacing={18} color="#111111" />
        ))}
        <div style={{width: 520 * rule, height: 5, background: brand.deepOlive, marginTop: 34}} />
        <div style={{marginTop: 34, fontFamily: FONT, fontSize: 46, color: "#6B6B6B", opacity: k(f, 60, 78),
          transform: `translateY(${(1 - k(f, 60, 78)) * 14}px)`}}>{cta}</div>
      </div>
    </AbsoluteFill>
  );
};
