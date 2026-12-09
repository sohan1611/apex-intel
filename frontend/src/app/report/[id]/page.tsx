'use client';

import type { ReactNode } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Loader2 } from 'lucide-react';
import { Navbar } from '@/components/layout/Navbar';
import ReportView from '@/features/report/ReportView';
import { useReport } from '@/hooks/use-api';
import { ApiError } from '@/lib/api-client';

const actionClass = 'inline-flex items-center rounded-lg border border-border-default px-4 py-2 text-sm font-medium text-text-primary hover:bg-bg-tertiary';

function ReportPageFrame({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-bg-primary flex flex-col pt-14">
      <Navbar />
      <main className="flex-1 flex flex-col items-center justify-center p-6 text-center">
        {children}
      </main>
    </div>
  );
}

function ReportState({ title, message, children }: {
  title: string;
  message?: string;
  children: ReactNode;
}) {
  return (
    <ReportPageFrame>
      <h1 className="text-2xl font-bold text-text-primary">{title}</h1>
      {message && <p className="mt-2 text-text-secondary">{message}</p>}
      <div className="mt-6 flex flex-wrap justify-center gap-3">{children}</div>
    </ReportPageFrame>
  );
}

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const { data: report, isPending, isError, error, refetch } = useReport(id);

  if (isPending) {
    return (
      <ReportPageFrame>
        <div role="status">
          <Loader2 aria-hidden="true" className="h-8 w-8 animate-spin text-accent-primary" />
          <span className="sr-only">Loading report</span>
        </div>
      </ReportPageFrame>
    );
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <ReportState title="Report not found" message="This report doesn't exist or belongs to another account.">
        <Link href="/reports" className={actionClass}>Back to reports</Link>
        <Link href="/analyze" className={actionClass}>Start an analysis</Link>
      </ReportState>
    );
  }

  if (isError || !report) {
    return (
      <ReportState title="We couldn't load this report" message={error?.message || 'Please try again.'}>
        <button type="button" onClick={() => void refetch()} className={actionClass}>Retry</button>
      </ReportState>
    );
  }

  if (report.status === 'failed') {
    return (
      <ReportState
        title="This analysis failed"
        message={report.error_log?.message || 'The analysis failed. Your analysis credit has been refunded — please try again.'}
      >
        <Link href="/analyze" className={actionClass}>Start an analysis</Link>
      </ReportState>
    );
  }

  if (report.status !== 'completed') {
    return (
      <ReportState title="This analysis is still running">
        <Link href={`/analysis/${id}`} className={actionClass}>View progress</Link>
      </ReportState>
    );
  }

  return <ReportView report={report} />;
}
