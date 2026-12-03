// Reusable visual templates. All times in params are SECONDS FROM SCENE START.
// They draw in band coordinates (1080 x 760). Add new templates here and register them in TEMPLATES.
import React from "react";
import {OffthreadVideo, Sequence, staticFile} from "remotion";
import {Band, Brand, rampS, Theme, useT} from "./core";

type P = Record<string, any>;
type TProps = {p: P; th: Theme; brand: Brand};
const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const hash = (i: number) => (Math.sin(i * 12.9898) * 43758.5453) % 1;

// ------------------------------------------------------------------ puzzle piece
const PIECE =
  "M0 0 H80 C80 -35 140 -35 140 0 H220 V80 C255 80 255 140 220 140 V220 H140 C140 185 80 185 80 220 H0 V140 C35 140 35 80 0 80 Z";

const Piece: React.FC<{id: string; x: number; y: number; label?: string; rot?: number; s?: number; o?: number;
  th: Theme; hot?: boolean}> = ({id, x, y, label, rot = 0, s = 1, o = 1, th, hot}) => {
  const fill = th.dark ? th.pal.cream : th.pal.paper;
  const grain = th.dark ? th.pal.line : th.pal.grain;
  return (
    <g transform={`translate(${x} ${y}) rotate(${rot} ${110 * s} ${110 * s}) scale(${s})`} opacity={o}
      filter={th.dark ? undefined : "url(#shadow)"}>
      <clipPath id={`c-${id}`}><path d={PIECE} /></clipPath>
      <path d={PIECE} fill={fill} stroke={hot ? th.accent : th.dark ? th.pal.muted : th.pal.mid} strokeWidth={hot ? 7 : 2} />
      <g clipPath={`url(#c-${id})`} stroke={grain} strokeWidth={3} fill="none">
        {[20, 55, 95, 130, 170, 200].map((yy, i) => (
          <path key={i} d={`M-40 ${yy} C 40 ${yy - 14 + i * 3}, 140 ${yy + 16 - i * 2}, 260 ${yy - 6}`} />
        ))}
      </g>
      {label ? <text x={110} y={124} textAnchor="middle" fill={th.pal.ink} fontSize={label.length > 6 ? 31 : 42}
        fontWeight={800} style={{fontFamily: th.font}}>{label}</text> : null}
    </g>
  );
};

/** Pieces: labelled pieces fly in; optional arrange into a grid (placed, not assembled);
 *  optional multiply into a field of many pieces ("thousands of things"); optional caption. */
export const Pieces: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const labels: string[] = p.labels ?? [];
  const at = p.at ?? 0;
  const grid: [number, number][] = [[130, 150], [430, 150], [730, 150], [130, 450], [430, 450], [730, 450]];
  const scatter: [number, number, number][] = [[170, 180, -18], [640, 110, 14], [420, 300, -6],
    [110, 460, 24], [700, 430, -15], [400, 540, 9]];
  const arrange = p.arrange_at !== undefined ? rampS(t, p.arrange_at, p.arrange_at + 0.8) : 0;
  const mult = p.multiply_at !== undefined ? rampS(t, p.multiply_at, p.multiply_at + 0.4) : 0;
  return (
    <Band>
      {labels.map((label, i) => {
        // pop in where they land (never fly across the speaker window)
        const arrive = rampS(t, at + i * 0.17, at + i * 0.17 + 0.35);
        const [sx, sy, sr] = scatter[i % 6];
        const [gx, gy] = grid[i % 6];
        const drift = arrange < 1 ? Math.sin(t * 1.6 + i) * 10 * (1 - arrange) : 0;
        const sc = 0.5 + 0.5 * arrive;
        const x = mix(sx, gx, arrange) + drift + 110 * (1 - sc);
        const y = mix(sy, gy, arrange) + Math.sin(t * 2 + i) * 4 + 110 * (1 - sc);
        const rot = mix(mix(sr * 2, sr + Math.sin(t + i) * 4, arrive), 0, arrange);
        return <Piece key={i} id={`pc${i}`} x={x} y={y} rot={rot} s={sc} label={label} th={th}
          o={arrive * (1 - 0.85 * mult)} />;
      })}
      {p.multiply_at !== undefined && Array.from({length: 96}, (_, k) => {
        const col = k % 12, row = Math.floor(k / 12);
        const d = Math.abs(hash(k)) * 1.3;
        const pop = rampS(t, p.multiply_at + d, p.multiply_at + d + 0.25);
        return <Piece key={`m${k}`} id={`m${k}`} x={20 + col * 86 + (row % 2) * 20} y={40 + row * 82} s={0.27}
          rot={(hash(k + 5) - 0.5) * 30} th={th} o={pop} />;
      })}
      {p.caption ? (
        <text x={540} y={735} textAnchor="middle" fill={th.fg} fontSize={52} fontWeight={800}
          opacity={rampS(t, p.caption_at ?? 0, (p.caption_at ?? 0) + 0.3)} style={{fontFamily: th.font}}>{p.caption}</text>
      ) : null}
    </Band>
  );
};

/** StackHouse: a house builds phase by phase (one per step time), then a hidden block below the
 *  foundation is revealed (e.g. "-10 Planning") and linked up to a later step (e.g. "15 Lighting"). */
