'use client';

import Link from 'next/link';
import { Printer } from 'lucide-react';
import { MetricCard } from '@/components/ui/MetricCard';
import { SignalBadge } from '@/components/ui/SignalBadge';
import { formatPercentage, formatDate } from '@/lib/utils';
import type { FullReport } from '@/types/report';

interface ReportHeaderProps {
  report: FullReport;
  showBackLink?: boolean;
}

/**
 * Top-level header for a full investment report.
 * Displays the report title, analysis date, and four key
 * summary metrics (Score, Signal, Confidence, Red Flags).
 */
export default function ReportHeader({ report, showBackLink = false }: ReportHeaderProps) {
  const displayName = report.companyName || report.input_content || 'Analysis Report';
  const totalScore = report.score?.total_score ?? report.score?.total ?? report.investmentScore;
  const signal = report.score?.investment_signal ?? report.investment_signal ?? report.investmentSignal ?? null;
  const confidence = report.overall_confidence_score ?? report.confidenceScore ?? null;
  const redFlagCount = report.red_flags?.length ?? report.redFlagCount ?? 0;

  return (
    <header>
      <div className="flex flex-wrap justify-between items-start gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-text-primary">
            {displayName}
          </h1>
          <p className="text-sm text-text-tertiary mt-1">
            Analyzed {formatDate(report.created_at)}
          </p>
        </div>
        <div className="report-navigation flex flex-wrap items-center gap-3">
          {showBackLink && (
            <Link href="/reports" className="text-sm text-text-secondary hover:text-text-primary">
              Back to reports
            </Link>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-text-secondary bg-bg-secondary border border-border-default rounded-lg hover:text-text-primary hover:bg-bg-tertiary transition-colors"
          >
            <Printer aria-hidden="true" className="h-4 w-4" />
            Export PDF
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-6">
        {/* Score */}
        <MetricCard
          label="Score"
          value={totalScore == null ? '—' : `${totalScore}/100`}
        />

        {/* Signal — custom card matching MetricCard styling with SignalBadge */}
        <div className="relative bg-bg-tertiary rounded-xl p-4 border border-border-subtle">
          <p className="text-xs uppercase tracking-wider text-text-tertiary mb-1">
            Signal
          </p>
          <SignalBadge signal={signal} />
        </div>

        {/* Confidence */}
        <MetricCard
          label="Confidence"
          value={confidence != null ? formatPercentage(confidence) : '—'}
        />

        {/* Red Flags */}
        <MetricCard
          label="Red Flags"
          value={redFlagCount}
          variant={redFlagCount > 0 ? 'danger' : 'default'}
        />
      </div>
    </header>
  );
}
