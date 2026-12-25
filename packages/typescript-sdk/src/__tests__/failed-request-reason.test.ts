import { AxiosHttpClient, HttpClient } from '../http-client';
import { MemoryTokenStorage, TokenManager } from '../utils/token-utils';

type Answer = { status: number; body: unknown };

/** A client of each kind whose server gives one fixed answer. */
function clientAnswering(kind: string, { status, body }: Answer) {
  const tokens = new TokenManager(new MemoryTokenStorage());
  const baseURL = 'https://identity.example.test';
  if (kind === 'fetch') {
    jest.mocked(fetch).mockResolvedValue({
      status,
      statusText: '',
      headers: new Headers({
        'content-type': typeof body === 'string' ? 'text/plain' : 'application/json',
      }),
      text: async () => (typeof body === 'string' ? body : JSON.stringify(body)),
    } as Response);
    return new HttpClient({ baseURL, retryAttempts: 1, retryDelay: 1 }, tokens);
  }
  const client = new AxiosHttpClient({ baseURL }, tokens);
  // Real Axios interceptors with a fixture adapter; no network.
  (client as any).axios.defaults.adapter = async (config: any) => {
    throw { response: { status, data: body, headers: {}, config }, config, message: 'rejected' };
  };
  return client;
}

describe.each(['fetch', 'axios'])('%s: the reason for a failed request', kind => {
  it.each([
    [
      'as the API nests it',
      { error: { code: 'HTTP_ERROR', message: 'Admin access required' } },
      'Admin access required',
    ],
    [
      'as an object inside the API error',
      { error: { code: 'HTTP_ERROR', message: { code: 'last_owner', message: 'Keep one owner' } } },
      'Keep one owner',
    ],
    ['at the top level', { error: 'denied', message: 'Not allowed' }, 'Not allowed'],
    ['as a FastAPI detail', { detail: 'Not found here' }, 'Not found here'],
    ['as plain text', 'Upstream refused', 'Upstream refused'],
  ])('is read %s', async (_where, body, reason) => {
    await expect(
      clientAnswering(kind, { status: 403, body }).request({ method: 'POST', url: '/things' })
    ).rejects.toMatchObject({ name: 'PermissionError', message: reason });
  });

  it('keeps the code and details the API nests', async () => {
    const body = {
      error: { code: 'VALIDATION_ERROR', message: 'Request validation failed', details: { a: 1 } },
    };
    await expect(
      clientAnswering(kind, { status: 422, body }).request({ method: 'POST', url: '/things' })
    ).rejects.toMatchObject({
      code: 'VALIDATION_ERROR',
      message: 'Request validation failed',
      details: { a: 1 },
    });
  });
});
