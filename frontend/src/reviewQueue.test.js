import { test } from 'node:test'
import assert from 'node:assert/strict'
import { BULK_MAX, canDecide, countsAs, onFile, progress, queueQuery, toggle, togglePage } from './reviewQueue.js'

test('the queue query carries only the filters that are set (spec 10, US-10.2)', () => {
  assert.equal(queueQuery({}, 1), '/api/equivalencies/queue?sort=confidence&page=1')
  assert.equal(queueQuery({ school_id: '3', source: 'ai_proposed', kind: '', min_confidence: '0.8', q: ' cisp ', sort: 'code' }, 2),
    '/api/equivalencies/queue?school_id=3&source=ai_proposed&min_confidence=0.8&q=cisp&sort=code&page=2')
})

test('only a signed-in registrar or admin can decide; the demo is read-only', () => {
  assert.equal(canDecide(null), false)
  assert.equal(canDecide({ role: 'advisor' }), false)
  assert.equal(canDecide({ role: 'student' }), false)
  assert.equal(canDecide({ role: 'registrar' }), true)
  assert.equal(canDecide({ role: 'admin' }), true)
})

test('selection toggles rows and a whole page, never past 50', () => {
  let s = toggle(new Set(), 4)
  assert.deepEqual([...s], [4])
  s = toggle(s, 4)
  assert.deepEqual([...s], [])
  const page = Array.from({ length: 50 }, (_, i) => i + 1)
  s = togglePage(new Set(), page)
  assert.equal(s.size, BULK_MAX)
  assert.equal(togglePage(s, page).size, 0) // all selected: clears
  const big = new Set(Array.from({ length: 50 }, (_, i) => 100 + i))
  assert.equal(toggle(big, 7).has(7), false) // full: no 51st
})

test('what a row counts as, and the progress line', () => {
  assert.equal(countsAs({ kind: 'direct', course: { code: 'CS 1213' } }), 'CS 1213')
  assert.equal(countsAs({ kind: 'elective', course: null }), 'Elective credit')
  assert.equal(countsAs({ kind: 'none', course: null }), 'Does not transfer')
  assert.equal(progress({ waiting: 4181, decided: 19 }), '19 of 4,200 reviewed')
  assert.equal(progress(null), '')
})

test('a proposal for a course that already has a confirmed answer can only be rejected', () => {
  assert.equal(onFile({ confirmed_as: null, course: { code: 'MA 1314' }, kind: 'direct' }), null)
  assert.match(onFile({ confirmed_as: 'MA 1314', course: { code: 'MA 1314' }, kind: 'direct' }), /duplicate/)
  assert.match(onFile({ confirmed_as: 'elective', course: null, kind: 'elective' }), /duplicate/)
  assert.equal(onFile({ confirmed_as: 'MA 1314', course: { code: 'MA 2314' }, kind: 'direct' }),
    'Already counts as MA 1314. This one can only be rejected.')
})