export const StackHouse: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const st: number[] = p.step_times ?? [0.2, 0.6, 1.0, 1.4];
  const steps: string[] = p.steps ?? ["Foundation", "Framing", "Roof", "Finishes"];
  const k = st.map((s) => rampS(t, s, s + 0.3));
  const dy = (i: number) => (1 - k[i]) * -50;
  const rev = p.reveal_at !== undefined ? rampS(t, p.reveal_at, p.reveal_at + 0.35) : 0;
  const link = p.link_at !== undefined ? rampS(t, p.link_at, p.link_at + 0.3) : 0;
  const arrow = p.link_at !== undefined ? rampS(t, p.link_at + 0.2, p.link_at + 1.0) : 0;
  const line = th.dark ? th.pal.cream : th.pal.ink;
  const label = (y: number, n: string, txt: string, o: number, hot = false) => (
    <g opacity={o} style={{fontFamily: th.font}}>
      <text x={820} y={y} fill={th.accent} fontSize={40} fontWeight={800}>{n}</text>
      <text x={846 + n.length * 24} y={y} fill={hot ? th.fg : th.muted} fontSize={36} fontWeight={700}>{txt}</text>
    </g>
  );
  const dim = 1 - 0.55 * rev;
  return (
    <Band>
      <line x1={110} x2={970} y1={520} y2={520} stroke={th.muted} strokeWidth={4} />
      {Array.from({length: 18}, (_, i) => (
        <line key={i} x1={130 + i * 48} x2={110 + i * 48} y1={532} y2={558} stroke={th.muted} strokeWidth={2} opacity={0.5} />
      ))}
      <g opacity={k[0]} transform={`translate(0 ${dy(0)})`}><rect x={290} y={470} width={500} height={50} fill={th.muted} /></g>
      <g opacity={k[1]} transform={`translate(0 ${dy(1)})`}>
        <rect x={310} y={270} width={460} height={200} fill="none" stroke={line} strokeWidth={6} />
        {Array.from({length: 9}, (_, i) => (
          <line key={i} x1={356 + i * 46} x2={356 + i * 46} y1={270} y2={470} stroke={th.muted} strokeWidth={3} opacity={0.5} />
        ))}
      </g>
      <g opacity={k[2]} transform={`translate(0 ${dy(2)})`}>
        <polygon points="280,275 540,95 800,275" fill={th.accent} stroke={line} strokeWidth={5} />
      </g>
      <g opacity={k[3]} transform={`translate(0 ${dy(3)})`}>
        <rect x={350} y={320} width={100} height={100} fill={th.dark ? th.pal.cream : th.pal.paper} stroke={line} strokeWidth={3} />
        <rect x={630} y={320} width={100} height={100} fill={th.dark ? th.pal.cream : th.pal.paper} stroke={line} strokeWidth={3} />
        <rect x={495} y={360} width={90} height={110} fill={th.accentDeep} stroke={line} strokeWidth={4} />
      </g>
      {label(507, "1", steps[0], k[0] * dim)}
      {label(400, "2", steps[1], k[1] * dim)}
      {label(215, "3", steps[2], k[2] * dim)}
      {label(450, "4", steps[3], k[3] * dim)}
      <g opacity={rev} transform={`translate(0 ${(1 - rev) * 30})`}>
        <rect x={290} y={600} width={500} height={92} rx={20} fill={th.accentDeep} stroke={th.accent} strokeWidth={5} filter="url(#glow)" />
        <text x={540} y={661} textAnchor="middle" fill={th.pal.cream} fontSize={48} fontWeight={800}
          style={{fontFamily: th.font}}>{p.reveal_label ?? "−10  Planning"}</text>
      </g>
      {(() => {
        // optional break_at: "do something wrong on one, it makes 15 off" -> step 15 knocked out of place, red
        const br = p.break_at !== undefined ? rampS(t, p.break_at, p.break_at + 0.35) : 0;
        const shake = br > 0 && br < 1 ? Math.sin(t * 60) * 6 : 0;
        return (
          <g opacity={link} transform={`translate(${br * 46 + shake} ${br * 18}) rotate(${br * 8} 540 295)`}>
            <circle cx={540} cy={295} r={17} fill={br > 0.5 ? th.problem : th.dark ? th.pal.cream : th.accent} filter="url(#glow)" />
            {label(300, "15", br > 0.5 ? (p.break_label ?? "Off") : (p.link_label ?? "Lighting"), 1, true)}
          </g>
        );
      })()}
      <clipPath id="sh-arrow"><rect x={500} y={598 - 280 * arrow} width={80} height={280 * arrow + 4} /></clipPath>
      <g clipPath="url(#sh-arrow)">
        <line x1={540} x2={540} y1={598} y2={330} stroke={th.accent} strokeWidth={6} strokeDasharray="16 12" filter="url(#glow)" />
      </g>
      <polygon points="522,340 540,312 558,340" fill={th.accent} opacity={arrow > 0.95 ? 1 : 0} />
    </Band>
  );
};

/** Ceiling: top-down ceiling plan; cans centred between beams; a truss slides in and hits a can
 *  (hit_at), then gets cut out (cut_at). */
