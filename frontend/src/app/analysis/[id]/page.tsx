'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useState } from 'react';
import { CheckCircle2, ArrowRight, Loader2, AlertCircle } from 'lucide-react';
import { Navbar } from '@/components/layout/Navbar';
import { Footer } from '@/components/layout/Footer';
import { PageHeader } from '@/components/layout/PageHeader';
import { StatusBadge } from '@/components/ui/StatusBadge';
import { PipelineTracker } from '@/features/dashboard/PipelineTracker';
import { PIPELINE_PHASES } from '@/lib/pipeline-phases';
import type { AgentStatus, PipelinePhase } from '@/types/report';
import { useAnalysisStatus, useMe } from '@/hooks/use-api';
import { useSession } from 'next-auth/react';
import { ApiError } from '@/lib/api-client';
import type { BackendUser } from '@/lib/api-types';
import { getPlanRank } from '@/lib/subscription';

function phaseStatus(completed: boolean, current: boolean, failed: boolean): PipelinePhase['status'] {
  if (completed) return 'completed';
  if (!current) return 'queued';
  return failed ? 'failed' : 'running';
}

export default function AnalysisDashboardPage() {
  const { id } = useParams<{ id: string }>();
  const { data: session } = useSession();
  const { data: account } = useMe();
  const user = account ?? (session?.user as Partial<BackendUser> | undefined);
  const planRank = getPlanRank(user?.tier ?? 'FREE');
  const { data, isPending, isError, error } = useAnalysisStatus(id);
  const [dismissUpsell, setDismissUpsell] = useState(false);
  const [lastPhase, setLastPhase] = useState<{ id: string; index: number } | null>(null);

  const activePhase = PIPELINE_PHASES.findIndex((phase) => phase.id === data?.status);
  if (activePhase >= 0 && (lastPhase?.id !== id || lastPhase.index !== activePhase)) {
    setLastPhase({ id, index: activePhase });
  }

  if (isPending) {
    return (
      <div className="flex flex-col min-h-screen">
        <Navbar />
        <main className="flex-1 flex items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-accent-primary" />
        </main>
      </div>
    );
  }

  if (isError) {
    const notFound = error instanceof ApiError && error.status === 404;
    return (
      <div className="flex flex-col min-h-screen">
        <Navbar />
        <main className="flex-1 px-6 pt-16 pb-12">
          <div className="mx-auto max-w-2xl text-center">
            <AlertCircle className="h-12 w-12 text-signal-weak mx-auto mb-4" />
            <h1 className="text-2xl font-bold text-text-primary mb-2">Failed to load analysis status</h1>
            <p className="text-text-secondary">
              {notFound
                ? "We couldn't find this analysis. It may belong to another account."
                : 'We couldn’t load the analysis status. Please try again.'}
            </p>
            <div className="mt-6 flex justify-center gap-4">
              {notFound && <Link href="/reports" className="text-accent-primary hover:underline">View reports</Link>}
              <Link href="/analyze" className="text-accent-primary hover:underline">Start an analysis</Link>
            </div>
          </div>
        </main>
      </div>
    );
  }

  const isComplete = data.status === 'completed';
  const isFailed = data.status === 'failed';
  const overallProgress = data.progress;
  const failedPhase = PIPELINE_PHASES.findIndex((phase) => phase.id === data.error_log?.phase);
  const reportedPhase = PIPELINE_PHASES.findIndex((phase) => phase.id === data.current_phase);
  const previousPhase = lastPhase?.id === id ? lastPhase.index : -1;
  const phaseIndex = isFailed
    ? [failedPhase, reportedPhase, previousPhase].find((index) => index >= 0) ?? -1
    : activePhase;
  const phases: PipelinePhase[] = PIPELINE_PHASES.map((phase, index) => {
    const completed = isComplete || index < phaseIndex;
    const current = index === phaseIndex;
    const status = phaseStatus(completed, current, isFailed);
    const progress = completed ? 100 : current ? Math.max(0, Math.min(100, overallProgress * PIPELINE_PHASES.length - index * 100)) : 0;
    const agentStatus: AgentStatus = completed ? 'completed' : 'waiting';

    return {
      id: phase.id,
      name: phase.name,
      status,
      progress,
      agents: phase.agents.map((name) => ({ name, status: agentStatus })),
    };
  });
  const currentPhaseStatus = isComplete || isFailed || data.status === 'queued' ? data.status : 'running';

  return (
    <div className="flex flex-col min-h-screen">
      <Navbar />
      <PageHeader
        title={isComplete ? 'Analysis Complete' : isFailed ? 'Analysis Failed' : 'Analysis in Progress'}
        subtitle={phaseIndex >= 0 ? PIPELINE_PHASES[phaseIndex].name : undefined}
      >
        <div className="mt-2 flex items-center gap-4">
          <StatusBadge status={currentPhaseStatus} size="md" />
          <span className="text-sm font-mono text-text-secondary">{overallProgress}%</span>
        </div>
      </PageHeader>

      <main className="flex-1 px-6 pb-12">
        <div className="mx-auto max-w-7xl">
          <PipelineTracker phases={phases} overallProgress={overallProgress} />

          {/* Completion Banner */}
          {isComplete && <div className="mt-8 animate-fade-in">
            <div className="rounded-lg border border-status-completed/30 bg-status-completed/5 p-5 flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <CheckCircle2 className="h-6 w-6 text-status-completed flex-shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-text-primary">
                    Analysis Complete
                  </p>
                  <p className="text-xs text-text-secondary mt-0.5">
                    Your investment report is ready. Click below to view the full report.
                  </p>
                </div>
              </div>
              <Link
                href={`/report/${id}`}
                className="flex items-center gap-2 rounded-lg bg-accent-primary hover:bg-accent-hover text-white px-5 py-2.5 text-sm font-medium transition-all duration-200 hover:shadow-lg hover:shadow-accent-primary/20 flex-shrink-0"
              >
                View Investment Report
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
            
            {planRank < 3 && !dismissUpsell && (
              <div className="mt-4 rounded-lg bg-accent-primary/5 border border-accent-primary/20 p-4 flex flex-col sm:flex-row items-center justify-between gap-4 animate-fade-in shadow-sm relative">
                <div>
                  <p className="text-sm font-semibold text-accent-primary">
                    Want deeper due diligence?
                  </p>
                  <p className="text-xs text-text-secondary mt-0.5">
                    Unlock the complete 9-Agent pipeline.
                  </p>
                </div>
                <div className="flex items-center gap-3 w-full sm:w-auto">
                  <Link
                    href="/pricing"
                    className="w-full sm:w-auto text-center px-4 py-2 rounded-md bg-accent-primary text-white text-sm font-medium hover:bg-accent-hover transition-colors shadow-sm whitespace-nowrap"
                  >
                    Upgrade Now
                  </Link>
                  <button 
                    onClick={() => setDismissUpsell(true)}
                    className="text-text-tertiary hover:text-text-primary transition-colors text-xs underline shrink-0"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            )}
          </div>}

          {isFailed && (
            <div className="mt-8 rounded-lg border border-signal-weak/30 bg-signal-weak/5 p-5 flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <AlertCircle className="h-6 w-6 text-signal-weak flex-shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-text-primary">
                    Analysis Failed
                  </p>
                  <p className="text-xs text-text-secondary mt-0.5">
                    {data.error_log?.message || 'The analysis failed. Your analysis credit has been refunded — please try again.'}
                  </p>
                </div>
              </div>
              <Link
                href="/analyze"
                className="flex items-center gap-2 rounded-lg border border-border-default bg-bg-secondary hover:bg-bg-tertiary text-text-primary px-5 py-2.5 text-sm font-medium transition-all duration-200 flex-shrink-0"
              >
                ← Try again
              </Link>
            </div>
          )}
        </div>
      </main>
      <Footer />
    </div>
  );
}
