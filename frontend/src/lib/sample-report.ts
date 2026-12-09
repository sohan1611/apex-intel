import { MOCK_REPORT } from '@/lib/mock-data';
import { normalizeFullReport } from '@/lib/report-normalize';

export const SAMPLE_REPORT = normalizeFullReport({ ...MOCK_REPORT, locked_sections: [] });