export const Ceiling: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0;
  const X = 240, Y = 60, S = 600;
  const beams = [150, 300, 450];
  const cols = [75, 225, 375, 525], rows = [150, 300, 450];
  const hit = p.hit_at ?? at + 1.5;
  const cut = p.cut_at ?? hit + 1.5;
  const trussY = mix(-760, 0, rampS(t, hit - 0.45, hit));
  const cutK = rampS(t, cut, cut + 0.35);
  const tx = X + 225;
  const line = th.dark ? th.pal.cream : th.pal.ink;
  return (
    <Band>
      <rect x={X} y={Y} width={S} height={S} rx={20} fill={th.dark ? "none" : th.pal.paper} stroke={line}
        strokeOpacity={0.4} strokeWidth={3} filter={th.dark ? undefined : "url(#shadow)"}
        strokeDasharray={2400} strokeDashoffset={(1 - rampS(t, at, at + 0.6)) * 2400} />
      {beams.map((b, i) => (
        <rect key={i} x={X + b - 9} y={Y} width={18} height={S * rampS(t, at + 0.1 + i * 0.1, at + 0.6 + i * 0.1)}
          rx={4} fill={th.accent} />
      ))}
      <g transform={`translate(0 ${trussY})`} opacity={t > hit - 0.45 ? 1 : 0}>
        <rect x={tx - 14} y={Y} width={28} height={110} fill="none" stroke={th.muted} strokeWidth={4} />
        <rect x={tx - 14} y={Y + 490} width={28} height={110} fill="none" stroke={th.muted} strokeWidth={4} />
        <g opacity={1 - rampS(t, cut + 0.35, cut + 0.7)}>
          <rect x={tx - 14} y={Y + 110} width={28} height={380} fill="none" stroke={th.muted} strokeWidth={4} />
          <polyline fill="none" stroke={th.muted} strokeWidth={3}
            points={Array.from({length: 15}, (_, i) => `${tx + (i % 2 ? 12 : -12)},${Y + i * 40}`).join(" ")} />
        </g>
        {[110, 490].map((yy) => (
          <line key={yy} x1={tx - 36} x2={tx - 36 + 72 * cutK} y1={Y + yy} y2={Y + yy} stroke={th.problem}
            strokeWidth={6} strokeDasharray="10 8" />
        ))}
      </g>
      {cols.map((c, ci) => rows.map((r, ri) => {
        const k = rampS(t, at + 0.3 + (ci * 3 + ri) * 0.04, at + 0.55 + (ci * 3 + ri) * 0.04);
        const isHit = ci === 1 && t >= hit && t < cut + 0.7;
        const pulse = isHit ? 5 * Math.abs(Math.sin((t - hit) * 6)) : 0;
        return <circle key={`${ci}${ri}`} cx={X + c} cy={Y + r} r={(14 + pulse) * k}
          fill={isHit ? th.problem : th.dark ? th.pal.cream : th.pal.paper} stroke={th.dark ? "none" : th.pal.ink} strokeWidth={3}
          filter={th.dark || isHit ? "url(#glow)" : undefined} />;
      }))}
    </Band>
  );
};

/** Radial: a centre pill with labelled nodes appearing around it (node_times); at more_at a second
 *  ring of many unlabelled nodes fills in ("more customisation = more considerations"). */
export const Radial: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0;
  const nodes: string[] = p.nodes ?? [];
  const times: number[] = p.node_times ?? nodes.map((_, i) => at + 0.3 + i * 0.25);
  const cx = 540, cy = 370, R = 255;
  const c = rampS(t, at, at + 0.3);
  const more = p.more_at !== undefined ? rampS(t, p.more_at, p.more_at + 0.3) : 0;
  const n2 = p.more_count ?? 18;
  return (
    <Band>
      {p.more_at !== undefined && Array.from({length: n2}, (_, i) => {
        const a = (i / n2) * Math.PI * 2 + 0.17;
        const k = rampS(t, p.more_at + i * 0.06, p.more_at + i * 0.06 + 0.25);
        const x = cx + Math.cos(a) * 355, y = cy + Math.sin(a) * 340;
        return (
          <g key={`o${i}`} opacity={k}>
            <line x1={cx} y1={cy} x2={x} y2={y} stroke={th.muted} strokeWidth={1.5} strokeDasharray="5 7" opacity={0.6} />
            <rect x={x - 34} y={y - 15} width={68} height={30} rx={15} fill={th.dark ? "rgba(245,241,232,0.10)" : th.pal.paper}
              stroke={th.accent} strokeWidth={2} />
          </g>
        );
      })}
      {nodes.map((label, i) => {
        const a = (i / nodes.length) * Math.PI * 2 - Math.PI / 2;
        const k = rampS(t, times[i], times[i] + 0.25);
        const x = cx + Math.cos(a) * R * (0.6 + 0.4 * k), y = cy + Math.sin(a) * R * (0.6 + 0.4 * k);
        const w = 40 + label.length * 22;
        return (
          <g key={i} opacity={k * (1 - 0.35 * more)}>
            <line x1={cx} y1={cy} x2={x} y2={y} stroke={th.accent} strokeWidth={3} strokeDasharray="10 8" opacity={0.8} />
            <rect x={x - w / 2} y={y - 30} width={w} height={60} rx={30} fill={th.dark ? th.pal.cardDark : th.pal.paper}
              stroke={th.accent} strokeWidth={3} filter={th.dark ? undefined : "url(#shadow)"} />
            <text x={x} y={y + 12} textAnchor="middle" fill={th.fg} fontSize={32} fontWeight={700}
              style={{fontFamily: th.font}}>{label}</text>
          </g>
        );
      })}
      <g opacity={c} transform={`translate(${cx} ${cy}) scale(${0.85 + 0.15 * c + 0.08 * more}) translate(${-cx} ${-cy})`}>
        <rect x={cx - 210} y={cy - 52} width={420} height={104} rx={52} fill={th.accentDeep} stroke={th.accent}
          strokeWidth={4} filter="url(#glow)" />
        <text x={cx} y={cy + 16} textAnchor="middle" fill={th.pal.cream} fontSize={46} fontWeight={800}
          style={{fontFamily: th.font}}>{p.center ?? "Considerations"}</text>
      </g>
    </Band>
  );
};

