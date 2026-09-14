import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { HandoffDetail, ValidationResult } from '@/api/hooks'
import { HandoffWizard } from './HandoffWizard'

function baseProps() {
  return {
    target: 'claude' as const,
    onTargetChange: vi.fn(),
    budgetTokens: undefined,
    onBudgetChange: vi.fn(),
    onValidate: vi.fn(),
    validating: false,
    validation: undefined,
    overrideWarnings: false,
    onOverrideWarningsChange: vi.fn(),
    onCreate: vi.fn(),
    creating: false,
    handoff: undefined,
    onCopy: vi.fn(),
    downloadJsonUrl: undefined,
    downloadMarkdownUrl: undefined,
  }
}

describe('HandoffWizard', () => {
  it('calls onValidate when the Validate button is pressed', () => {
    const onValidate = vi.fn()
    render(<HandoffWizard {...baseProps()} onValidate={onValidate} />)

    fireEvent.click(screen.getByRole('button', { name: /validate/i }))

    expect(onValidate).toHaveBeenCalled()
  })

  it('keeps Create disabled on a blocking failure, with no override option', () => {
    const validation: ValidationResult = {
      ok: false,
      has_warnings: false,
      minimum_budget_tokens: null,
      checks: [
        { id: 'GOAL_PRESENT', message: 'No goal set.', passed: false, severity: 'blocking' },
      ],
    }
    render(<HandoffWizard {...baseProps()} validation={validation} />)

    expect(screen.getByText('No goal set.')).toBeInTheDocument()
    expect(screen.queryByText(/create anyway/i)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /create handoff/i })).toBeDisabled()
  })

  it('lets the user override a warning-only validation and create the handoff', () => {
    const onCreate = vi.fn()
    const onOverrideWarningsChange = vi.fn()
    const validation: ValidationResult = {
      ok: false,
      has_warnings: true,
      minimum_budget_tokens: null,
      checks: [
        { id: 'FAILURES_CAPTURED', message: 'No failed attempts captured.', passed: false, severity: 'warning' },
      ],
    }
    const { rerender } = render(
      <HandoffWizard {...baseProps()} validation={validation} onCreate={onCreate} onOverrideWarningsChange={onOverrideWarningsChange} />,
    )

    expect(screen.getByRole('button', { name: /create handoff/i })).toBeDisabled()

    fireEvent.click(screen.getByText(/create anyway/i))
    expect(onOverrideWarningsChange).toHaveBeenCalledWith(true)

    rerender(
      <HandoffWizard
        {...baseProps()}
        validation={validation}
        overrideWarnings
        onCreate={onCreate}
        onOverrideWarningsChange={onOverrideWarningsChange}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /create handoff/i }))
    expect(onCreate).toHaveBeenCalled()
  })

  it('renders the created handoff with copy and download actions', () => {
    const onCopy = vi.fn()
    const handoff: HandoffDetail = {
      id: 'hnd_1',
      target: 'claude',
      budget_tokens: null,
      content_markdown: '# Handoff\n\nDo the thing.',
      created_at: '2026-09-14T00:00:00Z',
      quality_score: 0.87,
      warnings_overridden: false,
      validation: [],
      full_context_token_estimate: { value: 1000, method: 'heuristic_v1', is_estimate: true },
      output_token_estimate: { value: 250, method: 'heuristic_v1', is_estimate: true },
      source_token_estimate: null,
    }

    render(
      <HandoffWizard
        {...baseProps()}
        handoff={handoff}
        onCopy={onCopy}
        downloadJsonUrl="https://api.example/json"
        downloadMarkdownUrl="https://api.example/md"
      />,
    )

    expect(screen.getByText('250 tokens')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /json/i })).toHaveAttribute('href', 'https://api.example/json')
    expect(screen.getByRole('link', { name: /markdown/i })).toHaveAttribute('href', 'https://api.example/md')

    fireEvent.click(screen.getByRole('button', { name: /copy/i }))
    expect(onCopy).toHaveBeenCalled()
  })
})
