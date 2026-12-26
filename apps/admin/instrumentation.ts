/**
 * Keeps admin.janua.dev, the internal admin tool, out of search engines: every response this
 * server sends carries `X-Robots-Tag: noindex, nofollow`.
 *
 * It listens to Node's own HTTP server because nothing inside Next sees every
 * response: the middleware skips `/_next/static`, and `headers()` in
 * next.config.js skips the 308s Next answers by itself (`/login/`, `//login`).
 *
 * The header does not look at the Host because this image serves this app only.
 * janua.dev and docs.janua.dev are other images (apps/website, apps/docs) and
 * must stay indexable: do not copy this file there.
 */
export async function register() {
  // Next also compiles this file for the edge runtime, which has no Node modules.
  if (process.env.NEXT_RUNTIME === 'nodejs') {
    const { subscribe } = await import('node:diagnostics_channel')
    subscribe('http.server.request.start', (message) => {
      const { response } = message as { response: import('node:http').ServerResponse }
      response.setHeader('X-Robots-Tag', 'noindex, nofollow')
    })
  }
}
