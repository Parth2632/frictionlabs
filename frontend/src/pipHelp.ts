// Pip's answers. They are fixed text, so he never makes anything up.
export const HELP = [
  { ask: 'How do I start?', say: 'Give me a web address, one task and who your visitors are. Or borrow a demo.', act: 'Fill in a demo', to: 'demo' },
  { ask: 'What can you find?', say: 'Things that stop a visitor: dead buttons, lost typing, vague errors and silent saves.', act: 'Show me', to: 'examples' },
  { ask: 'Is it safe to run?', say: 'Test only sites you own or may test. Runs use fake data and stop at card forms, logins and CAPTCHAs.', act: 'Test my site', to: 'form' },
] as const
export type PipTarget = (typeof HELP)[number]['to']
