import type { Metadata } from 'next';
import Link from 'next/link';
import ReportView from '@/features/report/ReportView';
import { SAMPLE_REPORT } from '@/lib/sample-report';

export const metadata: Metadata = {
  title: { absolute: 'Sample Due Diligence Report — Apex Intel' },
  description: 'Explore a complete Apex Intel due diligence report for NutriSync, a fictional startup.',
};

export default function SampleReportPage() {
  return (
    <ReportView
      report={SAMPLE_REPORT}
      mode="sample"
      banner={(
        <div className="sample-report-banner lg:ml-56 border-b border-accent-primary/30 bg-accent-primary/10">
          <div className="mx-auto max-w-4xl px-6 py-6 lg:px-10">
            <p className="text-lg font-semibold text-text-primary">
              Sample report — NutriSync is a fictional company used to illustrate a full Apex Intel analysis.
            </p>
            <div className="sample-report-actions mt-4 flex flex-wrap gap-3">
              <Link
                href="/signup?callbackUrl=/analyze"
                className="rounded-lg bg-accent-primary px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
              >
                Analyze your own startup
              </Link>
              <Link
                href="/pricing"
                className="rounded-lg border border-border-hover px-4 py-2 text-sm font-medium text-text-primary hover:bg-bg-tertiary"
              >
                See pricing
              </Link>
            </div>
          </div>
        </div>
      )}
    />
  );
}
