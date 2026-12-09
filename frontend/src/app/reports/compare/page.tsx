'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useSession } from 'next-auth/react';
import { useQueries } from '@tanstack/react-query';
import { ChevronLeft, GitCompareArrows, ArrowRight } from 'lucide-react';
import { Navbar } from '@/components/layout/Navbar';
import { PageHeader } from '@/components/layout/PageHeader';
import { Footer } from '@/components/layout/Footer';
import ComparisonTable from '@/features/reports/ComparisonTable';
import { apiClient } from '@/lib/api-client';

function CompareSkeleton() {
  return (
    <div role="status" className="animate-pulse space-y-4 py-8">
      <span className="sr-only">Loading reports</span>
      <div className="h-8 w-52 rounded bg-bg-tertiary" />
      <div className="h-64 rounded-xl border border-border-default bg-bg-secondary" />
    </div>
  );
}

function CompareContent() {
  const searchParams = useSearchParams();
  const { status } = useSession();
  const requestedIds = (searchParams.get('ids') ?? '').split(',').map((id) => id.trim()).filter(Boolean);
  const ids = [...new Set(requestedIds)].slice(0, 4);
  const enabled = status === 'authenticated';
  const results = useQueries({
    queries: ids.map((id) => ({
      queryKey: ['report', id],
      queryFn: () => apiClient.getReport(id),
      enabled,
    })),
  });

  if (ids.length > 0 && (status === 'loading' || (enabled && results.some((result) => result.isPending)))) {
    return <CompareSkeleton />;
  }

  const reports = enabled ? results.flatMap((result) => (
    result.isSuccess && result.data.status === 'completed' ? [result.data] : []
  )) : [];
  const unavailableCount = ids.length - reports.length;
  const canCompare = reports.length >= 2;
  const instructions = 'Select 2 to 4 completed reports from your Reports Library to compare them side by side.';

  return (
    <>
      <PageHeader
        title={canCompare ? `Comparing ${reports.length} Reports` : 'Compare Reports'}
        action={
          <Link
            href="/reports"
            className="inline-flex items-center gap-1.5 rounded-lg border border-border-default px-4 py-2 text-sm font-medium text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-all"
          >
            <ChevronLeft className="h-4 w-4" />
            Back to Library
          </Link>
        }
      />

      {canCompare ? (
        <div className="mt-8">
          <ComparisonTable reports={reports} />
        </div>
      ) : (
        <div className="flex-1 flex items-center justify-center py-24">
          <div className="flex flex-col items-center text-center max-w-md">
            <div className="rounded-full bg-bg-tertiary p-4 mb-4">
              <GitCompareArrows className="h-12 w-12 text-text-muted" />
            </div>
            <h3 className="text-lg font-semibold text-text-primary mb-2">
              {ids.length === 0 ? 'No Reports Selected for Comparison' : 'At Least Two Completed Reports Are Needed'}
            </h3>
            <p className="text-sm text-text-secondary mb-6">
              {unavailableCount > 0 && (
                <>{unavailableCount} {unavailableCount === 1 ? 'report' : 'reports'} couldn&apos;t be compared.{' '}</>
              )}
              {instructions}
            </p>
            <Link
              href="/reports"
              className="inline-flex items-center gap-2 rounded-lg bg-accent-primary hover:bg-accent-hover text-white px-5 py-2.5 text-sm font-medium transition-all duration-200 hover:shadow-lg hover:shadow-accent-primary/20"
            >
              Go to Reports Library
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      )}
    </>
  );
}

export default function ComparePage() {
  return (
    <div className="min-h-screen flex flex-col bg-bg-primary pt-14">
      <Navbar />
      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <Suspense fallback={<CompareSkeleton />}>
          <CompareContent />
        </Suspense>
      </main>
      <Footer />
    </div>
  );
}
