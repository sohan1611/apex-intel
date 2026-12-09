import type { FullReport, ReportListItem } from '@/types/report';

export function deriveReportTitle(inputType?: string | null, inputContent?: string | null): string {
  if (!inputContent?.trim()) return 'Untitled analysis';
  const content = inputContent.trim();

  if (inputType === 'url') {
    try {
      return new URL(content).hostname.replace(/^www\./, '') || inputContent;
    } catch {
      return inputContent;
    }
  }

  const title = content.split(/[\r\n]|(?<=[.!?])\s/, 1)[0].trim();
  return title.length > 60 ? `${title.slice(0, 59).trimEnd()}…` : title;
}

export function normalizeListItem(raw: ReportListItem): ReportListItem {
  const title = deriveReportTitle(raw.input_type, raw.input_content);
  return {
    ...raw,
    companyName: title,
    title,
    investmentScore: raw.total_score == null ? null : Math.round(raw.total_score),
    investmentSignal: raw.investment_signal ?? null,
    createdAt: raw.created_at,
  };
}

export function normalizeFullReport(raw: FullReport): FullReport {
  const scoreBreakdown = raw.score ? {
    marketOpportunity: raw.score.market_opportunity ?? null,
    competitionIntensity: raw.score.competition_intensity ?? null,
    executionFeasibility: raw.score.execution_feasibility ?? null,
    riskExposure: raw.score.risk_exposure ?? null,
  } : undefined;

  return {
    ...raw,
    companyName: deriveReportTitle(raw.input_type, raw.input_content),
    investmentScore: raw.score?.total_score == null ? null : Math.round(raw.score.total_score),
    investmentSignal: raw.score?.investment_signal ?? raw.investment_signal ?? null,
    confidenceScore: raw.overall_confidence_score == null ? null : Math.round(raw.overall_confidence_score * 100),
    redFlagCount: raw.red_flags?.length ?? 0,
    contradictionCount: raw.contradictions?.length ?? 0,
    locked_sections: raw.locked_sections ?? [],
    score: raw.score && { ...raw.score, ...scoreBreakdown },
    scoreBreakdown,
  };
}
