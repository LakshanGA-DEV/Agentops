"use client";

import { Bot, Boxes, Globe2, Radio } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { percent } from "@/lib/format";
import { useReducedMotion } from "@/lib/hooks";
import type { AgentTotals } from "@/lib/types";
import { Mark } from "./brand";
import { cx, type Icon } from "./ui";

const POINTS = 170;
const CARDS = [
  { place: "sm:left-[3%] sm:top-[9%]", at: [-0.62, -0.62], border: "border-gold/70 shadow-[0_0_22px_-8px_#f7b52c]", tone: "text-gold", icon: Boxes },
  { place: "sm:right-[2%] sm:top-[10%]", at: [0.62, -0.6], border: "border-rose/70 shadow-[0_0_22px_-8px_#ff5c9d]", tone: "text-rose", icon: Radio },
  { place: "sm:left-[6%] sm:bottom-[7%]", at: [-0.56, 0.62], border: "border-violet/70 shadow-[0_0_22px_-8px_#b06bff]", tone: "text-violet", icon: Bot },
  { place: "sm:right-[4%] sm:bottom-[9%]", at: [0.58, 0.58], border: "border-ember/70 shadow-[0_0_22px_-8px_#ff8a2b]", tone: "text-ember", icon: Globe2 },
] as const satisfies readonly { place: string; at: readonly [number, number]; border: string; tone: string; icon: Icon }[];

/**
 * The agent network. Every visual element stands for stored data: the share of red points is the failure rate of the
 * chosen period, each card is an agent, and pulses travel only towards agents that are running at this moment.
 */
