/**
 * An HTTP client for tests that serves only the routes a test declares and
 * fails on any other, as a browser does with the real API. The dashboard's
 * lists broke because they asked for addresses the API does not serve, which a
 * mock of the call itself cannot notice. Declare routes exactly as the routers
 * in apps/api/app/routers/v1 do, trailing slash included.
 */
type Handler = (input: { body?: any; params: Record<string, string> }) => unknown

export class FakeApi {
  routes: Record<string, Handler> = {}
  calls: { route: string; body?: any; params: Record<string, string> }[] = []

  reset(routes: Record<string, Handler>) {
    this.routes = routes
    this.calls = []
  }

  /** What was sent to a route, oldest first. */
  sent(route: string) {
    return this.calls.filter((call) => call.route === route)
  }

  private async serve(method: string, url: string, body?: unknown, query?: object) {
    const [path, search] = url.split('?')
    const route = `${method} ${path}`
    const params = { ...Object.fromEntries(new URLSearchParams(search)), ...query }
    const handler = this.routes[route]
    if (!handler) throw new Error(`the API does not serve ${route}`)
    this.calls.push({ route, body, params })
    return { data: handler({ body, params }) }
  }

  http = {
    get: (url: string, config?: { params?: object }) =>
      this.serve('GET', url, undefined, config?.params),
    post: (url: string, body?: unknown) => this.serve('POST', url, body),
    put: (url: string, body?: unknown) => this.serve('PUT', url, body),
    patch: (url: string, body?: unknown) => this.serve('PATCH', url, body),
    delete: (url: string, config?: { data?: unknown }) =>
      this.serve('DELETE', url, config?.data),
  }
}
