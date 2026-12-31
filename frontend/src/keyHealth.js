// The shared Ask Visor key's daily check, as the pages show it (spec 10, US-10.1).

export const UNAVAILABLE = 'Ask Visor is unavailable right now. Everything else works.'

// Only the site's own key is checked; a visitor with their own key is not affected.
export const keyDown = (config) => !!config?.shared_key && config?.key_ok === false

export function adminBanner(config, account) {
  if (account?.role !== 'admin' || !keyDown(config)) return null
  const since = new Date(config.failing_since)
    .toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
  const reason = (config.key_error || 'unknown error').replace(/\.$/, '')
  return `The Ask Visor key has failed since ${since}: ${reason}. Replace VISOR_ANTHROPIC_API_KEY in Vercel.`
}

export const calmError = (e) => (e?.code === 'key_unavailable' ? UNAVAILABLE : null)
