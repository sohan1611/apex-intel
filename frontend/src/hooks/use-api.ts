import { useQuery, useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { apiClient, ApiError } from '@/lib/api-client';
import type { AnalyzeRequest, AnalysisStatus } from '@/lib/api-types';

function invalidateAccountAndReports(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: ['me'] });
  void queryClient.invalidateQueries({ queryKey: ['reports'] });
}

export function useMe() {
  const { status } = useSession();

  return useQuery({
    queryKey: ['me'],
    queryFn: apiClient.getMe,
    enabled: status === 'authenticated',
    staleTime: 30_000,
  });
}

export function useAnalyze() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: AnalyzeRequest) => apiClient.analyze(data),
    onSuccess: () => invalidateAccountAndReports(queryClient),
  });
}

export function useAnalysisStatus(id: string) {
  const { status } = useSession();
  const queryClient = useQueryClient();
  const queryKey = ['analysisStatus', id];

  return useQuery({
    queryKey,
    queryFn: async () => {
      const result = await apiClient.getAnalysisStatus(id);
      const previous = queryClient.getQueryData<AnalysisStatus>(queryKey);
      if ((result.status === 'completed' || result.status === 'failed') && result.status !== previous?.status) {
        invalidateAccountAndReports(queryClient);
        void queryClient.invalidateQueries({ queryKey: ['report', id] });
      }
      return result;
    },
    refetchInterval: ({ state }) => {
      const status = state.data?.status;
      const notFound = state.error instanceof ApiError && state.error.status === 404;
      return notFound || status === 'completed' || status === 'failed' ? false : 3000;
    },
    enabled: status === 'authenticated' && !!id,
  });
}

export function useReport(id: string) {
  const { status } = useSession();

  return useQuery({
    queryKey: ['report', id],
    queryFn: () => apiClient.getReport(id),
    enabled: status === 'authenticated' && !!id,
  });
}

export function useReports() {
  const { status } = useSession();

  return useQuery({
    queryKey: ['reports'],
    enabled: status === 'authenticated',
    queryFn: () => apiClient.getReports(),
  });
}
