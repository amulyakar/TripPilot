import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '@/api/client';

import { PdfDownloadError, downloadReportPdf, fetchReportPdf, reportFilename, reportUrl } from './download';

function pdfResponse(status = 200, body: BodyInit | null = '%PDF-1.4 test') {
  return new Response(body, { status, headers: { 'Content-Type': status === 200 ? 'application/pdf' : 'application/json' } });
}

beforeEach(() => {
  setAccessToken('tok-123');
});
afterEach(() => {
  setAccessToken(null);
});

describe('reportUrl and reportFilename', () => {
  it('points at the workflow report endpoint', () => {
    expect(reportUrl('abc123')).toBe('/api/workflows/abc123/report.pdf');
  });

  it('makes a safe file name from the title and date', () => {
    expect(reportFilename('Delhi to Goa', '2026-12-20')).toBe('TripPilot-Delhi-to-Goa-2026-12-20.pdf');
    expect(reportFilename('São Paulo / "Rio"', null)).toBe('TripPilot-Sao-Paulo-Rio.pdf');
    expect(reportFilename('', null)).toBe('TripPilot-trip.pdf');
  });
});

describe('fetchReportPdf', () => {
  it('sends the bearer token', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(pdfResponse());
    const blob = await fetchReportPdf('wf-1');
    expect(blob.size).toBeGreaterThan(0);
    expect(spy).toHaveBeenCalledTimes(1);
    const [url, init] = spy.mock.calls[0];
    expect(url).toBe('/api/workflows/wf-1/report.pdf');
    expect((init?.headers as Record<string, string>).Authorization).toBe('Bearer tok-123');
  });

  it('retries once with a refreshed token after a 401', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(pdfResponse(401, JSON.stringify({ detail: 'Expired' })))
      .mockResolvedValueOnce(pdfResponse());
    // The refresh goes through axios; stub the module's refresh instead of the network.
    const client = await import('@/api/client');
    vi.spyOn(client, 'refreshAccessToken').mockResolvedValue('tok-456');
    await fetchReportPdf('wf-1');
    expect(spy).toHaveBeenCalledTimes(2);
    expect((spy.mock.calls[1][1]?.headers as Record<string, string>).Authorization).toBe('Bearer tok-456');
  });

  it('surfaces the server detail when the download fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(pdfResponse(404, JSON.stringify({ detail: 'Workflow not found' })));
    await expect(fetchReportPdf('nope')).rejects.toMatchObject({
      name: 'PdfDownloadError',
      status: 404,
      message: 'Workflow not found',
    });
  });

  it('uses friendly copy when the body has no detail', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(pdfResponse(500, 'oops'));
    await expect(fetchReportPdf('x')).rejects.toBeInstanceOf(PdfDownloadError);
  });
});

describe('downloadReportPdf', () => {
  it('saves the file through a temporary link', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(pdfResponse());
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await downloadReportPdf('wf-1', 'TripPilot-Delhi-to-Goa.pdf');
    expect(click).toHaveBeenCalledTimes(1);
    expect(document.querySelector('a[download]')).toBeNull(); // cleaned up
  });
});
