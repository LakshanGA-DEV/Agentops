import { useId } from "react";

/** The AgentOps mark: a gold chevron with a folded right leg, redrawn as vector from the reference design. */
export function Mark({ className }: { className?: string }) {
  // Unique ids: a gradient that belongs to a hidden copy of the mark would not be painted.
  const id = useId();
  return (
    <svg viewBox="0 0 48 38" className={className} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}a`} x1="0" y1="1" x2="0.7" y2="0">
          <stop offset="0" stopColor="#e9900f" /><stop offset="1" stopColor="#ffe08a" />
        </linearGradient>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ffd15a" /><stop offset="1" stopColor="#b3540b" />
        </linearGradient>
      </defs>
      <path d="M20.5 1h7L11 37H0z" fill={`url(#${id}a)`} />
      <path d="M27.5 1 48 37H36.5L22 11.5z" fill={`url(#${id}b)`} />
      <path d="M15.5 28.5 30 22l4.2 7.4z" fill="#ffcf57" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-3">
      <Mark className="h-9 w-11 drop-shadow-[0_0_9px_rgb(247_181_44/0.45)]" />
      <span className="leading-tight">
        <span className="block text-[19px] font-semibold">AgentOps</span>
        <span className="block whitespace-nowrap text-[10.5px] text-mute">AI Agent Reliability Platform</span>
      </span>
    </span>
  );
}
