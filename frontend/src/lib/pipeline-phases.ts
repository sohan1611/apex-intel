export const PIPELINE_PHASES = [
  {
    id: 'structuring',
    name: 'Data Ingestion',
    agents: ['Website Scraper', 'Company Briefing'],
  },
  {
    id: 'analysis',
    name: 'Research & Analysis',
    agents: ['Market Analyst', 'Competitor Scanner', 'Risk Analyst', 'Assumption Validator', 'Execution Analyst'],
  },
  {
    id: 'contradictions',
    name: 'Cross-Validation',
    agents: ['Contradiction Detector'],
  },
  {
    id: 'synthesis',
    name: 'Synthesis',
    agents: ['Investment Memo Writer'],
  },
  {
    id: 'scoring',
    name: 'Scoring',
    agents: ['Scoring Engine'],
  },
] as const;
