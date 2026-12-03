// The whole video from one plan (projects/<slug>/plan.json, built by `python -m indexer.plan`).
import React from "react";
import {AbsoluteFill, Audio, CalculateMetadataFunction, interpolate, OffthreadVideo, Sequence, Series, staticFile,
  useCurrentFrame, useVideoConfig} from "remotion";
import {Backdrop, Brand, Captions, SpeakerWindow, themeOf, Title, useT, Word, Z} from "./core";
import {TEMPLATES} from "./templates";

type Layout = "stacked" | "aroll" | "twoshot" | "cover" | "card";
type Scene = {
  id: number; layout: Layout; theme: string; dur: number;
  title: {text: string; emph: string}; title_at?: number; title_swap?: {at: number; text: string; emph: string};
  visual: {template: string; params: Record<string, any>} | null;
  words: Word[]; clip: string | null; broll: {clip: string; dur: number} | null;
  // beats: jump between the person full screen and the graphic, timed to words (built by indexer.plan)
  full?: {layout: "aroll" | "twoshot"; clip: string}; beats?: {t: number; mode: "full" | "visual" | "cover"}[];
  // cover: his voice over full-screen b-roll (plays) or over the graphic full screen
  cover?: {clip: string; from: number; dur: number}[];
  cold_open?: boolean; // a later line played first; the plan's `flashes` mark the jump back
};
export type Plan = {
  slug: string; fps: number; width: number; height: number; total_frames: number;
  brand: Brand; scenes: Scene[]; cues: {t: number; sfx: string; vol: number}[];
  flashes?: number[]; // seconds: cold open -> story (toolbox: Cold open)
};

/** Cold open -> story: a quick, warm, overexposed flash that reads as "jump back". Peaks on the cut. */
const FLASH_IN = 0.14, FLASH_OUT = 0.22;
const Flash: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = f / fps;
  const a = t < FLASH_IN ? interpolate(t, [0, FLASH_IN], [0, 0.92])
    : interpolate(t, [FLASH_IN, FLASH_IN + FLASH_OUT], [0.92, 0], {extrapolateRight: "clamp"});
  return (
    <AbsoluteFill style={{pointerEvents: "none", opacity: a, mixBlendMode: "screen",
      background: "radial-gradient(circle at 50% 45%, #FFFFFF 0%, #FFF3DE 45%, #FFD9A8 100%)"}} />
  );
};

const frames = (s: number, fps: number) => Math.max(1, Math.round(s * fps));

export const calcEdit: CalculateMetadataFunction<Plan> = ({props}) => ({
  durationInFrames: props.scenes ? props.scenes.reduce((n, s) => n + frames(s.dur, props.fps), 0) : 30,
  fps: props.fps ?? 30, width: props.width ?? 1080, height: props.height ?? 1920,
});

/** Which look is on screen now, and how many full-screen stretches came before (for the punch-in). */
const beatAt = (s: Scene, t: number) => {
  if (!s.beats || !s.full) return {layout: s.layout, clip: s.clip, nFull: 0};
  let mode = s.beats[0].mode, nFull = 0;
  for (const b of s.beats) {
    if (t + 1e-6 < b.t) break;
    mode = b.mode;
    if (b.mode === "full") nFull++;
  }
  if (mode === "cover") return {layout: "cover" as Layout, clip: null, nFull};
  return mode === "full" ? {layout: s.full.layout as Layout, clip: s.full.clip, nFull} : {layout: s.layout, clip: s.clip, nFull};
};