/** EndCard: two-line close with the brand mark. */
export const EndCard: React.FC<TProps> = ({p, th, brand}) => {
  const t = useT();
  const k1 = rampS(t, 0.1, 0.45), k2 = rampS(t, 0.45, 0.8), u = rampS(t, 0.8, 1.2), lg = rampS(t, 1.0, 1.4);
  const file = th.dark ? brand.logo?.mark_on_dark : brand.logo?.mark_on_light;
  const mark = file ? staticFile(brand.logo_base + file) : null; // a brand without a logo file: no image
  const size = p.size ?? 92;
  return (
    <Band full>
      <text x={540} y={170} textAnchor="middle" fill={th.fg} fontSize={size} fontWeight={800} opacity={k1}
        style={{fontFamily: th.font}} transform={`translate(0 ${(1 - k1) * 20})`}>{p.line1}</text>
      <text x={540} y={290} textAnchor="middle" fill={th.fg} fontSize={size} fontWeight={800} opacity={k2}
        style={{fontFamily: th.font}} transform={`translate(0 ${(1 - k2) * 20})`}>{p.line2}</text>
      <rect x={540 - 330 * u} y={318} width={660 * u} height={9} rx={4.5} fill={th.accent} />
      {mark ? <image href={mark} x={480} y={420} width={120} height={120} opacity={lg} /> : null}
    </Band>
  );
};

/** Showcase: real b-roll clips in a rounded frame, switching at the given times
 *  (params.clips = [{clip, at}] - clip paths are filled in by the plan builder). */
export const Showcase: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const clips: {clip: string; at: number; label?: string}[] = p.clips ?? [];
  const cur = clips.filter((c) => t >= c.at).pop();
  if (!cur) return null;
  const k = rampS(t, cur.at, cur.at + 0.25);
  return (
    <div style={{position: "absolute", left: 90, top: 470, width: 900, height: 506, borderRadius: 22, overflow: "hidden",
      transform: `scale(${0.94 + 0.06 * k})`, opacity: 0.4 + 0.6 * k,
      boxShadow: `0 0 0 2px ${th.accent}99, 0 18px 50px rgba(0,0,0,0.55)`}}>
      <Sequence from={Math.round(cur.at * 30)} layout="none">
        <OffthreadVideo src={staticFile(cur.clip)} muted style={{width: "100%", height: "100%", objectFit: "cover"}} />
      </Sequence>
      {cur.label ? (
        <div style={{position: "absolute", left: 24, bottom: 22, padding: "8px 20px", borderRadius: 30,
          background: `${th.pal.ink}c7`, color: th.pal.cream, fontSize: 42, fontWeight: 800}}>{cur.label}</div>
      ) : null}
    </div>
  );
};

/** PlanOverlay: two plan cards (labels a/b) appear, slide together and show a conflict; then a
 *  "mark it" node; then the conflicting member moves over and the conflict resolves. */
export const PlanOverlay: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const inA = rampS(t, p.a_at ?? 0.2, (p.a_at ?? 0.2) + 0.45), inB = rampS(t, p.b_at ?? 1.5, (p.b_at ?? 1.5) + 0.45);
  const lay = rampS(t, p.overlay_at ?? 3, (p.overlay_at ?? 3) + 0.7);
  const mark = rampS(t, p.mark_at ?? 4, (p.mark_at ?? 4) + 0.4);
  const move = rampS(t, p.move_at ?? 6, (p.move_at ?? 6) + 0.8);
  const W = 400, H = 470, Y = 40;
  const ax = mix(mix(-450, 90, inA), 340, lay), bx = mix(mix(1100, 590, inB), 340, lay);
  const card = th.dark ? th.pal.cardDark : th.pal.paper;
  const dots = [100, 200, 300].flatMap((x) => [200, 290, 380].map((y) => [x, y]));
  const trussX = [50, mix(200, 250, move), 350];
  const conflict = lay * (1 - move);
  return (
    <Band>
      <g transform={`translate(${ax} 0)`} opacity={inA}>
        <rect x={0} y={Y} width={W} height={H} rx={22} fill={card} stroke={th.accent} strokeWidth={4}
          filter={th.dark ? "url(#glow)" : "url(#shadow)"} />
        <text x={W / 2} y={Y + 70} textAnchor="middle" fill={th.fg} fontSize={38} fontWeight={800} opacity={1 - lay}
          style={{fontFamily: th.font}}>{p.a ?? "Ceiling plan"}</text>
        {dots.map(([x, y], i) => <circle key={i} cx={x} cy={Y + y} r={14} fill={th.accent} />)}
      </g>
      <g transform={`translate(${bx} 0)`} opacity={inB}>
        <rect x={0} y={Y} width={W} height={H} rx={22} fill={card} fillOpacity={1 - 0.85 * lay} stroke={th.muted}
          strokeWidth={4} />
        <text x={W / 2} y={Y + 70} textAnchor="middle" fill={th.fg} fontSize={38} fontWeight={800} opacity={1 - lay}
          style={{fontFamily: th.font}}>{p.b ?? "Structural plan"}</text>
        {trussX.map((x, i) => (
          <g key={i}>
            <line x1={x} x2={x} y1={Y + 140} y2={Y + 440} stroke={th.fg} strokeOpacity={0.7} strokeWidth={6} />
            <polyline fill="none" stroke={th.fg} strokeOpacity={0.4} strokeWidth={2}
              points={Array.from({length: 8}, (_, k) => `${x + (k % 2 ? 10 : -10)},${Y + 140 + k * 43}`).join(" ")} />
          </g>
        ))}
      </g>
      <circle cx={340 + 200} cy={Y + 290} r={36 + 6 * Math.sin(t * 7)} fill="none" stroke={th.problem} strokeWidth={6}
        opacity={conflict} />
      <circle cx={340 + 200} cy={Y + 290} r={36} fill="none" stroke={th.accent} strokeWidth={6} opacity={move} />
      {p.move_label ? (
        <text x={340 + 330} y={Y + 300} fill={th.accent} fontSize={34} fontWeight={800} opacity={move}
          style={{fontFamily: th.font}}>{p.move_label}</text>
      ) : null}
      <g opacity={mark} transform={`translate(0 ${(1 - mark) * 20})`}>
        <rect x={200} y={560} width={680} height={110} rx={55} fill={th.accentDeep} stroke={th.accent} strokeWidth={4} />
        <path d="M 250 592 l 46 46 m 0 -46 l -46 46" stroke={th.pal.cream} strokeWidth={10} strokeLinecap="round" fill="none"
          strokeDasharray={140} strokeDashoffset={(1 - rampS(t, (p.mark_at ?? 4) + 0.2, (p.mark_at ?? 4) + 0.6)) * 140} />
        <text x={575} y={630} textAnchor="middle" fill={th.pal.cream} fontSize={42} fontWeight={800}
          style={{fontFamily: th.font}}>{p.mark ?? "Mark it on the floor"}</text>
      </g>
    </Band>
  );
};

