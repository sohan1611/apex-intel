export interface BackendUser {
  id: string;
  email: string;
  name: string | null;
  avatar: string | null;
  tier: string;
  analyses_used: number;
  monthly_reset_date: string | null;
  purchased_credits: number;
  is_admin: boolean;
}

export interface AnalyzeRequest {
  input_type: 'url' | 'text';
  content: string;
}

export interface AnalyzeResponse {
  analysis_id: string;
  status: string;
  message?: string;
}

export interface AnalysisStatus {
  analysis_id: string;
  status: 'queued' | 'structuring' | 'analysis' | 'contradictions' | 'synthesis' | 'scoring' | 'completed' | 'failed';
  progress: number;
  current_phase: string;
  error_log: { message: string; phase?: string | null } | null;
}