const SceneView: React.FC<{s: Scene; brand: Brand}> = ({s, brand}) => {
  const t = useT();
  const th = themeOf(brand, s.theme);
  const Vis = s.visual ? TEMPLATES[s.visual.template] : null;
  const swapAt = s.title_swap?.at ?? 9999;
  const beats = !!(s.beats && s.full);
  const now = beatAt(s, t);
  const lay = now.layout;
  const aroll = lay === "aroll";
  // jump-cut feel: every second full-screen stretch is punched in a little
  const zoom = beats && (lay === "aroll" || lay === "twoshot") && now.nFull % 2 === 0 ? 1.08 : 1;
  const vid = (clip: string) => (
    <OffthreadVideo src={staticFile(clip)} muted={beats}
      style={{width: "100%", height: "100%", objectFit: "cover", transform: `scale(${zoom})`}} />
  );
  return (
    <AbsoluteFill style={{fontFamily: th.font}}>
      <Backdrop th={th} />
      {/* with beats the two looks are separate clips of the same take: video muted, one audio track */}
      {(beats || s.layout === "cover") && s.clip ? <Audio src={staticFile(s.clip)} /> : null}
      {lay === "cover" && s.cover && s.cover.length ? (
        <AbsoluteFill style={{overflow: "hidden"}}>
          {s.cover.map((c, i) => (
            <Sequence key={i} from={frames(c.from, 30)} durationInFrames={frames(c.dur, 30)} layout="none">
              <AbsoluteFill><OffthreadVideo src={staticFile(c.clip)} muted
                style={{width: "100%", height: "100%", objectFit: "cover"}} /></AbsoluteFill>
            </Sequence>
          ))}
          <AbsoluteFill style={{background: "linear-gradient(rgba(0,0,0,0.45) 0%, transparent 24%, transparent 62%, rgba(0,0,0,0.45) 100%)"}} />
        </AbsoluteFill>
      ) : null}
      {aroll && now.clip ? (
        // must be positioned (AbsoluteFill), or the positioned backdrop paints over it
        <AbsoluteFill style={{overflow: "hidden"}}>
          {vid(now.clip)}
          <AbsoluteFill style={{background: "linear-gradient(rgba(0,0,0,0.55) 0%, transparent 26%, transparent 60%, rgba(0,0,0,0.45) 100%)"}} />
        </AbsoluteFill>
      ) : null}
      {lay === "twoshot" && now.clip ? (
        // two people side by side: big square shot (a 9:16 crop would cut one of them out)
        <div style={{position: "absolute", left: 0, top: 420, width: 1080, height: 1080, overflow: "hidden",
          boxShadow: `0 0 0 2px ${th.accent}80`}}>
          {vid(now.clip)}
        </div>
      ) : null}
      {lay === "stacked" && now.clip ? <SpeakerWindow clip={now.clip} th={th} muted={beats} /> : null}
      {Vis && (lay === "stacked" || lay === "card" || (lay === "cover" && !(s.cover && s.cover.length))) ?
        <Vis p={s.visual!.params} th={th} brand={brand} /> : null}
      <Title text={s.title.text} emph={s.title.emph} th={th} start={s.title_at ?? 0} end={swapAt} onVideo={aroll} />
      {s.title_swap ? <Title text={s.title_swap.text} emph={s.title_swap.emph} th={th} start={swapAt} onVideo={aroll} /> : null}
      {s.words.length ? <Captions words={s.words} th={th}
        y={aroll ? 1290 : lay === "twoshot" ? 1540 : Z.captionY - 60} onVideo={aroll} /> : null}
      {s.broll ? (
        <Sequence durationInFrames={frames(s.broll.dur, 30)}>
          <OffthreadVideo src={staticFile(s.broll.clip)} muted style={{width: "100%", height: "100%", objectFit: "cover"}} />
        </Sequence>
      ) : null}
    </AbsoluteFill>
  );
};

export const Edit: React.FC<Plan> = (plan) => (
  <AbsoluteFill style={{backgroundColor: "#000"}}>
    <Series>
      {plan.scenes.map((s) => (
        <Series.Sequence key={s.id} durationInFrames={frames(s.dur, plan.fps)}>
          <SceneView s={s} brand={plan.brand} />
        </Series.Sequence>
      ))}
    </Series>
    {(plan.flashes ?? []).map((t, i) => (
      <Sequence key={`f${i}`} from={Math.max(0, Math.round((t - FLASH_IN) * plan.fps))}
        durationInFrames={Math.round((FLASH_IN + FLASH_OUT) * plan.fps) + 1}>
        <Flash />
      </Sequence>
    ))}
    {plan.cues.map((c, i) => (
      <Sequence key={i} from={Math.round(c.t * plan.fps)} durationInFrames={plan.fps * 2}>
        <Audio src={staticFile(`sfx/${c.sfx}.wav`)} volume={c.vol} />
      </Sequence>
    ))}
  </AbsoluteFill>
);
