'use client';

import type { Product, Review, WearAttributeKey } from '../lib/supabase';
import type { ResolvedProductAiSummary } from '../lib/product-ai-summary';
import { FEATURE_CONFIG, hasCurrentProfile } from '../lib/recommendation';
import { EvidenceReviewList, InlineStarRating } from './EvidenceReviewList';
import { ProductAiSummaryCard } from './ProductAiSummaryCard';

export const PRODUCT_TYPE_LABELS: Record<string, string> = {
  cushion: '쿠션',
  liquid: '리퀴드 파운데이션',
  stick: '스틱 파운데이션',
  tone_lotion: '톤로션/BB',
  concealer: '컨실러',
  primer: '프라이머/베이스',
  shading: '쉐이딩',
  powder: '파우더/팩트',
  foundation_unknown: '파운데이션 (제형 미확인)',
  lip: '립 메이크업',
};

export function ModalScoreBar({
  label,
  value,
  color,
  count,
}: {
  label: string;
  value: number | null;
  color: string;
  count?: number;
}) {
  const pct = value == null ? 0 : Math.max(0, Math.min(100, ((value - 1) / 4) * 100));
  return (
    <div style={{ marginBottom: '8px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', marginBottom: '4px' }}>
        <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', minWidth: 0, overflowWrap: 'anywhere', wordBreak: 'keep-all' }}>
          {label}
        </span>
        <span style={{ fontSize: '0.75rem', fontWeight: 600, color, textAlign: 'right', flexShrink: 0 }}>
          {value?.toFixed(1) ?? '정보 부족'}
          {count != null && (
            <small style={{ display: 'block', fontWeight: 400, color: 'var(--text-muted)' }}>
              근거 {count}건
            </small>
          )}
        </span>
      </div>
      <div style={{ height: '6px', borderRadius: '3px', background: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
        <div
          style={{
            height: '100%',
            borderRadius: '3px',
            width: value ? `${pct}%` : '0%',
            background: color,
            transition: 'width 0.6s ease',
          }}
        />
      </div>
    </div>
  );
}

export function ModalIngredientBadge({ level }: { level: string | null }) {
  if (!level) return null;
  const config: Record<string, { color: string; bg: string }> = {
    '성분 확인': { color: '#4ade80', bg: 'rgba(74,222,128,0.12)' },
    '저자극': { color: '#60a5fa', bg: 'rgba(96,165,250,0.12)' },
    '일반': { color: '#94a3b8', bg: 'rgba(148,163,184,0.12)' },
  };
  const c = config[level] ?? config['일반'];
  return (
    <span
      style={{
        fontSize: '0.65rem',
        fontWeight: 600,
        padding: '2px 7px',
        borderRadius: '6px',
        color: c.color,
        background: c.bg,
        border: `1px solid ${c.color}33`,
      }}
    >
      {level === '자연유래' ? '🌿 ' : level === '저자극' ? '💙 ' : ''}
      {level}
    </span>
  );
}

export interface ProductModalHeaderProps {
  product: Product;
  aiSummary: ResolvedProductAiSummary | null;
  evidenceById: ReadonlyMap<string, Review>;
  openEvidence: string | null;
  onToggleEvidence: (key: string) => void;
  onClose: () => void;
}

export function ProductModalHeader({
  product,
  aiSummary,
  evidenceById,
  openEvidence,
  onToggleEvidence,
  onClose,
}: ProductModalHeaderProps) {
  const currentProfile = hasCurrentProfile(product);
  const meta = currentProfile ? product.profile_metadata : null;

  return (
    <div className="modal-header">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '4px' }}>
            <p
              style={{
                fontSize: '0.72rem',
                color: '#a5b4fc',
                fontWeight: 700,
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
              }}
            >
              {product.brand}
            </p>
            <ModalIngredientBadge level={currentProfile ? product.ingredient_level : null} />
          </div>
          <h2
            style={{
              fontSize: '1.15rem',
              fontWeight: 800,
              lineHeight: 1.3,
              marginBottom: '8px',
              overflowWrap: 'anywhere',
              wordBreak: 'keep-all',
            }}
          >
            {product.name}
          </h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="상품 상세 닫기"
          style={{
            width: '34px',
            height: '34px',
            borderRadius: '10px',
            border: '1px solid var(--border-color)',
            background: 'transparent',
            color: 'var(--text-muted)',
            cursor: 'pointer',
            flexShrink: 0,
            fontSize: '1rem',
          }}
        >
          ✕
        </button>
      </div>

      <div className="modal-formulation-block">
        <p className="modal-formulation-label">
          {PRODUCT_TYPE_LABELS[product.product_type ?? ''] ?? '제형 미확인'}
        </p>
        {meta?.formulation?.basis === 'seller_verified' &&
          meta.formulation.source_url?.startsWith('https://image.oliveyoung.co.kr/') && (
            <p className="modal-formulation-fact">
              {meta.formulation.verified_fact}{' '}
              <a
                href={meta.formulation.source_url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: '#a5b4fc' }}
              >
                판매자 상품 사진 보기
              </a>
            </p>
          )}
        <EvidenceReviewList
          toggleKey="formulation"
          productId={product.id}
          ids={meta?.formulation?.evidence_review_ids}
          evidenceById={evidenceById}
          open={openEvidence === 'formulation'}
          onToggle={onToggleEvidence}
          labelPrefix="제형 근거 리뷰"
          inline
        />
      </div>

      <ProductAiSummaryCard summary={aiSummary} />

      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', marginTop: '10px' }}>
        <InlineStarRating rating={product.star_rating || 0} />
        <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
          리뷰 {product.review_count?.toLocaleString()}개
        </span>
        <span
          style={{
            fontSize: '1.05rem',
            fontWeight: 800,
            background: 'var(--accent-gradient)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
          }}
        >
          {product.price == null ? '가격 정보 없음' : product.price.toLocaleString() + '원'}
        </span>
      </div>
    </div>
  );
}