export function AgentGlobe({ agents, failureRate, activeIds }: { agents: AgentTotals[]; failureRate: number | null; activeIds: Set<string> }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const reduced = useReducedMotion();
  const shown = agents.slice(0, 4);
  const activity = shown.map((a) => activeIds.has(a.agent_id)).join();

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const running = activity.split(",").map((v) => v === "true");
    const red = Math.round((failureRate ?? 0) * POINTS);
    const golden = Math.PI * (3 - Math.sqrt(5));
    const points = Array.from({ length: POINTS }, (_, i) => {
      const y = 1 - (i / (POINTS - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      return { x: Math.cos(golden * i) * r, y, z: Math.sin(golden * i) * r, bad: (i * 37) % POINTS < red };
    });
    const links = points.flatMap((a, i) => points.slice(i + 1).flatMap((b, k) => {
      const d = (a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2;
      return d < 0.085 ? [[i, i + 1 + k] as const] : [];
    }));
    let width = 0;
    let height = 0;
    let frame = 0;
    let visible = true;

    const resize = () => {
      const box = canvas.getBoundingClientRect();
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      width = box.width;
      height = box.height;
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      if (reduced) draw(0);
    };

    const ring = (cx0: number, cy: number, rx: number, ry: number, tilt: number, color: string, line: number, from: number, to: number, glow: number) => {
      context.save();
      context.translate(cx0, cy);
      context.rotate(tilt);
      context.beginPath();
      context.ellipse(0, 0, rx, ry, 0, from, to);
      context.strokeStyle = color;
      context.lineWidth = line;
      context.shadowColor = color;
      context.shadowBlur = glow;
      context.stroke();
      context.restore();
    };

    function draw(time: number) {
      if (!context) return;
      context.clearRect(0, 0, width, height);
      const x0 = width / 2;
      const y0 = height / 2;
      const radius = Math.min(height * 0.335, width * 0.25);
      const spin = time * 0.00016;
      ring(x0, y0, radius * 1.95, radius * 0.95, -0.35, "rgba(255,60,60,0.4)", 1.1, 0, Math.PI * 2, 6);
      ring(x0, y0, radius * 1.62, radius * 1.18, 0.5, "rgba(255,138,43,0.28)", 1, 0, Math.PI * 2, 4);
      ring(x0, y0, radius * 1.42, radius * 0.4, 0.13, "rgba(247,181,44,0.75)", 1.6, Math.PI, Math.PI * 2, 8);

      const body = context.createRadialGradient(x0 - radius * 0.35, y0 - radius * 0.45, radius * 0.1, x0, y0, radius);
      body.addColorStop(0, "rgba(120,30,110,0.55)");
      body.addColorStop(0.55, "rgba(26,14,62,0.88)");
      body.addColorStop(1, "rgba(20,60,170,0.55)");
      context.save();
      context.beginPath();
      context.arc(x0, y0, radius, 0, Math.PI * 2);
      context.fillStyle = body;
      context.shadowColor = "rgba(190,70,220,0.75)";
      context.shadowBlur = 34;
      context.fill();
      context.restore();
      const rim = context.createLinearGradient(x0 - radius, y0 - radius, x0 + radius, y0 + radius);
      rim.addColorStop(0, "#ff4d79");
      rim.addColorStop(0.5, "#b06bff");
      rim.addColorStop(1, "#38b0ff");
      context.beginPath();
      context.arc(x0, y0, radius, 0, Math.PI * 2);
      context.strokeStyle = rim;
      context.lineWidth = 2;
      context.stroke();

      const cos = Math.cos(spin);
      const sin = Math.sin(spin);
      const flat = points.map((q) => ({ x: x0 + (q.x * cos + q.z * sin) * radius * 0.96, y: y0 + q.y * radius * 0.96, z: q.z * cos - q.x * sin, bad: q.bad }));
      context.lineWidth = 0.7;
      for (const [a, b] of links) {
        const from = flat[a]!;
        const to = flat[b]!;
        const depth = (from.z + to.z) / 2;
        if (depth < -0.15) continue;
        context.strokeStyle = from.bad || to.bad ? `rgba(255,80,100,${0.16 + depth * 0.42})` : `rgba(130,140,255,${0.12 + depth * 0.36})`;
        context.beginPath();
        context.moveTo(from.x, from.y);
        context.lineTo(to.x, to.y);
        context.stroke();
      }
      for (const q of flat) {
        if (q.z < -0.15) continue;
        context.fillStyle = q.bad ? `rgba(255,70,92,${0.45 + q.z * 0.55})` : `rgba(120,205,255,${0.3 + q.z * 0.6})`;
        context.beginPath();
        context.arc(q.x, q.y, q.bad ? 2.5 : 1.7, 0, Math.PI * 2);
        context.fill();
      }
      ring(x0, y0, radius * 1.42, radius * 0.4, 0.13, "#f7b52c", 4.5, 0.12, Math.PI - 0.12, 14);

      CARDS.slice(0, running.length).forEach((card, i) => {
        if (!running[i] || width < 560) return;
        const tx = x0 + card.at[0] * width * 0.5;
        const ty = y0 + card.at[1] * height * 0.5;
        const angle = Math.atan2(ty - y0, tx - x0);
        const sx = x0 + Math.cos(angle) * radius;
        const sy = y0 + Math.sin(angle) * radius;
        context.strokeStyle = "rgba(247,181,44,0.5)";
        context.lineWidth = 1.4;
        context.beginPath();
        context.moveTo(sx, sy);
        context.lineTo(tx, ty);
        context.stroke();
        const t = (time * 0.0007) % 1;
        context.fillStyle = "#ffe39a";
        context.beginPath();
        context.arc(sx + (tx - sx) * t, sy + (ty - sy) * t, 3, 0, Math.PI * 2);
        context.fill();
      });
    }

    const loop = (time: number) => {
      draw(time);
      if (visible && !document.hidden) frame = requestAnimationFrame(loop);
    };
    const start = () => {
      cancelAnimationFrame(frame);
      if (!reduced && visible && !document.hidden) frame = requestAnimationFrame(loop);
    };
    const watcher = new IntersectionObserver(([entry]) => {
      visible = entry?.isIntersecting ?? true;
      start();
    });
    const sizer = new ResizeObserver(resize);
    resize();
    sizer.observe(canvas);
    watcher.observe(canvas);
    document.addEventListener("visibilitychange", start);
    return () => {
      cancelAnimationFrame(frame);
      sizer.disconnect();
      watcher.disconnect();
      document.removeEventListener("visibilitychange", start);
    };
  }, [failureRate, activity, reduced]);

  return (
    <div className="relative">
      <canvas ref={canvasRef} aria-hidden className="block h-[260px] w-full sm:h-[430px]" />
      <Mark className="pointer-events-none absolute top-[130px] left-1/2 h-10 w-12 -translate-1/2 opacity-90 sm:top-[215px] sm:h-14 sm:w-[70px]" />
      <ul className="grid grid-cols-2 gap-2 sm:contents">
        {shown.map((agent, i) => {
          const card = CARDS[i]!;
          const active = activeIds.has(agent.agent_id);
          return (
            <li key={agent.agent_id} className={cx("min-w-0 sm:absolute", card.place)}>
              <Link href={`/agents/${agent.agent_id}`} className={cx("flex items-center gap-3 rounded-lg border bg-[#0d0c16]/92 px-3.5 py-2.5 transition-colors hover:bg-raised", card.border)}>
                <card.icon className={cx("size-7 shrink-0", card.tone)} aria-hidden />
                <span className="min-w-0"><span className="block truncate text-sm font-semibold">{agent.name}</span>
                  <span className="num text-[13px]"><span className="text-mint">{percent(agent.success_rate)}</span><span className="text-soft"> · {active ? "Running" : "Idle"}</span></span></span>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
