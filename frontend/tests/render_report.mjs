// Renders ReportView to static HTML with Vite's own transform (no extra dependencies).
// Used by backend/tests/test_report_notice.py. Prints {"<case>": "<html>"} as JSON.
import { createServer } from 'vite'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const server = await createServer({ root, logLevel: 'silent', appType: 'custom', server: { middlewareMode: true, hmr: false } })
try {
  const { default: ReportView } = await server.ssrLoadModule('/src/components/ReportView.jsx')
  const result = (overrides) => ({
    request_type: 'report', report: '# Impact report\n\nAttendance rose to 82%.', models_used: ['fake'],
    llm_calls: 3, code_runs: [], charts: [], seconds: 1, flagged_numbers: [], verify_issues: [],
    guidance: [], trace: [], retries: 0, prompt_log: null, ...overrides,
  })
  const render = (r) => renderToStaticMarkup(createElement(ReportView, {
    versions: [{ number: 1, question: 'Write a report', result: r }], selected: 1,
    onSelect() {}, onRollback() {}, onSave() {}, onEnd() {}, session: { saved: false },
  }))
  console.log(JSON.stringify({
    report: render(result({})),
    answer: render(result({ request_type: 'answer', report: 'About 82% attended.' })),
    flagged: render(result({ flagged_numbers: ['2.7%'] })),
  }))
} finally {
  await server.close()
}
