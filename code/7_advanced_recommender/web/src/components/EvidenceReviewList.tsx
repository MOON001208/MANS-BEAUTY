'use client';

import type { Review } from '../lib/supabase';
import { resolveSampleReviews } from './reviewSummaryContract';

export interface EvidenceReviewListProps {
  toggleKey: string;
  productId: string;
  ids?: readonly string[];
  evidenceById: ReadonlyMap<string, Review>;
  open: boolean;
  onToggle: (key: string) => void;
  labelPrefix?: string;
  inline?: boolean;
}

export function InlineStarRating({ rating }: { rating: number }) {
  return (
    <div className="star-rating">
      {[1, 2, 3, 4, 5].map(step => (
        <svg
          key={step}
          width="13"
          height="13"
          viewBox="0 0 20 20"
          fill={step <= Math.round(rating) ? 'currentColor' : 'none'}
          stroke="currentColor"
          strokeWidth="1.5"
        >
          <path d="M10 1l2.39 4.84 5.34.78-3.87 3.77.91 5.33L10 13.28l-4.77 2.51.91-5.33-3.87-3.77 5.34-.78L10 1z" />
        </svg>
      ))}
    </div>
  );
}

export function EvidenceReviewList({
  toggleKey,
  productId,
  ids,
  evidenceById,
  open,
  onToggle,
  labelPrefix = '근거 리뷰',
  inline = false,
}: EvidenceReviewListProps) {
  const rawIds = ids ?? [];
  if (!rawIds.length) return null;

  const { matchedReviews: found } = resolveSampleReviews(
    productId,
    rawIds,
    evidenceById,
    rawIds.length,
  );
  if (!found.length) return null;

  const panelId = `evidence-panel-${toggleKey.replace(/[^a-zA-Z0-9_-]/g, '-')}`;

  return (
    <div style={{ marginBottom: inline ? 0 : '10px', minWidth: 0 }}>
      <button
        type="button"
        onClick={() => onToggle(toggleKey)}
        aria-expanded={open}
        aria-controls={panelId}
        style={{
          background: 'none',
          border: 'none',
          padding: '2px 0',
          color: '#a5b4fc',
          fontSize: '0.72rem',
          fontWeight: 500,
          cursor: 'pointer',
          textAlign: 'left',
          maxWidth: '100%',
          overflowWrap: 'anywhere',
        }}
      >
        {open ? `${labelPrefix} 닫기 ▲` : `${labelPrefix} ${found.length}건 보기 ▼`}
      </button>
      {open && (
        <div id={panelId} style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '6px' }}>
          {found.map(review => (
            <div
              key={review.id}
              style={{
                padding: '8px 10px',
                borderRadius: '8px',
                background: 'rgba(255,255,255,0.04)',
                border: '1px solid var(--border-color)',
                minWidth: 0,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap', marginBottom: '4px' }}>
                <InlineStarRating rating={review.rating} />
                {review.skin_type && <span className="skin-tag">{review.skin_type}</span>}
              </div>
              <p
                style={{
                  fontSize: '0.78rem',
                  lineHeight: 1.5,
                  color: 'var(--text-secondary)',
                  whiteSpace: 'pre-wrap',
                  overflowWrap: 'anywhere',
                  wordBreak: 'keep-all',
                }}
              >
                {review.content}
              </p>
              {review.option_name && (
                <p
                  style={{
                    fontSize: '0.68rem',
                    color: 'var(--text-muted)',
                    marginTop: '4px',
                    overflowWrap: 'anywhere',
                    wordBreak: 'keep-all',
                  }}
                >
                  옵션: {review.option_name}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
