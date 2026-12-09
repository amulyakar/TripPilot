import { renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '../api/client';
import { parseFrame, useWorkflowStream } from './useWorkflowStream';

function frame(type: string, seq: number, payload: Record<string, unknown> = {}) {
  const event = { workflow_id: 'wf1', seq, type, payload, ts: '2026-11-12T10:00:00Z' };
  return `id: ${seq}\nevent: ${type}\ndata: ${JSON.stringify(event)}\n\n`;
}

/** Serve the given strings as a streamed response body. */
function mockStream(chunks: string[], status = 200) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(status === 200 ? body : null, {
        status,
        headers: { 'content-type': 'text/event-stream' },
      }),
    ),
  );
}

const PLAN = {
  goal: 'g',
  tasks: [
    {
      task_id: 1,
      description: 'Research',
      assigned_agent: 'research_agent',
      priority: 1,
      depends_on: [],
      criticality: 'critical',
      calculation_expression: null,
      timeout_seconds: 120,
      max_retries: 1,
    },
    {
      task_id: 2,
      description: 'Answer',
      assigned_agent: 'response_agent',
      priority: 2,
      depends_on: [1],
      criticality: 'critical',
      calculation_expression: null,
      timeout_seconds: 120,
      max_retries: 1,
    },
  ],
};

describe('parseFrame', () => {
  it('extracts the data payload', () => {
    expect(parseFrame(frame('task_started', 3, { task_id: 1 }).trim())?.seq).toBe(3);
  });

  it('ignores a keep-alive comment', () => {
    expect(parseFrame(': keepalive')).toBeNull();
  });

  it('ignores malformed json rather than throwing', () => {
    expect(parseFrame('data: {not json')).toBeNull();
  });
});

describe('useWorkflowStream', () => {
  it('reduces events into plan and task state', async () => {
    setAccessToken('t');
    mockStream([
      frame('workflow_started', 1),
      frame('plan_ready', 2, { plan: PLAN }),
      frame('task_started', 3, { task_id: 1, agent: 'research_agent', attempt: 1 }),
      frame('task_completed', 4, { task_id: 1, agent: 'research_agent' }),
      frame('workflow_finished', 5, { status: 'completed' }),
    ]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.finished).toBe(true));
    expect(result.current.plan?.tasks).toHaveLength(2);
    expect(result.current.tasks[1].phase).toBe('success');
    expect(result.current.tasks[2].phase).toBe('pending');
    expect(result.current.status).toBe('completed');
  });

  it('handles a frame split across chunk boundaries', async () => {
    setAccessToken('t');
    const whole = frame('plan_ready', 1, { plan: PLAN });
    const cut = Math.floor(whole.length / 2);
    mockStream([whole.slice(0, cut), whole.slice(cut), frame('workflow_finished', 2, {})]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.finished).toBe(true));
    expect(result.current.plan?.tasks).toHaveLength(2);
  });

  it('handles several frames arriving in one chunk', async () => {
    setAccessToken('t');
    mockStream([
      frame('workflow_started', 1) + frame('plan_ready', 2, { plan: PLAN }),
      frame('workflow_finished', 3, {}),
    ]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.finished).toBe(true));
    expect(result.current.events).toHaveLength(3);
  });

  it('ignores an old usage event and still finishes on workflow_finished', async () => {
    setAccessToken('t');
    mockStream([
      frame('llm_call', 1, { totals: { total_tokens: 1234, calls: 3 } }),
      frame('workflow_finished', 2, { status: 'completed', totals: {} }),
    ]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.finished).toBe(true));
    expect(result.current.status).toBe('completed');
    expect('totals' in result.current).toBe(false);
  });

  it('marks a failed task', async () => {
    setAccessToken('t');
    mockStream([
      frame('plan_ready', 1, { plan: PLAN }),
      frame('task_failed', 2, { task_id: 1, agent: 'research_agent', criticality: 'optional' }),
      frame('workflow_finished', 3, { status: 'completed_with_errors' }),
    ]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.finished).toBe(true));
    expect(result.current.tasks[1].phase).toBe('failed');
  });

  it('reports a 404 as a readable error', async () => {
    setAccessToken('t');
    mockStream([], 404);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));

    await waitFor(() => expect(result.current.error).toMatch(/not exist|not yours/i));
  });

  it('does nothing when disabled', async () => {
    const spy = vi.fn();
    vi.stubGlobal('fetch', spy);
    renderHook(() => useWorkflowStream('wf1', false));
    expect(spy).not.toHaveBeenCalled();
  });

  it('sends the access token as a header, not a cookie', async () => {
    setAccessToken('header-token');
    mockStream([frame('workflow_finished', 1, {})]);

    const { result } = renderHook(() => useWorkflowStream('wf1', true));
    await waitFor(() => expect(result.current.finished).toBe(true));

    const call = (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(call[1].headers.Authorization).toBe('Bearer header-token');
  });
});
