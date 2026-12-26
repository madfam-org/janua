/** @jest-environment node */
import { readdirSync, readFileSync } from 'node:fs'
import { createServer, get, type IncomingMessage, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { join } from 'node:path'
import { NextRequest } from 'next/server'
import { register } from './instrumentation'
import { middleware } from './middleware'

const HEADER = 'x-robots-tag'
const originalRuntime = process.env.NEXT_RUNTIME
let server: Server

/** A real HTTP server: this app's middleware first, then the answers Next gives without it. */
beforeAll(async () => {
  server = createServer(async (request, response) => {
    const path = request.url!
    if (path === '/login/') return void response.writeHead(308, { Location: '/login' }).end()
    if (path === '/_next/static/missing.js') return void response.writeHead(404).end('Not Found')
    if (path === '/api/health') return void response.setHeader('Content-Type', 'application/json').end('{}')
    const answer = await middleware(new NextRequest(`https://admin.janua.dev${path}`))
    response.writeHead(answer.status, Object.fromEntries(answer.headers)).end()
  })
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
})
afterAll(async () => {
  if (originalRuntime === undefined) delete process.env.NEXT_RUNTIME
  else process.env.NEXT_RUNTIME = originalRuntime
  await new Promise(resolve => server.close(resolve))
})

const read = (path: string) => new Promise<IncomingMessage>((resolve, reject) => {
  const { port } = server.address() as AddressInfo
  get({ host: '127.0.0.1', port, path, agent: false }, response => resolve(response.resume())).on('error', reject)
})

// Order matters: the subscription lasts for the life of the process.
it('adds nothing before the Node server registers it, nor in the edge runtime', async () => {
  expect((await read('/login')).headers[HEADER]).toBeUndefined()
  process.env.NEXT_RUNTIME = 'edge'
  await register()
  expect((await read('/login')).headers[HEADER]).toBeUndefined()
})

describe('once registered', () => {
  beforeAll(async () => {
    process.env.NEXT_RUNTIME = 'nodejs'
    await register()
  })

  it('marks the redirect to the sign-in page', async () => {
    const response = await read('/users')
    expect(response.statusCode).toBe(307)
    expect(response.headers.location).toBe('https://admin.janua.dev/login')
    expect(response.headers[HEADER]).toBe('noindex, nofollow')
  })

  it.each([
    ['a page', '/login', 200],
    ['robots.txt', '/robots.txt', 200],
    ['a trailing-slash redirect Next answers by itself', '/login/', 308],
    ['a missing static file', '/_next/static/missing.js', 404],
    ['an API answer', '/api/health', 200],
  ])('marks %s', async (_name, path, status) => {
    const response = await read(path)
    expect(response.statusCode).toBe(status)
    expect(response.headers[HEADER]).toBe('noindex, nofollow')
  })
})

it('stays out of the public site and the docs, which must remain indexable', () => {
  for (const publicApp of ['website', 'docs']) {
    const directory = join(__dirname, '..', publicApp)
    expect(readdirSync(directory).filter(name => name.startsWith('instrumentation.'))).toEqual([])
    expect(readFileSync(join(directory, 'next.config.js'), 'utf8')).not.toMatch(/x-robots-tag/i)
  }
})

describe('robots.txt', () => {
  // Groups are separated by blank lines; comments are not rules.
  const groups = readFileSync(join(__dirname, 'public/robots.txt'), 'utf8')
    .replace(/^#.*\n/gm, '').split(/\n\s*\n/).map(group => group.trim()).filter(Boolean)

  it('leaves search crawlers free to fetch pages, so they can read the header', () => {
    expect(groups[0]).toBe('User-agent: *\nAllow: /')
  })

  it('refuses the nine AI crawlers by name', () => {
    expect(groups).toHaveLength(2)
    expect(groups[1]!.split('\n')).toEqual([
      ...['ClaudeBot', 'anthropic-ai', 'GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'PerplexityBot',
        'Google-Extended', 'CCBot', 'Applebot-Extended'].map(name => `User-agent: ${name}`),
      'Disallow: /',
    ])
  })
})
