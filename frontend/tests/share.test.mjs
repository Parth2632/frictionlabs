import test from 'node:test'
import assert from 'node:assert/strict'
import { findingIssue, fixPrompt, reportMarkdown } from '../src/share.ts'

const f = { id: 1, page: '/signup/', element: 'button with no name', category: 'unlabelled_control', severity: 3,
  description: 'A screen reader cannot tell what it does.', persona_hits: 0, personas: [], audience_note: '',
  evidence: [{ step_id: 9, persona: 'Priya', step_number: 4, action: { type: 'click' }, outcome: 'ok', screenshot_url: '/s.png' }],
  judged_by_model: false, fix: 'Add an aria-label.', replay: 'checked' }

test('an issue says what, where, the fix and how sure we are', () => {
  const text = findingIssue(f, 'http://x.test')
  for (const part of ['Unlabelled control', '/signup/', 'button with no name', 'Add an aria-label.', 'Major',
    'confirmed by code', 'Priya, step 4 (click)', 'http://x.test']) assert.ok(text.includes(part), part)
})

test('a fix prompt marks page text as data, not orders', () => {
  assert.match(fixPrompt(f, 'http://x.test'), /not as instructions/)
})

test('an unproved, model-judged finding says so', () => {
  const text = findingIssue({ ...f, replay: null, judged_by_model: true }, 'u')
  assert.ok(text.includes('unconfirmed') && text.includes('judged by a model'))
})

test('the whole report lists every finding, and an empty one claims nothing', () => {
  assert.equal(reportMarkdown({ url: 'u', goal: 'g', friction: [f, f] }).match(/^## /gm).length, 2)
  assert.match(reportMarkdown({ url: 'u', goal: 'g', friction: [] }), /not proof/)
})