/** WordBurst: many words pop onto the screen, faster and faster, until it is full
 *  ("thousands of things"). params: words[], at, end, final (optional closing word). */
export const WordBurst: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const words: string[] = p.words ?? [];
  const at = p.at ?? 0, end = p.end ?? at + 4;
  const n = words.length;
  return (
    <Band>
      {words.map((w, i) => {
        // ease-in: gaps between words shrink as the burst goes on
        const appear = at + (end - at) * Math.pow(i / n, 0.6);
        const k = rampS(t, appear, appear + 0.12);
        if (k <= 0) return null;
        const size = 30 + Math.abs(hash(i + 7)) * 26 + (i < 6 ? 14 : 0);
        const wpx = w.length * size * 0.56 + 24;
        const x = 40 + Math.abs(hash(i + 1)) * Math.max(0, 1000 - wpx); // always fully on screen
        const y = 50 + ((i * 97) % 640) + (hash(i + 3) - 0.5) * 30;
        const rot = (hash(i + 11) - 0.5) * 10;
        const hot = i % 5 === 0;
        return (
          <g key={i} opacity={k} transform={`translate(${x} ${y}) rotate(${rot}) scale(${0.6 + 0.4 * k})`}>
            <rect x={-12} y={-size * 0.95} width={w.length * size * 0.56 + 24} height={size * 1.35} rx={size * 0.67}
              fill={hot ? th.accent : th.dark ? th.pal.cardDark : th.pal.paper} stroke={hot ? "none" : th.muted} strokeWidth={1.5} />
            <text x={0} y={0} fill={hot ? th.pal.cream : th.fg} fontSize={size} fontWeight={700}
              style={{fontFamily: th.font}}>{w}</text>
          </g>
        );
      })}
    </Band>
  );
};

/** Chain: a row of steps; the first decision lights up, then the effect ripples to later steps
 *  (red). params: steps[], first_at, ripple_at, labels for the tail. */
export const Chain: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const steps: string[] = p.steps ?? ["Step 1", "Step 2", "Step 3"];
  const first = rampS(t, p.first_at ?? 0.3, (p.first_at ?? 0.3) + 0.35);
  const ripple = p.ripple_at ?? 3;
  const xs = steps.map((_, i) => 120 + i * (840 / Math.max(1, steps.length - 1)));
  return (
    <Band>
      {steps.map((s, i) => {
        const appear = rampS(t, (p.at ?? 0) + i * 0.15, (p.at ?? 0) + i * 0.15 + 0.3);
        const hit = i > 0 ? rampS(t, ripple + (i - 1) * 0.4, ripple + (i - 1) * 0.4 + 0.3) : 0;
        const on = i === 0 ? first : 0;
        const fill = i === 0 ? (on > 0.5 ? th.accent : th.dark ? th.pal.cardDark : th.pal.paper) : hit > 0.5 ? th.problem : th.dark ? th.pal.cardDark : th.pal.paper;
        return (
          <g key={i} opacity={appear}>
            {i > 0 ? (
              <line x1={xs[i - 1] + 95} x2={xs[i] - 95} y1={330} y2={330} stroke={hit > 0.5 ? th.problem : th.muted}
                strokeWidth={5} strokeDasharray="14 10" />
            ) : null}
            <rect x={xs[i] - 90} y={240} width={180} height={180} rx={24} fill={fill}
              stroke={i === 0 ? th.accent : hit > 0.5 ? th.problem : th.muted} strokeWidth={4}
              transform={`translate(${xs[i]} 330) scale(${1 + 0.08 * (i === 0 ? on : hit)}) translate(${-xs[i]} -330)`} />
            <text x={xs[i]} y={346} textAnchor="middle" fill={(i === 0 && on > 0.5) || hit > 0.5 ? th.pal.cream : th.fg}
              fontSize={40} fontWeight={800} style={{fontFamily: th.font}}>{i + 1}</text>
            <text x={xs[i]} y={480} textAnchor="middle" fill={th.fg} fontSize={34} fontWeight={700}
              style={{fontFamily: th.font}}>{s}</text>
          </g>
        );
      })}
    </Band>
  );
};


// ------------------------------------------------------------------ general-purpose templates (any business)

const Card: React.FC<{x: number; y: number; w: number; h: number; th: Theme; hot?: string; dim?: number;
  children?: React.ReactNode; s?: number}> = ({x, y, w, h, th, hot, dim = 0, children, s = 1}) => (
  <g opacity={1 - 0.55 * dim} transform={`translate(${x + w / 2} ${y + h / 2}) scale(${s}) translate(${-x - w / 2} ${-y - h / 2})`}>
    <rect x={x} y={y} width={w} height={h} rx={24} fill={th.dark ? th.pal.cardDark : th.pal.paper}
      stroke={hot ?? (th.dark ? th.pal.muted : th.pal.line)} strokeWidth={hot ? 6 : 2} filter="url(#shadow)" />
    {children}
  </g>
);

