/**
 * Download a trip's PDF report.
 *
 * `report.pdf` needs the bearer token, and a plain `<a href>` cannot send one,
 * so this fetches the file with an Authorization header, turns the response into
 * a blob and clicks a temporary link. One silent token refresh is attempted on a
 * 401, exactly as the axios client does for every other call.
 */

import { getAccessToken, refreshAccessToken } from '@/api/client';

async function requestPdf(url: string, token: string | null): Promise<Response> {
  return fetch(url, {
    method: 'GET',
    credentials: 'include',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
}

async function failureMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === 'string' && body.detail) return body.detail;
  } catch {
    // Not JSON: fall through to the status text.
  }
  if (response.status === 404) return 'That trip could not be found.';
  if (response.status === 401) return 'Your session has ended. Sign in again to download the report.';
  return 'The report could not be created. Try again in a moment.';
}

export function reportFileName(workflowId: string): string {
  return `trippilot-report-${workflowId}.pdf`;
}

export async function downloadTripPdf(workflowId: string): Promise<void> {
  const url = new URL(`/api/workflows/${encodeURIComponent(workflowId)}/report.pdf`, window.location.href);

  let response = await requestPdf(url.toString(), getAccessToken());
  if (response.status === 401) {
    const token = await refreshAccessToken();
    if (token) response = await requestPdf(url.toString(), token);
  }
  if (!response.ok) throw new Error(await failureMessage(response));

  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = reportFileName(workflowId);
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    // Give the browser a tick to start the download before releasing the blob.
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000);
  }
}
