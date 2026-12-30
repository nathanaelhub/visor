import { test } from 'node:test'
import assert from 'node:assert/strict'
import { UNAVAILABLE, adminBanner, calmError, keyDown } from './keyHealth.js'

const failing = { shared_key: true, key_ok: false, failing_since: '2026-12-05T08:10:00+00:00', key_error: 'That key was not accepted by Anthropic.' }

test('a failing shared key is down; an unchecked or healthy one is not', () => {
  assert.equal(keyDown(failing), true)
  assert.equal(keyDown({ shared_key: true, key_ok: null }), false)
  assert.equal(keyDown({ shared_key: true, key_ok: true }), false)
  assert.equal(keyDown({ shared_key: false, key_ok: false }), false) // visitors use their own keys
  assert.equal(keyDown(null), false)
})

test('only a signed-in admin sees the banner, with the date and the reason', () => {
  assert.equal(adminBanner(failing, { role: 'admin' }),
    'The Ask Visor key has failed since 5 December 2026: That key was not accepted by Anthropic. Replace VISOR_ANTHROPIC_API_KEY in Vercel.')
  assert.equal(adminBanner(failing, { role: 'registrar' }), null)
  assert.equal(adminBanner(failing, null), null)
  assert.equal(adminBanner({ ...failing, key_ok: true }, { role: 'admin' }), null)
})

test('the key_unavailable error reads as the calm notice', () => {
  assert.equal(calmError({ code: 'key_unavailable', message: 'x' }), UNAVAILABLE)
  assert.equal(calmError({ code: 'invalid_key', message: 'x' }), null)
  assert.equal(UNAVAILABLE, 'Ask Visor is unavailable right now. Everything else works.')
})
