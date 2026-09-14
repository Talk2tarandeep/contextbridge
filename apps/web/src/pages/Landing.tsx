import { ArrowRight, GitBranch, Layers, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

const pillars = [
  {
    icon: Layers,
    title: 'Structured context',
    text: 'Goals, decisions, tasks and failed approaches as typed, versioned records.',
  },
  {
    icon: GitBranch,
    title: 'Git-verified',
    text: 'What the context claims is checked against your real repository.',
  },
  {
    icon: ShieldCheck,
    title: 'Local-first',
    text: 'Project knowledge stays on your machine unless you choose otherwise.',
  },
]

export default function Landing() {
  return (
    <main className="mx-auto flex min-h-svh max-w-4xl flex-col justify-center gap-10 px-6 py-16">
      <header className="space-y-4">
        <Badge variant="secondary">MVP-1</Badge>
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">ContextBridge</h1>
        <p className="max-w-xl text-lg text-muted-foreground">
          Move your work, not your explanation.
        </p>
      </header>

      <section aria-label="Core ideas" className="grid gap-4 sm:grid-cols-3">
        {pillars.map(({ icon: Icon, title, text }) => (
          <Card key={title}>
            <CardHeader>
              <Icon className="mb-2 size-5 text-muted-foreground" aria-hidden="true" />
              <CardTitle>{title}</CardTitle>
              <CardDescription>{text}</CardDescription>
            </CardHeader>
          </Card>
        ))}
      </section>

      <div>
        <Button asChild>
          <Link to="/app/projects">
            Open dashboard
            <ArrowRight aria-hidden="true" />
          </Link>
        </Button>
      </div>
    </main>
  )
}
