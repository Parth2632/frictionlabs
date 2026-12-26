// Thin typed wrapper over the FrictionLabs API. Types mirror the backend's report dict.
export const API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

export interface Project { id: number; name: string; base_url: string; audience_description: string }
export interface Traits {
  tech_literacy: 'low' | 'medium' | 'high'
  patience: number
  reading_style: 'skims' | 'careful'
  accessibility_needs: 'none' | 'screen_reader' | 'keyboard_only'
  language_comfort: 'native' | 'comfortable' | 'basic'
  device: string
  background: string
}
export interface Persona { id: number; name: string; source: string; project_id: number | null; traits: Traits }
export interface PersonaProgress { persona_run_id: number; name: string; steps: number; step_limit: number | null; outcome: string | null }
export interface TestRun {
  id: number; project_id: number; goal: string; status: string; model: string
  prompt_strategy: string; total_tokens: number; personas: PersonaProgress[]
}
export interface Evidence {
  step_id: number; persona: string; step_number: number; url: string
  action: { type: string }; outcome: string; screenshot_url: string | null; box?: number[] | null
}
export interface Friction {
  id: number; page: string; element: string; category: string; severity: number
  description: string; persona_hits: number; personas: string[]; audience_note: string
  evidence: Evidence[]; judged_by_model: boolean; fix: string | null; replay: string | null
}
export interface TimelineStep {
  step_id: number; step: number; url: string; intent: string | null
  action: Record<string, unknown>; outcome: string; confusion: number
  screenshot_url: string | null
}
export interface Report {
  test_run_id: number; goal: string; url: string; model: string; strategy: string
  status: string; total_tokens: number
  summary: {
    personas: number; completed: number; completion_rate: number; avg_steps: number
    friction_points: number; by_severity: Record<string, number>
  }
  personas: { name: string; outcome: string | null; steps: number; tokens: number; traits: Traits; stuck_note: string | null }[]
  friction: Friction[]
  coverage: { pages: string[]; steps: number }
  timeline: Record<string, TimelineStep[]>
}
export interface LiveStep {
  id: number; persona: string; persona_run_id: number; step: number; url: string
  intent: string | null; action: { type: string; [k: string]: unknown }; outcome: string
  confusion: number; screenshot_url: string | null
}

// The API sends a sentence for its own errors and a list of objects for validation errors.
// Nobody should be shown the raw list.
function readable(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (!Array.isArray(detail)) return ''
  return detail.map((d: { loc?: unknown[]; msg?: string }) =>
    `${String(d.loc?.at(-1) ?? 'input').replace(/_/g, ' ')}: ${d.msg}`).join('. ')
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(readable(body.detail) || `Request failed (${res.status})`)
  }
  return res.json()
}
const post = (body?: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body ?? {}) })

export const api = {
  config: () => call<{ benchmark_base_url: string; max_steps: number; model: string }>('/config'),
  createProject: (b: { base_url: string; audience_description: string }) =>
    call<Project>('/projects', post(b)),
  project: (id: number) => call<Project>(`/projects/${id}`),
  personas: (projectId: number) => call<Persona[]>(`/projects/${projectId}/personas`),
  generate: (projectId: number, count: number) =>
    call<Persona[]>(`/projects/${projectId}/personas/generate`, post({ count })),
  editPersona: (id: number, name: string, traits: Traits) =>
    call<Persona>(`/personas/${id}`, { method: 'PUT', body: JSON.stringify({ name, traits }) }),
  startRun: (b: { project_id: number; goal: string; persona_ids: number[]; strategy: string; max_steps?: number; vision?: boolean; quick?: boolean }) =>
    call<TestRun>('/test-runs', post(b)),
  run: (id: number) => call<TestRun>(`/test-runs/${id}`),
  runs: () => call<{ id: number; goal: string; url: string; status: string; model: string }[]>('/test-runs'),
  report: (id: number) => call<Report>(`/test-runs/${id}/report`),
  evalResults: () => call<Record<string, number | string | null>[]>('/eval/results'),
}
