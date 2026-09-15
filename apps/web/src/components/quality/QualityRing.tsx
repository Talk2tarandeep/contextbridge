import type { QualityReport } from '@/api/hooks'
import { cn } from '@/lib/utils'

const RADIUS = 40
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

function bandColor(score: number): string {
  if (score >= 70) return 'stroke-emerald-500'
  if (score >= 40) return 'stroke-amber-500'
  return 'stroke-destructive'
}

/** A circular readout of the live quality score (PLAN §13, §17's "quality ring"). Pure
 * presentation: `quality` is exactly the `GET /projects/{id}/quality` response (or the same shape
 * embedded in `ProjectContext.live.quality`). */
export function QualityRing({ quality, size = 96 }: { quality: QualityReport; size?: number }) {
  const clamped = Math.max(0, Math.min(100, quality.score))
  const offset = CIRCUMFERENCE * (1 - clamped / 100)
  const showSubLabel = size >= 64

  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={`Quality score ${String(clamped)} out of 100`}>
      <svg viewBox="0 0 100 100" width={size} height={size} className="-rotate-90">
        <circle cx="50" cy="50" r={RADIUS} strokeWidth="8" fill="none" className="stroke-muted" />
        <circle
          cx="50"
          cy="50"
          r={RADIUS}
          strokeWidth="8"
          fill="none"
          strokeLinecap="round"
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={offset}
          className={cn('transition-[stroke-dashoffset] duration-500', bandColor(clamped))}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-semibold tabular-nums" style={{ fontSize: size * 0.24 }}>
          {clamped}
        </span>
        {showSubLabel ? <span className="text-[10px] text-muted-foreground">/ 100</span> : null}
      </div>
    </div>
  )
}

/** The per-dimension breakdown, each with its own reasons - "so the score is never a black box"
 * (CLAUDE.md's own framing of `domain/quality.py`). */
export function QualityDimensions({ quality }: { quality: QualityReport }) {
  const dimensions = quality.dimensions ?? []
  return (
    <div className="space-y-3">
      {dimensions.map((dimension) => (
        <div key={dimension.name} className="space-y-1">
          <div className="flex items-center justify-between text-sm">
            <span className="capitalize">{dimension.name.replaceAll('_', ' ')}</span>
            <span className="text-muted-foreground tabular-nums">{dimension.score}/100</span>
          </div>
          {dimension.reasons && dimension.reasons.length > 0 ? (
            <ul className="space-y-0.5 pl-3 text-xs text-muted-foreground">
              {dimension.reasons.map((reason) => (
                <li key={reason}>· {reason}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ))}
      {quality.penalty > 0 ? (
        <p className="text-xs text-muted-foreground">
          Content score {quality.content_score}, minus a {quality.penalty}-point live penalty.
        </p>
      ) : null}
    </div>
  )
}
