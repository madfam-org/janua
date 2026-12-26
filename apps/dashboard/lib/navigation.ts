/** Leaves the dashboard for another address. Separate so that tests can watch it. */
export function leaveTo(url: string): void {
  window.location.assign(url)
}
