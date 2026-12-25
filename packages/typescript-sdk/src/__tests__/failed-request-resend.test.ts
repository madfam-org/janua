import { HttpClient } from '../http-client';
import { TokenManager } from '../utils';

// A failed POST or PATCH may already have taken effect, so sending it again
// could record a request or send an email twice. A refusal stays a refusal.
const answer = (status: number) =>
  ({
    status,
    statusText: '',
    headers: new Headers({ 'content-type': 'application/json' }),
    text: async () => JSON.stringify(status < 400 ? { ok: true } : { message: 'failed' }),
  }) as unknown as Response;

const originalFetch = global.fetch;
let fetchMock: jest.Mock;
let client: HttpClient;

beforeEach(() => {
  fetchMock = jest.fn();
  global.fetch = fetchMock;
  const tokens = {
    captureSession: async () => ({ tokens: { access_token: 'token' } }),
    sameSession: () => true,
  } as unknown as TokenManager;
  client = new HttpClient(
    { baseURL: 'https://identity.example.test', retryAttempts: 3, retryDelay: 1 },
    tokens
  );
});

afterEach(() => {
  global.fetch = originalFetch;
});

describe('a failed request', () => {
  it.each(['POST', 'PATCH'] as const)('%s is not sent again after a server error', async method => {
    fetchMock.mockResolvedValue(answer(500));
    await expect(client.request({ method, url: '/things', data: {} })).rejects.toThrow('failed');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(['POST', 'PATCH'] as const)('%s is not sent again when no answer came', async method => {
    fetchMock.mockRejectedValue(new TypeError('connection lost'));
    await expect(client.request({ method, url: '/things', data: {} })).rejects.toThrow(
      'Network request failed'
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('POST is sent again after a 429, which refuses it before it is handled', async () => {
    fetchMock.mockResolvedValueOnce(answer(429)).mockResolvedValueOnce(answer(200));
    await expect(client.request({ method: 'POST', url: '/things' })).resolves.toMatchObject({
      status: 200,
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each([400, 403, 404, 422])('GET is not sent again after a %d, which will not change', async status => {
    fetchMock.mockResolvedValue(answer(status));
    await expect(client.request({ method: 'GET', url: '/things' })).rejects.toThrow('failed');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(['GET', 'PUT', 'DELETE'] as const)('%s is still sent again after a server error', async method => {
    fetchMock.mockResolvedValueOnce(answer(500)).mockResolvedValueOnce(answer(200));
    await expect(client.request({ method, url: '/things' })).resolves.toMatchObject({
      status: 200,
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
