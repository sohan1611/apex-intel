import Link from 'next/link';
import { Lock } from 'lucide-react';

export default function LockedSection() {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border-default bg-bg-secondary p-4">
      <Lock aria-hidden="true" className="h-5 w-5 shrink-0 text-text-tertiary" />
      <p className="text-sm text-text-secondary">Available on the Pro plan or with a single-report credit.</p>
      <Link href="/pricing" className="text-sm font-medium text-accent-primary hover:underline">
        Unlock full due diligence
      </Link>
    </div>
  );
}