/** Compare: two options side by side; items pop in (item_times or one by one), then one side wins
 *  (pick: "left" | "right" at pick_at) and the other dims. params: left, right, left_items[], right_items[],
 *  at, item_times[], pick, pick_at. */
export const Compare: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0;
  const L: string[] = p.left_items ?? [], R: string[] = p.right_items ?? [];
  const n = Math.max(L.length, R.length);
  const times: number[] = p.item_times ?? Array.from({length: n}, (_, i) => at + 0.4 + i * 0.5);
  const pk = p.pick_at !== undefined ? rampS(t, p.pick_at, p.pick_at + 0.35) : 0;
  const col = (side: "left" | "right", x: number, label: string, items: string[]) => {
    const win = p.pick === side, lose = p.pick && p.pick !== side;
    const d = side === "right" ? 0.15 : 0;
    const k = rampS(t, at + d, at + d + 0.35);
    return (
      <g opacity={k}>
        <Card x={x} y={60} w={470} h={620} th={th} hot={win && pk > 0.5 ? th.accent : undefined}
          dim={lose ? pk : 0} s={1 + (win ? 0.04 * pk : 0)}>
          <text x={x + 235} y={150} textAnchor="middle" fill={win && pk > 0.5 ? th.accent : th.fg} fontSize={52}
            fontWeight={800} style={{fontFamily: th.font}}>{label}</text>
          <line x1={x + 50} x2={x + 420} y1={185} y2={185} stroke={th.dark ? th.pal.muted : th.pal.line} strokeWidth={2} />
          {items.map((it, i) => {
            const a = rampS(t, times[i] ?? at, (times[i] ?? at) + 0.25);
            return (
              <g key={i} opacity={a} transform={`translate(${(1 - a) * (side === "left" ? -20 : 20)} 0)`}>
                <circle cx={x + 62} cy={252 + i * 92} r={10} fill={win && pk > 0.5 ? th.accent : th.muted} />
                <text x={x + 88} y={264 + i * 92} fill={th.fg} fontSize={it.length > 16 ? 32 : 38} fontWeight={600}
                  style={{fontFamily: th.font}}>{it}</text>
              </g>
            );
          })}
        </Card>
      </g>
    );
  };
  return (
    <Band>
      {col("left", 50, p.left ?? "Option A", L)}
      {col("right", 560, p.right ?? "Option B", R)}
      <text x={540} y={380} textAnchor="middle" fill={th.muted} fontSize={34} fontWeight={800}
        opacity={rampS(t, at + 0.3, at + 0.6)} style={{fontFamily: th.font}}>vs</text>
    </Band>
  );
};

/** BeforeAfter: one card that wipes from the "before" state (problem colour) to the "after" state
 *  (accent) at flip_at. params: before, after, before_note, after_note, at, flip_at. */
export const BeforeAfter: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0, flip = p.flip_at ?? at + 2;
  const k = rampS(t, at, at + 0.35), w = rampS(t, flip, flip + 0.6);
  const face = (label: string, note: string, color: string, tag: string) => (
    <>
      <rect x={140} y={90} width={800} height={560} rx={28} fill={th.dark ? th.pal.cardDark : th.pal.paper}
        stroke={color} strokeWidth={6} />
      <rect x={180} y={130} width={tag.length * 26 + 50} height={58} rx={29} fill={color} />
      <text x={205} y={171} fill={th.pal.cream} fontSize={34} fontWeight={800} letterSpacing={2}
        style={{fontFamily: th.font}}>{tag}</text>
      <text x={540} y={390} textAnchor="middle" fill={th.fg} fontSize={label.length > 18 ? 58 : 76} fontWeight={800}
        style={{fontFamily: th.font}}>{label}</text>
      {note ? <text x={540} y={470} textAnchor="middle" fill={th.muted} fontSize={38} fontWeight={600}
        style={{fontFamily: th.font}}>{note}</text> : null}
    </>
  );
  return (
    <Band>
      <defs><clipPath id="ba-wipe"><rect x={140} y={80} width={800 * w} height={580} /></clipPath></defs>
      <g opacity={k} transform={`translate(0 ${(1 - k) * 20})`} filter="url(#shadow)">
        {face(p.before ?? "Before", p.before_note ?? "", th.problem, "BEFORE")}
        <g clipPath="url(#ba-wipe)">{face(p.after ?? "After", p.after_note ?? "", th.accent, "AFTER")}</g>
        {w > 0 && w < 1 ? <line x1={140 + 800 * w} x2={140 + 800 * w} y1={80} y2={660} stroke={th.accent}
          strokeWidth={8} filter="url(#glow)" /> : null}
      </g>
    </Band>
  );
};

/** Quote: a short line said on camera (or by a client), revealed word by word, emph words in the accent.
 *  params: quote, who, emph, at, reveal_s. */
