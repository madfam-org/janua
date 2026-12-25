import { HttpClient } from '../http-client';
import { MemoryTokenStorage, TokenManager } from '../utils/token-utils';

it('sends the body of a DELETE, such as the password that confirms it', async () => {
  jest.mocked(fetch).mockResolvedValue({
    status: 200,
    statusText: '',
    headers: new Headers({ 'content-type': 'application/json' }),
    text: async () => '{}',
  } as Response);
  const client = new HttpClient(
    { baseURL: 'https://identity.example.test' },
    new TokenManager(new MemoryTokenStorage())
  );

  await client.delete('/things/1', { data: { password: 'fixture' } });

  expect(fetch).toHaveBeenCalledWith(
    'https://identity.example.test/things/1',
    expect.objectContaining({ method: 'DELETE', body: '{"password":"fixture"}' })
  );
});
