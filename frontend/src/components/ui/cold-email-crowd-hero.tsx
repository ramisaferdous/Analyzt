"use client";

/* Signal-led code-review hero: a crowd of code nodes walks past, a static-analysis
   finding pops, an AI refactoring line is typed, a fix flies along an arc, and the
   resolved diff status returns. */
import { useEffect, useRef } from "react";
import { Code2, Sparkles } from "lucide-react";
import { animate, stagger } from "motion";

const makeFileSvg = (name: string, ext: string, accent: string) =>
  `data:image/svg+xml;utf8,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 144" fill="none">` +
      `<rect x="12" y="10" width="96" height="122" rx="12" fill="#1e293b" stroke="#334155" stroke-width="2.5"/>` +
      `<path d="M80 10v22a6 6 0 0 0 6 6h22" fill="#0f172a" stroke="#334155" stroke-width="2"/>` +
      `<rect x="24" y="26" width="44" height="18" rx="5" fill="${accent}" opacity="0.22"/>` +
      `<text x="46" y="39" text-anchor="middle" font-family="ui-monospace,monospace" font-size="11" font-weight="700" fill="${accent}">${ext}</text>` +
      `<rect x="24" y="58" width="72" height="5" rx="2.5" fill="#475569"/>` +
      `<rect x="24" y="70" width="56" height="5" rx="2.5" fill="#334155"/>` +
      `<rect x="24" y="82" width="66" height="5" rx="2.5" fill="#334155"/>` +
      `<rect x="24" y="94" width="42" height="5" rx="2.5" fill="#475569"/>` +
      `<text x="60" y="118" text-anchor="middle" font-family="ui-monospace,monospace" font-size="10.5" font-weight="600" fill="#cbd5e1">${name}</text>` +
      `</svg>`,
  )}`;

const PROJECT_FILES = [
  makeFileSvg("main.py", ".py", "#60a5fa"),
  makeFileSvg("routes.py", ".py", "#60a5fa"),
  makeFileSvg("pipeline.py", ".py", "#38bdf8"),
  makeFileSvg("chunker.py", ".py", "#818cf8"),
  makeFileSvg("vector_store.py", ".py", "#34d399"),
  makeFileSvg("llm_advisor.py", ".py", "#a78bfa"),
  makeFileSvg("solid_analyzer.py", ".py", "#fbbf24"),
  makeFileSvg("schemas.py", ".py", "#60a5fa"),
  makeFileSvg("App.tsx", ".tsx", "#38bdf8"),
  makeFileSvg("DiffViewer.tsx", ".tsx", "#34d399"),
];

export type Reach = {
  tag: string;
  tc: "caution" | "route" | "plain";
  signal: string;
  lab: string;
  line: string;
  rtag: string;
  rc: "caution" | "route" | "plain";
  reply: string;
};

const DEFAULT_DATA: Reach[] = [
  {
    tag: "Complexity",
    tc: "caution",
    signal: "run_pylint() cyclomatic complexity is 13 (rank C)",
    lab: "AI · Refactor",
    line: "Extract _parse_pylint_entries() helper",
    rtag: "Resolved",
    rc: "route",
    reply: "Complexity dropped from 13 to 5.",
  },
  {
    tag: "Duplication",
    tc: "route",
    signal: "12-line block duplicated in solid_analyzer.py",
    lab: "AI · Extract",
    line: "Share _relative_posix() utility",
    rtag: "Cleaned",
    rc: "route",
    reply: "Removed 1 duplicate block.",
  },
  {
    tag: "SOLID",
    tc: "caution",
    signal: "4-branch if/elif dispatch in handler() (OCP)",
    lab: "AI · Pattern",
    line: "Replace chain with dispatch mapping",
    rtag: "Refactored",
    rc: "plain",
    reply: "Open-Closed violation resolved.",
  },
  {
    tag: "Smell",
    tc: "caution",
    signal: "Redefining outer scope 'app' in main.py:13",
    lab: "AI · Fix",
    line: "Rename inner variable to application",
    rtag: "Resolved",
    rc: "route",
    reply: "Shadowing warning cleared.",
  },
];

const CSS = `
.rch{--base:oklch(16% 0.014 252);--c1:oklch(46% 0.17 256);--c2:oklch(52% 0.14 210);--c3:oklch(48% 0.15 280);--c4:oklch(42% 0.12 240);--ac:59,130,246;--route2:oklch(41% 0.17 256);--tint:oklch(25% 0.06 256);--rline:oklch(38% 0.12 256);--route:oklch(46% 0.17 256);--panel:oklch(21% 0.015 252);--ink:oklch(93% 0.008 252);--ink2:oklch(84% 0.01 252);--muted:oklch(72% 0.012 252)}
.rch,.rch *{box-sizing:border-box}
.rch{position:relative;width:100%;height:780px;min-height:680px;overflow:hidden;background:var(--base);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased;border-bottom:1px solid oklch(34% 0.015 252)}
.rch a{color:inherit;text-decoration:none}
.rch .bg{position:absolute;inset:0;overflow:hidden;background:var(--base)}
.rch .bg i{position:absolute;border-radius:50%;filter:blur(90px);opacity:.16;will-change:transform}
.rch .b1{left:-14%;top:48%;width:58%;height:84%;background:var(--c1);animation:rch-d1 24s ease-in-out infinite alternate}
.rch .b2{left:24%;top:58%;width:54%;height:76%;background:var(--c2);animation:rch-d2 28s ease-in-out infinite alternate}
.rch .b3{right:-16%;top:42%;width:56%;height:88%;background:var(--c3);animation:rch-d3 26s ease-in-out infinite alternate}
.rch .b4{left:52%;top:52%;width:26%;height:36%;background:var(--c4);animation:rch-d2 20s ease-in-out infinite alternate-reverse}
@keyframes rch-d1{to{transform:translate(9%,-7%) scale(1.08)}}
@keyframes rch-d2{to{transform:translate(-8%,-5%) scale(1.1)}}
@keyframes rch-d3{to{transform:translate(-7%,6%) scale(1.06)}}
.rch .fx{position:absolute;z-index:3;left:0;top:0;width:100%;height:100%;pointer-events:none}
.rch .nav{position:absolute;z-index:10;top:0;left:0;right:0;height:68px}
.rch .nav .in{max-width:1100px;height:100%;margin:0 auto;padding:0 16px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.rch .brand{display:inline-flex;align-items:center;gap:8px;font-size:18px;font-weight:700;letter-spacing:-.02em;color:var(--ink)}
.rch .links{display:flex;gap:24px;font-size:14px;color:var(--ink2)}
.rch .links a{opacity:.85;transition:opacity .2s}
.rch .links a:hover{opacity:1}
.rch .acts{display:flex;align-items:center;gap:8px}
.rch .btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 16px;border-radius:8px;border:1px solid oklch(34% 0.015 252);background:oklch(21% 0.015 252 / .85);color:var(--ink);font-size:14px;font-weight:500;cursor:pointer;transition:background .2s,transform .2s}
.rch .btn:hover{background:oklch(26% 0.015 252)}
.rch .btn.pri{border-color:transparent;background:var(--route);color:oklch(97% 0.006 252);font-weight:600}
.rch .btn.pri:hover{background:var(--route2);transform:translateY(-1px)}
.rch .btn:focus-visible,.rch .links a:focus-visible,.rch .brand:focus-visible{outline:2px solid oklch(75% 0.16 256);outline-offset:2px}
.rch .hero{position:absolute;z-index:6;left:0;right:0;top:84px;text-align:center;padding:0 16px}
.rch .kick{display:inline-flex;align-items:center;gap:8px;font-size:12px;font-weight:600;letter-spacing:.08em;color:var(--ink2)}
.rch .kick i{width:6px;height:6px;border-radius:50%;background:oklch(75% 0.16 256)}
.rch h1{margin:14px auto 0;font-size:clamp(2.25rem,5.5vw,4.25rem);line-height:1.08;letter-spacing:-0.03em;font-weight:700;text-wrap:balance;max-width:18ch}
.rch h1 .w{display:inline-block}
.rch h1 em{font-style:italic;color:oklch(75% 0.16 256)}
.rch .ph{position:relative;white-space:nowrap}
.rch .ph::after{content:"";position:absolute;z-index:-1;left:-.04em;right:-.04em;bottom:.08em;height:.28em;border-radius:.08em;background:var(--rline);transform:scaleX(0);transform-origin:0 50%;opacity:0}
.rch .ph.hit::after{animation:rch-mark 1.8s cubic-bezier(.5,0,.2,1)}
.rch .ph.lit::after{transform:none;opacity:1}
@keyframes rch-mark{0%{transform:scaleX(0);opacity:1}28%{transform:scaleX(1);opacity:1}76%{transform:scaleX(1);opacity:1}100%{transform:scaleX(1);opacity:0}}
.rch .lead{max-width:680px;margin:16px auto 0;font-size:16px;line-height:1.6;color:var(--muted);text-wrap:pretty}
.rch .ctas{display:flex;flex-wrap:wrap;justify-content:center;gap:12px;margin-top:20px}
.rch .beacon{position:absolute;z-index:5;left:50%;top:350px;width:54px;height:54px;margin-left:-27px}
.rch .btile{width:100%;height:100%;border-radius:14px;background:var(--route);color:oklch(97% 0.006 252);display:grid;place-items:center;border:1px solid oklch(65% 0.15 256 / 0.4)}
.rch .compose{position:absolute;z-index:5;left:50%;top:418px;pointer-events:none}
.rch .cen{position:absolute;left:0;top:0;transform:translateX(-50%);width:max-content}
.rch .cbox{display:flex;align-items:center;gap:8px;height:30px;padding:0 12px 0 6px;border-radius:999px;background:var(--panel);color:var(--ink);border:1px solid oklch(34% 0.015 252);font-size:13px;white-space:nowrap;transform:scale(0);transform-origin:50% 0}
.rch .cbox .lab{height:20px;padding:0 8px;border-radius:999px;background:var(--tint);color:oklch(84% 0.1 256);font:500 11px/20px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.rch .caret{width:1.5px;height:14px;margin-left:-4px;background:oklch(75% 0.16 256);animation:rch-blink 1s steps(1) infinite}
@keyframes rch-blink{50%{opacity:0}}
.rch .crowd{position:absolute;z-index:2;left:0;right:0;top:450px;height:320px;pointer-events:none}
.rch .pw{position:absolute;left:0}
.rch .pe{width:100%;height:100%;will-change:transform;transform-origin:50% 88%}
.rch .hp{position:relative;width:100%;height:100%}
.rch .pw img{display:block;width:100%;height:100%;transition:filter .45s,transform .5s cubic-bezier(.3,1.6,.5,1)}
.rch .ok{position:absolute;left:64%;top:8%;width:22px;height:22px;border-radius:50%;background:var(--route);box-shadow:0 0 0 2px var(--base);display:grid;place-items:center;transform:scale(0);transition:transform .45s cubic-bezier(.3,1.7,.5,1)}
.rch .ok svg{width:12px;height:12px}
.rch .pw.done .ok{transform:scale(1)}
.rch .tip{position:absolute;z-index:4;left:0;top:0;pointer-events:none;will-change:transform}
.rch .tip .cen{top:auto;bottom:0}
.rch .tbox{position:relative;display:flex;align-items:center;gap:8px;height:36px;padding:0 12px 0 8px;border-radius:10px;background:var(--panel);color:var(--ink);border:1px solid oklch(34% 0.015 252);font-size:13px;font-weight:600;white-space:nowrap;transform:scale(0);transform-origin:50% 100%}
.rch .tbox::after{content:"";position:absolute;left:50%;bottom:-5px;width:9px;height:9px;margin-left:-5px;background:var(--panel);border-right:1px solid oklch(34% 0.015 252);border-bottom:1px solid oklch(34% 0.015 252);transform:rotate(45deg)}
.rch .tbox.reply{font-weight:500}
.rch .tg{display:inline-flex;align-items:center;height:22px;padding:0 8px;border-radius:6px;font-size:12px;font-weight:600}
.rch .tg.caution{color:oklch(92% 0.05 85);background:oklch(34% 0.09 75)}
.rch .tg.route{color:oklch(87% 0.1 150);background:oklch(28% 0.08 150)}
.rch .tg.plain{color:oklch(91% 0.04 256);background:oklch(30% 0.09 256)}
@media (max-width:768px){
  .rch{height:640px;min-height:600px}
  .rch .links{display:none}
  .rch .hero{top:76px}
  .rch .beacon{top:340px}
  .rch .compose{top:404px}
  .rch .crowd{top:430px;height:210px}
}
@media (prefers-reduced-motion:reduce){.rch *{animation:none!important;transition:none!important}}
`;

export interface ColdEmailCrowdHeroProps {
  brand?: string;
  data?: Reach[];
  className?: string;
  onStartAnalyze?: () => void;
}

export function ColdEmailCrowdHero({
  brand = "Analyzt AI",
  data = DEFAULT_DATA,
  className = "",
  onStartAnalyze,
}: Readonly<ColdEmailCrowdHeroProps>) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = ref.current!;
    const $ = (s: string) => root.querySelector(s) as HTMLElement;
    const frozen = !!navigator.webdriver || matchMedia("(prefers-reduced-motion: reduce)").matches;
    const A: typeof animate | null = frozen ? null : animate;
    let seed = frozen ? 11 : Math.trunc(Math.random() * 1e9);
    const rnd = () => {
      // Keep the seed a 32-bit unsigned value; the generator's output is unchanged.
      seed = (seed + 0x6d2b79f5) >>> 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const ease = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);

    const fx = $(".fx") as HTMLCanvasElement;
    const g = fx.getContext("2d")!;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    let W = root.clientWidth;
    let H = root.clientHeight;
    const size = () => {
      W = root.clientWidth;
      H = root.clientHeight;
      fx.width = W * dpr;
      fx.height = H * dpr;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    size();
    const ro = new ResizeObserver(size);
    ro.observe(root);

    const AC = getComputedStyle(root).getPropertyValue("--ac").trim() || "59,130,246";
    const COL = `rgb(${AC})`;
    const al = (o: number) => `rgba(${AC},${o})`;
    const BY = 377;
    const TOP = 450;
    const BH = 320;

    const crowd = $(".crowd");
    const P: Array<{
      el: HTMLElement;
      pe: HTMLElement;
      hp: HTMLElement;
      img: HTMLImageElement;
      t: number;
      depth: number;
      w: number;
      h: number;
      dir: number;
      speed: number;
      x: number;
      v: number;
      state: string;
      reached: boolean;
      ph: number;
      f: number;
      bob: number;
      px: number;
    }> = [];
    crowd.innerHTML = "";
    const fade = (p: (typeof P)[number]) =>
      `blur(${Math.max(0, (74 - p.t) * 0.04).toFixed(2)}px) opacity(${(0.35 + 0.55 * p.depth).toFixed(2)})`;

    function place(p: (typeof P)[number], anywhere: boolean) {
      p.t = 31 + rnd() * 54;
      p.depth = (p.t - 31) / 54;
      p.w = 88 + (p.t - 31.8) * 1.15;
      p.h = p.w * 1.2;
      p.dir = rnd() < 0.5 ? 1 : -1;
      p.speed = 84 / (14 + rnd() * 26);
      const edge = p.dir > 0 ? -10 : 110;
      p.x = anywhere ? -4 + rnd() * 108 : edge;
      p.v = 1;
      p.state = "walk";
      p.reached = false;
      p.ph = rnd() * 6.283;
      p.f = 0.8 + p.speed * 0.14;
      p.bob = 0;
      p.px = (p.x / 100) * W;
      p.el.className = "pw";
      p.el.style.cssText = `top:${p.t.toFixed(2)}%;width:${p.w.toFixed(1)}px;height:${p.h.toFixed(1)}px;z-index:${Math.trunc(p.t)}`;
      p.img.src = PROJECT_FILES[Math.trunc(rnd() * PROJECT_FILES.length)];
      p.img.style.filter = fade(p);
      p.img.style.transform = "none";
    }

    for (let i = 0; i < 28; i++) {
      const el = document.createElement("div");
      el.innerHTML =
        '<div class="pe"><div class="hp"><img alt="" draggable="false" decoding="async"><i class="ok"><svg viewBox="0 0 24 24"><path fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" d="M5 12.5l4.5 4.5L19 7.5"/></svg></i></div></div>';
      crowd.appendChild(el);
      const p = {
        el,
        pe: el.firstChild as HTMLElement,
        hp: el.firstChild!.firstChild as HTMLElement,
        img: el.querySelector("img")!,
        t: 0,
        depth: 0,
        w: 0,
        h: 0,
        dir: 1,
        speed: 1,
        x: 0,
        v: 1,
        state: "walk",
        reached: false,
        ph: 0,
        f: 1,
        bob: 0,
        px: 0,
      };
      place(p, true);
      P.push(p);
    }

    const head = (p: (typeof P)[number]) => [p.px, TOP + (BH * p.t) / 100 - p.h / 2 + p.h * 0.28 + p.bob];

    const S: Array<{
      tip: HTMLElement;
      box: HTMLElement;
      p: (typeof P)[number] | null;
      d?: Reach;
      t0?: number;
      st?: number;
      ly?: number;
      hx?: number;
      ty?: number;
    }> = [0, 1, 2].map(() => {
      const tip = document.createElement("div");
      tip.className = "tip";
      tip.innerHTML = '<div class="cen"><div class="tbox"></div></div>';
      root.appendChild(tip);
      return { tip, box: tip.querySelector(".tbox") as HTMLElement, p: null };
    });

    const btile = $(".btile");
    const cbox = $(".cbox");
    const clab = $(".cbox .lab");
    const ctxt = $(".cbox .txt");
    let comp: { d: Reach; t0: number; n: number } | null = null;

    const pop = (el: HTMLElement, on: boolean) => {
      if (A) {
        A(
          el,
          { scale: on ? [0, 1] : [1, 0], opacity: on ? [0, 1] : [1, 0] },
          on ? { type: "spring", stiffness: 420, damping: 22 } : { duration: 0.2 },
        );
      } else {
        el.style.transform = `scale(${on ? 1 : 0})`;
        el.style.opacity = on ? "1" : "0";
      }
    };

    const flip = (s: (typeof S)[number]) => {
      const d = s.d!;
      const set = () => {
        s.box.className = "tbox reply";
        s.box.innerHTML = `<span class="tg ${d.rc}">${d.rtag}</span>${d.reply}`;
      };
      if (A) {
        A(s.box, { rotateX: [0, 90] }, { duration: 0.14, ease: "easeIn" }).then(() => {
          set();
          A(s.box, { rotateX: [-90, 0] }, { type: "spring", stiffness: 480, damping: 20 });
        });
      } else {
        set();
      }
    };

    const hop = (p: (typeof P)[number]) => {
      A?.(p.hp, { y: [0, -22, 0], scale: [1, 1.06, 1] }, { duration: 0.55, ease: [0.3, 0, 0.3, 1] });
    };
    const bump = (k: number) => {
      A?.(btile, { scale: [1, k, 1] }, { duration: 0.45, ease: [0.3, 0, 0.2, 1] });
    };
    const hit = (c: string) => {
      if (frozen) return;
      const e = $("." + c);
      e.classList.remove("hit");
      e.getBoundingClientRect(); // force a reflow so the "hit" animation restarts
      e.classList.add("hit");
    };

    let side = 1;
    let di = 0;
    let nextAt = 0.6;

    function pick() {
      const act = S.filter((s) => s.p).map((s) => s.p!.px);
      const cx = W / 2;
      const ok = (p: (typeof P)[number]) => {
        if (p.state !== "walk" || p.reached || p.t < 47) return false;
        const f = p.px + ((p.dir * p.speed) / 100) * W * 2.4;
        return (
          p.px > W * 0.14 &&
          p.px < W * 0.86 &&
          f > W * 0.1 &&
          f < W * 0.9 &&
          Math.abs(p.px - cx) > 110 &&
          act.every((a) => Math.abs(a - p.px) > 320)
        );
      };
      let c = P.filter(ok);
      const pref = c.filter((p) => (p.px - cx) * side > 0);
      if (pref.length) c = pref;
      if (!c.length) return null;
      side = -side;
      return c[Math.trunc(rnd() * c.length)];
    }

    function start(now: number) {
      const s = S.find((item) => !item.p);
      if (!s) {
        nextAt = now + 0.2;
        return;
      }
      const p = pick();
      if (!p) {
        nextAt = now + 0.3;
        return;
      }
      s.p = p;
      s.d = data[di++ % data.length];
      s.t0 = now;
      s.st = 0;
      s.ly = 0;
      nextAt = now + 2.4;
      p.state = "locked";
      p.el.style.zIndex = "200";
      p.img.style.filter = "none";
      p.img.style.transform = "scale(1.07)";
    }

    const envelope = (x: number, y: number, rot: number, sc: number) => {
      g.save();
      g.translate(x, y);
      g.rotate(rot);
      g.scale(sc, sc);
      g.globalAlpha = 1;
      g.setLineDash([]);
      g.shadowColor = al(0.55);
      g.shadowBlur = 14;
      g.fillStyle = "#1e293b";
      g.strokeStyle = COL;
      g.lineWidth = 2;
      g.lineJoin = "round";
      g.beginPath();
      g.roundRect(-14, -10, 28, 20, 4);
      g.fill();
      g.shadowBlur = 0;
      g.stroke();
      g.beginPath();
      g.moveTo(-11, -6);
      g.lineTo(0, 2);
      g.lineTo(11, -6);
      g.stroke();
      g.restore();
    };

    // Quadratic curve from the beacon (W/2, BY) up to a walker's head at (hx, hy).
    const reachCurve = (hx: number, hy: number) => {
      const P0 = [W / 2, BY];
      const P1 = [(P0[0] + hx) / 2, Math.min(BY, hy) - (24 + Math.abs(hx - P0[0]) * 0.07)];
      const B = (u: number) => {
        const v = 1 - u;
        return [
          v * v * P0[0] + 2 * v * u * P1[0] + u * u * hx,
          v * v * P0[1] + 2 * v * u * P1[1] + u * u * hy,
        ];
      };
      const seg = (u0: number, u1: number, n: number) => {
        g.beginPath();
        for (let i = 0; i <= n; i++) {
          const q = B(u0 + ((u1 - u0) * i) / n);
          if (i) g.lineTo(q[0], q[1]);
          else g.moveTo(q[0], q[1]);
        }
        g.stroke();
      };
      return { B, seg };
    };
    type Curve = ReturnType<typeof reachCurve>;

    const drawLockRing = (p: (typeof P)[number], a: number, now: number, hx: number, hy: number) => {
      const R = p.w * 0.27;
      const k = Math.min(1, a / 0.5);
      const e = 1 - Math.pow(1 - k, 3);
      g.save();
      g.translate(hx, hy);
      g.rotate(now * 1.2);
      g.globalAlpha = 0.9 * k;
      g.lineWidth = 2;
      g.setLineDash([R * 0.5, R * 0.285]);
      g.beginPath();
      g.arc(0, 0, R * (2.2 - 1.2 * e), 0, 6.2832);
      g.stroke();
      g.restore();
    };

    const drawTrail = (a: number, now: number, { seg }: Curve) => {
      g.save();
      g.lineWidth = 1.2;
      if (a < 3.75) {
        g.globalAlpha = 0.55;
        g.setLineDash([3, 6]);
        g.lineDashOffset = -now * 24;
        seg(0, Math.min(1, a / 0.6), 28);
      } else {
        g.globalAlpha = 0.35 * Math.min(1, (6.2 - a) / 0.4);
        seg(0, 1, 28);
      }
      g.restore();
    };

    const drawBeam = (a: number, { B, seg }: Curve) => {
      const u = ease((a - 2.9) / 0.85);
      g.save();
      g.shadowColor = al(0.8);
      g.shadowBlur = 12;
      for (let i = 0; i < 12; i++) {
        const u1 = u - (0.44 * i) / 12;
        const u0 = u - (0.44 * (i + 1)) / 12;
        if (u1 <= 0) break;
        const f = 1 - i / 12;
        g.globalAlpha = f * 0.22;
        g.lineWidth = 14 * f;
        seg(Math.max(0, u0), u1, 3);
        g.globalAlpha = f * 0.9;
        g.lineWidth = 5 * f + 1;
        seg(Math.max(0, u0), u1, 3);
      }
      g.restore();
      const q = B(u);
      const q2 = B(Math.min(1, u + 0.02));
      const dx = q2[0] - q[0];
      envelope(
        q[0],
        q[1],
        Math.atan2(q2[1] - q[1], Math.abs(dx) || 1e-6) * (dx >= 0 ? 1 : -1) * 0.6,
        Math.min(1, (a - 2.9) / 0.15),
      );
    };

    const drawRipple = (p: (typeof P)[number], a: number, hx: number, hy: number) => {
      const k = (a - 3.75) / 0.65;
      const e = 1 - Math.pow(1 - k, 3);
      g.save();
      g.globalAlpha = 1 - k;
      g.lineWidth = 2.5;
      g.beginPath();
      g.arc(hx, hy, p.w * 0.2 + e * p.w * 0.3, 0, 6.2832);
      g.stroke();
      g.restore();
    };

    const drawReturn = (a: number, { B }: Curve) => {
      const u = 1 - ease((a - 5.3) / 0.7);
      g.save();
      const q = B(u);
      g.globalAlpha = 1;
      g.shadowColor = al(0.8);
      g.shadowBlur = 12;
      g.fillStyle = COL;
      g.beginPath();
      g.arc(q[0], q[1], 6, 0, 6.2832);
      g.fill();
      g.shadowBlur = 0;
      g.fillStyle = "#f8fafc";
      g.beginPath();
      g.arc(q[0], q[1], 2.4, 0, 6.2832);
      g.fill();
      g.restore();
    };

    function drawReach(s: (typeof S)[number], a: number, now: number, hx: number, hy: number) {
      const p = s.p!;
      const curve = reachCurve(hx, hy);
      g.strokeStyle = COL;
      g.lineCap = "round";
      if (a < 3.75) drawLockRing(p, a, now, hx, hy);
      if (a < 6.2) drawTrail(a, now, curve);
      if (a >= 2.9 && a < 3.75) drawBeam(a, curve);
      if (a >= 3.75 && a < 4.4) drawRipple(p, a, hx, hy);
      if (a >= 5.3 && a < 6) drawReturn(a, curve);
    }

    let mx = 0;
    let tmx = 0;
    const onMove = (e: PointerEvent) => {
      tmx = (e.clientX - root.getBoundingClientRect().left) / W - 0.5;
    };
    addEventListener("pointermove", onMove);

    const WALK_SPEED: Record<string, number> = { walk: 1, locked: 0.45 };

    function moveWalkers(now: number, dt: number, draw: boolean) {
      mx += (tmx - mx) * Math.min(1, dt * 4);
      for (const p of P) {
        const tv = WALK_SPEED[p.state] ?? 0;
        p.v += (tv - p.v) * Math.min(1, dt * 5);
        p.x += p.dir * p.speed * p.v * dt;
        if ((p.x > 111 || p.x < -11) && p.state === "walk") place(p, false);
        const s = Math.sin(now * Math.PI * p.f + p.ph);
        p.bob = -Math.abs(s) * (1.5 + 2.5 * p.depth) * p.v;
        p.px = (p.x / 100) * W - mx * p.depth * W * 0.02;
        if (draw) {
          p.pe.style.transform = `translate3d(${(p.px - p.w / 2).toFixed(1)}px,${(-p.h / 2 + p.bob).toFixed(1)}px,0) rotate(${(s * 0.7 * p.v).toFixed(2)}deg)`;
        }
      }
    }

    // A signal's timeline: each step runs once, in order, when the signal's age passes its time.
    type Signal = (typeof S)[number];
    const STEPS: ReadonlyArray<readonly [number, (s: Signal, now: number) => void]> = [
      [0.9, (s) => {
        const d = s.d!;
        s.box.className = "tbox";
        s.box.innerHTML = `<span class="tg ${d.tc}">${d.tag}</span>${d.signal}`;
        pop(s.box, true);
      }],
      [1.8, (s, now) => {
        const d = s.d!;
        comp = { d, t0: now, n: -1 };
        clab.textContent = d.lab;
        ctxt.textContent = "";
        pop(cbox, true);
      }],
      [2.9, (s) => {
        if (comp?.d === s.d!) {
          pop(cbox, false);
          comp = null;
        }
        bump(1.16);
        hit("p1");
      }],
      [3.75, (s) => {
        const p = s.p!;
        p.state = "read";
        p.reached = true;
        p.img.style.filter = `drop-shadow(0 0 14px ${al(0.6)})`;
        hop(p);
      }],
      [4.45, (s) => {
        flip(s);
        hit("p2");
      }],
      [6, (s) => {
        bump(1.1);
        s.p!.el.classList.add("done");
      }],
      [6.7, (s) => {
        const p = s.p!;
        pop(s.box, false);
        p.state = "walk";
        p.el.style.zIndex = String(Math.trunc(p.t));
        p.img.style.transform = "none";
        p.img.style.filter = `drop-shadow(0 0 8px ${al(0.45)})`;
      }],
    ];

    function advance(s: Signal, a: number, now: number) {
      while (s.st! < STEPS.length && a >= STEPS[s.st!][0]) {
        const run = STEPS[s.st!][1];
        s.st = s.st! + 1;
        run(s, now);
      }
    }

    // Lift a tooltip when it would overlap an older one.
    const overlapsOlderTip = (s: Signal, hx: number) =>
      S.some(
        (o) =>
          o !== s &&
          o.p &&
          o.t0! < s.t0! &&
          Math.abs((o.hx ?? 0) - hx) < 340 &&
          Math.abs((o.ty ?? 0) - s.ty!) < 46,
      );

    function drawSignal(s: Signal, a: number, now: number, dt: number) {
      const p = s.p!;
      const [hx, hy] = head(p);
      s.hx = hx;
      s.ty = hy - p.h * 0.21 - 14;
      const lift = overlapsOlderTip(s, hx) ? -46 : 0;
      s.ly = (s.ly ?? 0) + (lift - (s.ly ?? 0)) * Math.min(1, dt * 8);
      s.tip.style.transform = `translate(${hx.toFixed(1)}px,${(s.ty + s.ly).toFixed(1)}px)`;
      drawReach(s, a, now, hx, hy);
    }

    function typeCompose(now: number) {
      if (!comp) return;
      const L = comp.d.line;
      const n = Math.ceil(Math.min(1, (now - comp.t0) / 0.8) * L.length);
      if (n !== comp.n) {
        comp.n = n;
        ctxt.textContent = L.slice(0, n);
      }
    }

    function tick(now: number, dt: number, draw: boolean) {
      moveWalkers(now, dt, draw);
      if (now >= nextAt) start(now);
      if (draw) g.clearRect(0, 0, W, H);

      for (const s of S) {
        if (!s.p) continue;
        const a = now - s.t0!;
        advance(s, a, now);
        if (a >= 7.1) {
          s.p = null;
          continue;
        }
        if (draw) drawSignal(s, a, now, dt);
      }
      typeCompose(now);
    }

    let raf = 0;
    if (frozen) {
      let i = 0;
      for (; i < 1500; i++) {
        tick(i / 60, 1 / 60, false);
        if (i > 420 && S.filter((s) => s.p).length > 1 && S.some((s) => s.p && i / 60 - s.t0! > 3.32 && i / 60 - s.t0! < 3.4)) break;
      }
      tick(i / 60, 0, true);
      $(".p1").classList.add("lit");
    } else {
      animate(
        root.querySelectorAll("h1 .w"),
        { opacity: [0, 1], y: [24, 0] },
        { duration: 0.7, ease: [0.2, 0.7, 0.2, 1], delay: stagger(0.06) },
      );
      animate(
        root.querySelectorAll(".kick,.lead,.ctas"),
        { opacity: [0, 1], y: [14, 0] },
        { duration: 0.65, ease: [0.2, 0.7, 0.2, 1], delay: stagger(0.08, { startDelay: 0.2 }) },
      );
      animate(btile, { scale: [0, 1] }, { type: "spring", stiffness: 300, damping: 16, delay: 0.4 });
      animate(crowd, { opacity: [0, 1] }, { duration: 0.8 });
      let last = performance.now();
      let now = 0;
      const loop = (ms: number) => {
        const dt = Math.min(0.25, Math.max(0, (ms - last) / 1000));
        last = ms;
        now += dt;
        tick(now, dt, true);
        raf = requestAnimationFrame(loop);
      };
      loop(last);
    }

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      removeEventListener("pointermove", onMove);
      S.forEach((s) => s.tip.remove());
      crowd.innerHTML = "";
    };
  }, [data]);

  return (
    <section ref={ref} className={`rch ${className}`} aria-label="Analyzt AI overview">
      <style>{CSS}</style>
      <div className="bg" aria-hidden="true">
        <i className="b1" />
        <i className="b2" />
        <i className="b3" />
        <i className="b4" />
      </div>
      <header className="nav">
        <div className="in">
          <a className="brand" href="#analyzer">
            <Code2 size={20} aria-hidden="true" />
            {brand}
          </a>
          <nav className="links" aria-label="Page sections">
            <a href="#analyzer">Analyzer</a>
            <a href="#suggestions">AI Suggestions</a>
            <a href="#findings">Findings</a>
          </nav>
          <div className="acts">
            <a
              className="btn pri"
              href="#analyzer"
              onClick={(e) => {
                if (onStartAnalyze) {
                  e.preventDefault();
                  onStartAnalyze();
                }
              }}
            >
              Analyze a repo
            </a>
          </div>
        </div>
      </header>
      <div className="hero">
        <span className="kick">
          <i aria-hidden="true" />
          <span>Static analysis + LLM-powered RAG</span>
        </span>
        <h1>
          <span className="ph p1">
            <span className="w">Static</span> <span className="w">analysis</span>
          </span>{" "}
          <span className="w">that</span>{" "}
          <span className="ph p2">
            <em>
              <span className="w">ships</span> <span className="w">fixes.</span>
            </em>
          </span>
        </h1>
        <p className="lead">
          {brand} scans your repository with radon, pylint, and AST heuristics, indexes chunks in
          ChromaDB, and generates grounded refactoring diffs with a local or hosted LLM.
        </p>
        <div className="ctas">
          <a
            className="btn pri"
            href="#analyzer"
            onClick={(e) => {
              if (onStartAnalyze) {
                e.preventDefault();
                onStartAnalyze();
              }
            }}
          >
            Start analyzing
          </a>
          <a className="btn" href="#findings">
            View findings below
          </a>
        </div>
      </div>
      <div className="crowd" aria-hidden="true" />
      <div aria-hidden="true">
        <canvas className="fx" />
      </div>
      <div className="beacon" aria-hidden="true">
        <div className="btile">
          <Sparkles size={24} aria-hidden="true" />
        </div>
      </div>
      <div className="compose" aria-hidden="true">
        <div className="cen">
          <div className="cbox">
            <span className="lab" />
            <span className="txt" />
            <i className="caret" />
          </div>
        </div>
      </div>
    </section>
  );
}

export default ColdEmailCrowdHero;
