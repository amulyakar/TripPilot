import { getAccessToken, refreshAccessToken } from '@/api/client';

/**
 * Download the trip report as a PDF.
 *
 * `/api/workflows/{id}/report.pdf` needs the bearer token, so a plain
 * `<a href download>` would get a 401. This fetches with the token held in
 * memory by `@/api/client`, retries once through the shared refresh when the
 * token has just expired, and hands the bytes to the browser as a file.
 */

export class PdfDownloadError extends Error {
  status: number | null;
  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = 'PdfDownloadError';
    this.status = status;
  }
}

export function reportUrl(workflowId: string): string {
  return `/api/workflows/${encodeURIComponent(workflowId)}/report.pdf`;
}

/** `TripPilot-Delhi-to-Goa-2026-12-20.pdf`, with anything odd stripped. */
export function reportFilename(title: string, departDate: string | null): string {
  const slug = title
    .normalize('NFKD')
    .replace(/[^\w\s-]/g, '')
    .trim()
    .replace(/\s+/g, '-')
    .slice(0, 60);
  return ['TripPilot', slug || 'trip', departDate].filter(Boolean).join('-') + '.pdf';
}

async function request(url: string, token: string | null): Promise<Response> {
  return fetch(url, {
    method: 'GET',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    credentials: 'include',
  });
}

async function readDetail(response: Response): Promise<string | null> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === 'string' && body.detail ? body.detail : null;
  } catch {
    return null;
  }
}

/** Fetch the PDF bytes. Exported separately so it can be tested without a DOM download. */
export async function fetchReportPdf(workflowId: string): Promise<Blob> {
  const url = reportUrl(workflowId);
  let response = await request(url, getAccessToken());
  if (response.status === 401) {
    const token = await refreshAccessToken();
    if (token) response = await request(url, token);
  }
  if (!response.ok) {
    const detail = await readDetail(response);
    throw new PdfDownloadError(
      detail ??
        (response.status === 401
          ? 'Your session has expired. Sign in again to download the report.'
          : response.status === 404
            ? 'This report is not available.'
            : 'The report could not be downloaded. Try again in a moment.'),
      response.status,
    );
  }
  return response.blob();
}

export async function downloadReportPdf(workflowId: string, filename: string): Promise<void> {
  const blob = await fetchReportPdf(workflowId);
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    // Give the browser a moment to start the save before the URL is released.
    setTimeout(() => URL.revokeObjectURL(objectUrl), 4000);
  }
}
