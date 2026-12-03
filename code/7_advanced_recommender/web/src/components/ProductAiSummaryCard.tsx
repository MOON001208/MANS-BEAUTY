'use client';

import type { ResolvedProductAiSummary } from '../lib/product-ai-summary';

export interface ProductAiSummaryCardProps {
  summary: ResolvedProductAiSummary | null | undefined;
}

export function ProductAiSummaryCard({ summary }: ProductAiSummaryCardProps) {
  if (!summary || typeof summary.summary !== 'string' || !summary.summary.trim()) {
    return null;
  }

  return (
    <section className="product-ai-summary-card" aria-label="AI 요약">
      <div className="product-ai-summary-header">
        <span className="product-ai-summary-badge">AI 요약</span>
        {summary.reviewCountUsed != null && summary.reviewCountUsed > 0 && (
          <span className="product-ai-summary-meta">
            리뷰 {summary.reviewCountUsed.toLocaleString()}건 기반
          </span>
        )}
      </div>
      <p className="product-ai-summary-text">{summary.summary}</p>
    </section>
  );
}