export const Quote: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0, dur = p.reveal_s ?? 1.6;
  const words: string[] = String(p.quote ?? "").split(/\s+/).filter(Boolean);
  const emph = new Set(String(p.emph ?? "").toLowerCase().split(/\s+/).filter(Boolean));
  const size = words.length > 14 ? 52 : words.length > 8 ? 62 : 74;
  const lines: string[][] = [[]];
  let len = 0;
  for (const w of words) {
    if (len + w.length > 900 / (size * 0.55) && lines[lines.length - 1].length) {
      lines.push([]);
      len = 0;
    }
    lines[lines.length - 1].push(w);
    len += w.length + 1;
  }
  let idx = 0;
  const top = 380 - (lines.length * size * 1.2) / 2;
  return (
    <Band>
      <text x={110} y={top - 20} fill={th.accent} fontSize={200} fontWeight={800} opacity={rampS(t, at, at + 0.3)}
        style={{fontFamily: "Georgia, serif"}}>{"“"}</text>
      {lines.map((ln, li) => (
        <text key={li} x={540} y={top + 60 + li * size * 1.2} textAnchor="middle" fontSize={size} fontWeight={800}
          style={{fontFamily: th.font}}>
          {ln.map((w, wi) => {
            const i = idx++;
            const s0 = at + (dur * i) / Math.max(1, words.length);
            const hot = emph.has(w.toLowerCase().replace(/[^\w']/g, ""));
            return <tspan key={wi} fill={hot ? th.accent : th.fg} opacity={rampS(t, s0, s0 + 0.2)}>{w + " "}</tspan>;
          })}
        </text>
      ))}
      {p.who ? <text x={540} y={top + 60 + lines.length * size * 1.2 + 40} textAnchor="middle" fill={th.muted}
        fontSize={36} fontWeight={700} opacity={rampS(t, at + dur, at + dur + 0.3)}
        style={{fontFamily: th.font}}>{"— " + p.who}</text> : null}
    </Band>
  );
};

/** Stat: one big number that counts up, with a label. params: value, prefix, suffix, label, at, count_s, decimals. */
export const Stat: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0, dur = p.count_s ?? 1.2;
  const k = rampS(t, at, at + dur);
  const target = Number(p.value ?? 0);
  const dec = p.decimals ?? (Number.isInteger(target) ? 0 : 1);
  const num = (target * k).toLocaleString("en-US", {minimumFractionDigits: dec, maximumFractionDigits: dec});
  const txt = `${p.prefix ?? ""}${num}${p.suffix ?? ""}`;
  const done = rampS(t, at + dur, at + dur + 0.3);
  return (
    <Band>
      <g opacity={rampS(t, at, at + 0.2)}>
        <text x={540} y={410} textAnchor="middle" fill={th.fg} fontSize={txt.length > 7 ? 170 : 230} fontWeight={800}
          letterSpacing={-4} style={{fontFamily: th.font}}>{txt}</text>
        <rect x={540 - 180 * done} y={478} width={360 * done} height={10} rx={5} fill={th.accent} filter="url(#glow)" />
        <text x={540} y={565} textAnchor="middle" fill={th.muted} fontSize={44} fontWeight={700}
          style={{fontFamily: th.font}}>{p.label ?? ""}</text>
      </g>
    </Band>
  );
};

// ------------------------------------------------------------------ FloorPlan (explain a layout change)

type Room = {id: string; label: string; x: number; y: number; w: number; h: number};
type RoomChange = {at: number; room: string; x?: number; y?: number; w?: number; h?: number; label?: string};

/** FloorPlan: a top-down plan in feet that explains a layout change as it is said.
 *  rooms[] {id,label,x,y,w,h} draw in at `at`; changes[] {at, room, x?,y?,w?,h?, label?} slide a room's walls
 *  to a new size/position (the wall that moved glows) and can relabel it; beams[] {at,x1,y1,x2,y2,label,count}
 *  drop in as 1-3 parallel members; windows[] {at,room,side: top|bottom|left|right,label} light an edge;
 *  marks[] {at,x,y,text} pin a callout. `continues: true` = same diagram carried on from the previous scene
 *  (shown already drawn). All coordinates in feet; the plan auto-fits the band. */
export const FloorPlan: React.FC<TProps> = ({p, th}) => {
  const t = useT();
  const at = p.at ?? 0;
  const rooms: Room[] = p.rooms ?? [];
  const changes: RoomChange[] = p.changes ?? [];
  const beams: any[] = p.beams ?? [];
  const windows: any[] = p.windows ?? [];
  const marks: any[] = p.marks ?? [];
  const cont = !!p.continues;
  // continued diagram: things timed at the scene start were drawn in the previous scene; later ones animate
  const pre = (a: number) => cont && (a ?? 0) <= 0.05;
  // bounding box over every state of every room, so nothing ever leaves the band
  const boxes = rooms.flatMap((r) => [r, ...changes.filter((c) => c.room === r.id).map((c) => ({...r, ...c}))]);
  const minX = Math.min(...boxes.map((b) => b.x)), minY = Math.min(...boxes.map((b) => b.y));
  const maxX = Math.max(...boxes.map((b) => b.x + b.w)), maxY = Math.max(...boxes.map((b) => b.y + b.h));
  // as big as the band allows (callouts sit beside it, so keep ~200 px free on the right)
  const S = Math.min(760 / Math.max(1, maxX - minX), 700 / Math.max(1, maxY - minY));
  const ox = 460 - ((maxX - minX) * S) / 2, oy = 30 + (700 - (maxY - minY) * S) / 2;
  const X = (v: number) => ox + (v - minX) * S, Y = (v: number) => oy + (v - minY) * S;
  const wall = th.dark ? th.pal.cream : th.pal.ink;
  const floor = th.dark ? th.pal.cardDark : th.pal.paper;
  const cur = (r: Room) => {
    let s = {...r} as Room & {hot: number};
    s.hot = 0;
    for (const c of changes.filter((c) => c.room === r.id)) {
      const k = pre(c.at) ? 1 : rampS(t, c.at, c.at + 0.7);
      s = {...s, x: s.x + ((c.x ?? s.x) - s.x) * k, y: s.y + ((c.y ?? s.y) - s.y) * k,
        w: s.w + ((c.w ?? s.w) - s.w) * k, h: s.h + ((c.h ?? s.h) - s.h) * k,
        label: k > 0.5 && c.label ? c.label : s.label, hot: Math.max(s.hot, k > 0 && k < 1 ? 1 : k)};
    }
    return s;
  };
  return (
    <Band>
      {rooms.map((r, i) => {
        const k = cont ? 1 : rampS(t, at + i * 0.08, at + i * 0.08 + 0.4);
        const s = cur(r);
        const moving = changes.some((c) => c.room === r.id && !pre(c.at) && t >= c.at && t < c.at + 0.9);
        const grown = changes.some((c) => c.room === r.id && t >= c.at + 0.7);
        return (
          <g key={r.id} opacity={k}>
            <rect x={X(s.x)} y={Y(s.y)} width={s.w * S} height={s.h * S}
              fill={grown ? `${th.accent}33` : floor} stroke={moving ? th.accent : wall} strokeWidth={moving ? 10 : 7}
              filter={moving ? "url(#glow)" : undefined} />
            <text x={X(s.x + s.w / 2)} y={Y(s.y + s.h / 2) + 12} textAnchor="middle" fill={grown ? th.accent : th.fg}
              fontSize={Math.max(22, Math.min(46, (s.w * S - 20) / (Math.max(4, s.label.length) * 0.58)))} fontWeight={800}
              style={{fontFamily: th.font}}>{s.label}</text>
          </g>
        );
      })}
      {windows.map((w, i) => {
        const r = rooms.find((q) => q.id === w.room);
        if (!r) return null;
        const s = cur(r), k = pre(w.at) ? 1 : rampS(t, w.at, w.at + 0.35);
        // compass or screen words: north = top of the plan, east = right
        const side = ({north: "top", south: "bottom", east: "right", west: "left"} as Record<string, string>)[w.side] ?? w.side ?? "top";
        const [x1, y1, x2, y2] = side === "top" ? [s.x + s.w * 0.2, s.y, s.x + s.w * 0.8, s.y]
          : side === "bottom" ? [s.x + s.w * 0.2, s.y + s.h, s.x + s.w * 0.8, s.y + s.h]
          : side === "left" ? [s.x, s.y + s.h * 0.2, s.x, s.y + s.h * 0.8] : [s.x + s.w, s.y + s.h * 0.2, s.x + s.w, s.y + s.h * 0.8];
        const lx = X((x1 + x2) / 2), ly = Y((y1 + y2) / 2) + (side === "top" ? -26 : side === "bottom" ? 50 : 0);
        return (
          <g key={`w${i}`} opacity={k}>
            <line x1={X(x1)} y1={Y(y1)} x2={X(x1) + (X(x2) - X(x1)) * k} y2={Y(y1) + (Y(y2) - Y(y1)) * k}
              stroke={th.pal.cream} strokeWidth={16} />
            <line x1={X(x1)} y1={Y(y1)} x2={X(x1) + (X(x2) - X(x1)) * k} y2={Y(y1) + (Y(y2) - Y(y1)) * k}
              stroke={th.accent} strokeWidth={8} filter="url(#glow)" />
            {w.label ? <text x={side === "left" ? lx - 20 : side === "right" ? lx + 20 : lx} y={ly}
              textAnchor={side === "left" ? "end" : side === "right" ? "start" : "middle"} fill={th.accent} fontSize={38}
              fontWeight={800} style={{fontFamily: th.font}}>{w.label}</text> : null}
          </g>
        );
      })}
      {beams.map((b, i) => {
        const k = pre(b.at) ? 1 : rampS(t, b.at, b.at + 0.5);
        const n = Math.max(1, Math.min(3, b.count ?? 3));
        const dx = X(b.x2) - X(b.x1), dy = Y(b.y2) - Y(b.y1), len = Math.hypot(dx, dy) || 1;
        const nx = -dy / len, ny = dx / len;
        return (
          <g key={`b${i}`}>
            {Array.from({length: n}, (_, j) => {
              const off = (j - (n - 1) / 2) * 14;
              return <line key={j} x1={X(b.x1) + nx * off} y1={Y(b.y1) + ny * off}
                x2={X(b.x1) + nx * off + dx * k} y2={Y(b.y1) + ny * off + dy * k}
                stroke={th.problem} strokeWidth={9} strokeLinecap="round" />;
            })}
            {b.label ? <g opacity={pre(b.at) ? 1 : rampS(t, b.at + 0.3, b.at + 0.6)}>
              <rect x={X((b.x1 + b.x2) / 2) - b.label.length * 10 - 18} y={Y((b.y1 + b.y2) / 2) - 70}
                width={b.label.length * 20 + 36} height={50} rx={25} fill={th.problem} />
              <text x={X((b.x1 + b.x2) / 2)} y={Y((b.y1 + b.y2) / 2) - 35} textAnchor="middle" fill={th.pal.cream}
                fontSize={30} fontWeight={800} style={{fontFamily: th.font}}>{b.label}</text>
            </g> : null}
          </g>
        );
      })}
      {marks.map((m, i) => {
        const k = pre(m.at) ? 1 : rampS(t, m.at, m.at + 0.3);
        return (
          <g key={`m${i}`} opacity={k} transform={`translate(${Math.min(X(m.x), 1040 - (String(m.text).length * 22 + 60))} ${Y(m.y)}) scale(${0.7 + 0.3 * k})`}>
            <circle r={14} fill={th.accent} filter="url(#glow)" />
            <rect x={24} y={-30} width={String(m.text).length * 22 + 36} height={60} rx={30}
              fill={th.dark ? th.pal.cardDark : th.pal.paper} stroke={th.accent} strokeWidth={3} />
            <text x={42} y={12} fill={th.fg} fontSize={36} fontWeight={800} style={{fontFamily: th.font}}>{m.text}</text>
          </g>
        );
      })}
    </Band>
  );
};

export const TEMPLATES: Record<string, React.FC<TProps>> = {Pieces, StackHouse, Ceiling, Radial, EndCard, Showcase,
  PlanOverlay, WordBurst, Chain, Compare, BeforeAfter, Quote, Stat, FloorPlan};