export interface ProductReviewScoresProps {
  product: Product;
  wearScope: string;
  onWearScopeChange: (scope: string) => void;
  evidenceById: ReadonlyMap<string, Review>;
  evidenceError: string;
  openEvidence: string | null;
  onToggleEvidence: (key: string) => void;
}

export function ProductReviewScores({
  product,
  wearScope,
  onWearScopeChange,
  evidenceById,
  evidenceError,
  openEvidence,
  onToggleEvidence,
}: ProductReviewScoresProps) {
  const currentProfile = hasCurrentProfile(product);
  const meta = currentProfile ? product.profile_metadata : null;
  const scopedWear = wearScope ? meta?.option_wear?.[wearScope]?.attributes : meta?.wear_attributes;

  return (
    <>
      <div style={{ marginBottom: '20px' }}>
        <h3 style={{ fontSize: '0.9rem', fontWeight: 700, marginBottom: '12px' }}>📊 리뷰 표현 기반 점수</h3>
        <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: 12 }}>
          분석 리뷰 {product.profile_metadata?.analyzed_count?.toLocaleString() ?? 0}개 · 점수는 수집된 리뷰의 표현을 요약합니다. 근거가 부족한 항목은 정보 부족으로 표시합니다.
        </p>
        {evidenceError && (
          <p role="alert" style={{ fontSize: '0.72rem', color: '#f87171', marginBottom: 8 }}>
            {evidenceError}
          </p>
        )}
        {(
          [
            ['coverage', '커버력', '#a78bfa', product.coverage_score],
            ['longevity', '지속력', '#60a5fa', product.longevity_score],
            ['lightweight', '착용감', '#34d399', product.lightweight_score],
          ] as [string, string, string, number | null][]
        ).map(([key, label, color, value]) => (
          <div key={key}>
            <ModalScoreBar
              label={label}
              value={currentProfile ? value : null}
              color={color}
              count={meta?.evidence_counts?.[key] ?? 0}
            />
            <EvidenceReviewList
              toggleKey={key}
              productId={product.id}
              ids={meta?.evidence_review_ids?.[key]}
              evidenceById={evidenceById}
              open={openEvidence === key}
              onToggle={onToggleEvidence}
            />
          </div>
        ))}
      </div>

      <section aria-label="자연스러움과 사용감 근거" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: '0.9rem', fontWeight: 700, marginBottom: 12 }}>화장 티·묻어남·들뜸에 대한 리뷰</h3>
        <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: 12 }}>
          점수와 근거 수는 별개입니다. 명확한 근거가 3건 미만이면 정보 부족이며, 한 리뷰 안에서 평가가 엇갈리면 점수에서 제외합니다.
        </p>
        <label style={{ display: 'block', fontSize: '0.78rem', marginBottom: 12 }}>
          리뷰 범위
          <select
            value={wearScope}
            onChange={event => onWearScopeChange(event.target.value)}
            style={{
              display: 'block',
              width: '100%',
              maxWidth: '100%',
              minWidth: 0,
              marginTop: 6,
              padding: 8,
              background: '#171725',
              color: 'var(--text-primary)',
              border: '1px solid var(--border-color)',
              borderRadius: 8,
            }}
          >
            <option value="">상품 전체 리뷰</option>
            {Object.entries(meta?.option_wear ?? {}).map(([name, group]) => (
              <option key={name} value={name}>
                {name} · {group.review_count}건
              </option>
            ))}
          </select>
        </label>
        {wearScope && (
          <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: 12 }}>
            리뷰에 기록된 옵션명 그대로입니다. 과거 옵션이 포함되며 현재 판매 옵션·리뉴얼 전후와의 대응을 확인한 정보는 아닙니다. 추천 순위는 상품 전체 근거를 사용합니다.
          </p>
        )}
        {FEATURE_CONFIG.slice(0, 3).map(feature => {
          const wearKey = feature.key as WearAttributeKey;
          const entry = scopedWear?.[wearKey];
          const toggleKey = wearScope ? `wear:${wearScope}:${wearKey}` : `wear:${wearKey}`;
          return (
            <div key={feature.key} style={{ marginBottom: 14 }}>
              <ModalScoreBar
                label={feature.label}
                value={entry && entry.evidence_count >= 3 ? entry.score : null}
                count={entry?.evidence_count ?? 0}
                color={feature.color}
              />
              <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                긍정 {entry?.positive_count ?? 0}건 · 부정 {entry?.negative_count ?? 0}건 · 리뷰 안 평가 엇갈림 {entry?.mixed_count ?? 0}건
              </p>
              <EvidenceReviewList
                toggleKey={toggleKey}
                productId={product.id}
                ids={[
                  ...(entry?.positive_review_ids ?? []),
                  ...(entry?.negative_review_ids ?? []),
                  ...(entry?.mixed_review_ids ?? []),
                ]}
                evidenceById={evidenceById}
                open={openEvidence === toggleKey}
                onToggle={onToggleEvidence}
              />
            </div>
          );
        })}
      </section>
    </>
  );
}
