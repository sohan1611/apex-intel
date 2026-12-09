import { getSession, signOut } from 'next-auth/react';
import type { AnalyzeRequest, AnalyzeResponse, AnalysisStatus, BackendUser } from './api-types';
import { extractErrorMessage } from './errors';
import { normalizeFullReport, normalizeListItem } from './report-normalize';
import type { FullReport, ReportListItem } from '@/types/report';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL;

if (!API_BASE_URL) {
  if (typeof window !== 'undefined') {
    console.error('NEXT_PUBLIC_API_URL is not defined in the environment.');
  }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

async function fetchApi<T>(endpoint: string, options: RequestInit & { timeout?: number; retries?: number } = {}): Promise<T> {
  const url = `${API_BASE_URL}${endpoint}`;
  
  const session = await getSession();
  const token = session?.accessToken;

  const { timeout = 15000, retries = 0, ...fetchOptions } = options;
  
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(fetchOptions.headers as Record<string, string>),
  };

  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let attempt = 0;
  while (attempt <= retries) {
    const controller = new AbortController();
    const id = setTimeout(() => controller.abort(), timeout);
    
    try {
      const response = await fetch(url, {
        ...fetchOptions,
        headers,
        signal: controller.signal
      });

      if (!response.ok) {
        // Only force a sign-out when a token was actually sent and still
        // rejected. A 401 with no token means the session had not hydrated
        // yet, which must not masquerade as an expired session.
        if (response.status === 401 && typeof window !== 'undefined' && token) {
          signOut({ callbackUrl: '/login?session_expired=true' });
        }

        let errorMessage = `API Error: ${response.status} ${response.statusText}`;
        try {
          errorMessage = extractErrorMessage(await response.json(), errorMessage);
        } catch {
          // Ignore if no JSON body
        }
        
        // Don't retry on 4xx errors
        if (response.status >= 400 && response.status < 500 && response.status !== 429) {
          throw new ApiError(response.status, errorMessage);
        }
        
        if (attempt === retries) {
          throw new ApiError(response.status, errorMessage);
        }
      } else {
        return await response.json();
      }
    } catch (error: any) {
      if (error.name === 'AbortError') {
        if (attempt === retries) throw new ApiError(408, 'Request timed out');
      } else if (error instanceof ApiError) {
        throw error;
      } else {
        if (attempt === retries) throw new ApiError(500, error.message || 'Network error');
      }
    } finally {
      clearTimeout(id);
    }
    
    attempt++;
    // Exponential backoff
    await new Promise(resolve => setTimeout(resolve, Math.pow(2, attempt) * 500));
  }
  
  throw new ApiError(500, 'Max retries exceeded');
}

export const apiClient = {
  analyze: (data: AnalyzeRequest): Promise<AnalyzeResponse> => {
    return fetchApi<AnalyzeResponse>('/api/v1/analyze', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  getAnalysisStatus: (id: string): Promise<AnalysisStatus> => {
    return fetchApi<AnalysisStatus>(`/api/v1/analyze/${id}/status`);
  },

  getMe: async (): Promise<BackendUser> => {
    const { user } = await fetchApi<{ user: BackendUser }>('/api/v1/auth/me');
    return user;
  },

  getReport: async (id: string): Promise<FullReport> => {
    const raw = await fetchApi<FullReport | Omit<AnalysisStatus, 'analysis_id'>>(`/api/v1/report/${id}`);
    return normalizeFullReport('id' in raw ? raw : { ...raw, id });
  },

  getReports: async (): Promise<ReportListItem[]> => {
    const res = await fetchApi<{ reports: ReportListItem[]; total: number }>('/api/v1/reports');
    return (res.reports ?? []).map(normalizeListItem);
  },

  upgradeSubscription: (tier: 'PRO_LITE' | 'PRO'): Promise<{ checkout_url: string }> => {
    return fetchApi<{ checkout_url: string }>('/api/v1/billing/upgrade', {
      method: 'POST',
      body: JSON.stringify({ tier }),
    });
  },

  purchaseCredits: (amount: number): Promise<{ checkout_url: string }> => {
    return fetchApi<{ checkout_url: string }>('/api/v1/billing/credits', {
      method: 'POST',
      body: JSON.stringify({ amount }),
    });
  },

  getAdminStats: async (): Promise<{ total_analyses: number; active_users: number; average_score: number; system_health: string }> => {
    return fetchApi<{ total_analyses: number; active_users: number; average_score: number; system_health: string }>('/api/v1/admin/stats');
  },

  getAdminUsers: async (): Promise<{ id: string; email: string; name: string; is_admin: boolean; created_at: string }[]> => {
    return fetchApi<{ id: string; email: string; name: string; is_admin: boolean; created_at: string }[]>('/api/v1/admin/users');
  },
};
