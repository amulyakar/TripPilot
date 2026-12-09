/** Shapes returned by the TripPilot API. Mirrors agentflow/api/routes. */

import type { Alternatives } from './travel';

export type Role = 'user' | 'admin';

export interface User {
  user_id: string;
  name: string;
  email: string;
  role: Role;
  is_active: boolean;
  created_at?: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export type WorkflowStatus =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'completed_with_warnings'
  | 'completed_with_errors'
  | 'failed'
  | 'cancelled'
  | 'interrupted';

export type AgentName =
  // The generic engine's agents.
  | 'research_agent'
  | 'analysis_agent'
  | 'execution_agent'
  | 'verification_agent'
  | 'response_agent'
  // The trip pipeline (docs/TRAVEL_CONTRACT.md section 1).
  | 'intake_agent'
  | 'flight_agent'
  | 'hotel_agent'
  | 'places_agent'
  | 'itinerary_agent'
  | 'booking_agent';

export interface PlanTask {
  task_id: number;
  description: string;
  assigned_agent: AgentName;
  priority: number;
  depends_on: number[];
  criticality: 'critical' | 'optional';
  calculation_expression: string | null;
  timeout_seconds: number;
  max_retries: number;
}

export interface Plan {
  goal: string;
  tasks: PlanTask[];
}

/** Where a booking stands (docs/TRAVEL_CONTRACT.md 14.2). `booking` means one the traveller started is running. */
export type WorkflowBookingStatus = 'pending' | 'booking' | 'booked' | 'partial' | 'skipped' | 'failed';

export interface Workflow {
  workflow_id: string;
  user_request: string;
  goal: string | null;
  status: WorkflowStatus;
  plan: Plan | null;
  final_answer: string | null;
  warnings: string[];
  /** How the plan was asked to pick its flight and hotel. Absent on older trips, which read as budget-friendly. */
  style?: string | null;
  /** Null until the run reaches booking, and for a trip that failed before it. Absent on older responses. */
  booking_status?: WorkflowBookingStatus | null;
  /** `POST /select` would be accepted now. */
  can_modify?: boolean;
  /** `POST /book` would be accepted now. */
  can_book?: boolean;
  /** Why not, in a plain sentence, when the booking is pending and cannot be booked. */
  book_blocked_reason?: string | null;
  /** Always `{}`: usage is no longer recorded. Kept only so older responses still parse. */
  totals?: Record<string, never>;
  created_at: string | null;
  finished_at: string | null;
}

export interface Claim {
  text: string;
  source_number: number | null;
  calculation: string | null;
  verified: boolean | null;
}

export interface SourceRef {
  source_number: number;
  title: string;
  url: string;
}

export interface VerificationData {
  checks: Record<string, boolean>;
  issues: string[];
  unverified_claims: { text: string; source_number: number | null }[];
  review: string | null;
}

export interface AgentResultPayload {
  status: string;
  summary: string;
  claims: Claim[];
  sources: SourceRef[];
  warnings: string[];
  raw_ref: string | null;
  data: VerificationData | Record<string, unknown> | string | null;
}

export interface WorkflowTask {
  task_id: number;
  agent: AgentName;
  description?: string;
  dependencies?: number[];
  criticality?: 'critical' | 'optional';
  status: string;
  attempt?: number;
  result?: AgentResultPayload | null;
}

export interface StreamEvent {
  workflow_id: string;
  seq: number;
  type:
    | 'workflow_started'
    | 'plan_ready'
    | 'task_started'
    | 'task_completed'
    | 'task_failed'
    | 'task_retrying'
    | 'approval_requested'
    | 'approval_resolved'
    | 'llm_call'
    | 'workflow_finished';
  payload: Record<string, any>;
  ts: string | null;
}

export interface WorkflowDetail {
  workflow: Workflow;
  tasks: WorkflowTask[];
  events: StreamEvent[];
  /** The flights and hotels the plan searched, with the current choice marked. Null until there is an itinerary. */
  alternatives?: Alternatives | null;
}

export interface WorkflowPage {
  items: Workflow[];
  total: number;
  limit: number;
  skip: number;
}

export interface ApprovalRequest {
  request_id: string;
  workflow_id: string;
  tool: string;
  args: Record<string, unknown>;
  created_at: string;
}

export interface AuditEntry {
  _id: string;
  event: string;
  user_id: string | null;
  detail: string | null;
  ip: string | null;
  created_at: string;
}

