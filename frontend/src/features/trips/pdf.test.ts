import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '@/api/client';

import { downloadTripPdf, reportFileName } from './pdf';

function pdfResponse(status = 200, body: BodyInit = 'PDFDATA', type = 'application/pdf') {
  return new Response(body, { status, headers: { 'Content-Type': type } });
}

describe('downloadTripPdf', () => {
  beforeEach(() => {
    setAccessToken('tok-123');
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });
  afterEach(() => {
    setAccessToken(null);
    vi.unstubAllGlobals();
  });

  it('fetches with the bearer token and saves the blob under the report name', async () => {
    const fetchSpy = vi.fn().mockResolvedValue(pdfResponse());
    vi.stubGlobal('fetch', fetchSpy);
    const created: HTMLAnchorElement[] = [];
    const append = vi.spyOn(document.body, 'appendChild').mockImplementation((node) => {
      created.push(node as HTMLAnchorElement);
      return node;
    });

    await downloadTripPdf('wf-1');

    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/api\/workflows\/wf-1\/report\.pdf$/);
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tok-123');
    expect(created[0].download).toBe(reportFileName('wf-1'));
    expect(URL.createObjectURL).toHaveBeenCalled();
    append.mockRestore();
  });

  it('refreshes the token once on a 401 and retries', async () => {
    const fetchSpy = vi
      .fn()
      .mockResolvedValueOnce(pdfResponse(401, '{"detail":"expired"}', 'application/json'))
      .mockResolvedValueOnce(pdfResponse());
    vi.stubGlobal('fetch', fetchSpy);
    // The shared MSW server answers /api/auth/refresh with a fresh token.
    await downloadTripPdf('wf-1');

    expect(fetchSpy).toHaveBeenCalledTimes(2);
    const retryHeaders = (fetchSpy.mock.calls[1][1] as RequestInit).headers as Record<string, string>;
    expect(retryHeaders.Authorization).toBe('Bearer refreshed-token');
  });

  it('turns a failure into the server’s own message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(pdfResponse(404, '{"detail":"Workflow not found"}', 'application/json')),
    );
    await expect(downloadTripPdf('nope')).rejects.toThrow('Workflow not found');
  });

  it('falls back to plain words when the body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(pdfResponse(500, '<html>boom</html>', 'text/html')));
    await expect(downloadTripPdf('x')).rejects.toThrow(/could not be created/i);
  });
});
