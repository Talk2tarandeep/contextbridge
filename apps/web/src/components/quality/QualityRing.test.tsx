import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { QualityReport } from '@/api/hooks'
import { QualityDimensions, QualityRing } from './QualityRing'

function makeQuality(overrides: Partial<QualityReport> = {}): QualityReport {
  return {
    score: 72,
    content_score: 72,
    penalty: 0,
    dimensions: [
      { name: 'goal_clarity', weight: 20, score: 100, reasons: [] },
      { name: 'tasks', weight: 20, score: 40, reasons: ['3 of 5 tasks have no description'] },
    ],
    ...overrides,
  }
}

describe('QualityRing', () => {
  it('shows the score out of 100', () => {
    render(<QualityRing quality={makeQuality({ score: 72 })} />)

    expect(screen.getByText('72')).toBeInTheDocument()
    expect(screen.getByText('/ 100')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Quality score 72 out of 100' })).toBeInTheDocument()
  })

  it('clamps an out-of-range score instead of drawing past a full circle', () => {
    render(<QualityRing quality={makeQuality({ score: 140 })} />)

    expect(screen.getByText('100')).toBeInTheDocument()
  })
})

describe('QualityDimensions', () => {
  it('lists each dimension with its score and reasons', () => {
    render(<QualityDimensions quality={makeQuality()} />)

    expect(screen.getByText('goal clarity')).toBeInTheDocument()
    expect(screen.getByText('100/100')).toBeInTheDocument()
    expect(screen.getByText('tasks')).toBeInTheDocument()
    expect(screen.getByText('40/100')).toBeInTheDocument()
    expect(screen.getByText(/3 of 5 tasks have no description/)).toBeInTheDocument()
  })

  it('shows the live penalty against the content score when one applies', () => {
    render(<QualityDimensions quality={makeQuality({ score: 52, content_score: 72, penalty: 20 })} />)

    expect(screen.getByText(/Content score 72, minus a 20-point live penalty/)).toBeInTheDocument()
  })

  it('shows no penalty line when there is none', () => {
    render(<QualityDimensions quality={makeQuality({ penalty: 0 })} />)

    expect(screen.queryByText(/live penalty/)).not.toBeInTheDocument()
  })
})
