import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';
import {
  PRODUCT_AI_SUMMARY_SCHEMA_VERSION,
  isValidProductAiSummaryCatalog,
  loadProductAiSummaryCatalog,
  productAiSummaryUrl,
  resetProductAiSummaryCache,
  resolveProductAiSummary,
} from '../src/lib/product-ai-summary.ts';
import { PROFILE_VERSION } from '../src/lib/recommendation.ts';

const componentDir = fileURLToPath(new URL('../src/components/', import.meta.url));
const libDir = fileURLToPath(new URL('../src/lib/', import.meta.url));
const jsxRuntimeHref = import.meta.resolve('react/jsx-runtime');

function transpileComponentToDataUrl(fileName, replacements = {}) {
  const fullPath = path.resolve(componentDir, fileName);
  let code = ts.transpileModule(readFileSync(fullPath, 'utf8'), {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText;
  code = code.replace(/from\s+['"]react\/jsx-runtime['"]/g, `from ${JSON.stringify(jsxRuntimeHref)}`);
  for (const [specifier, resolvedHref] of Object.entries(replacements)) {
    const escaped = specifier.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    code = code.replace(new RegExp(`from\\s+['"]${escaped}['"]`, 'g'), `from ${JSON.stringify(resolvedHref)}`);
  }
  return `data:text/javascript;base64,${Buffer.from(code).toString('base64')}`;
}

const contractHref = pathToFileURL(path.resolve(componentDir, 'reviewSummaryContract.ts')).href;
const recommendationHref = pathToFileURL(path.resolve(libDir, 'recommendation.ts')).href;
const aiCardDataUrl = transpileComponentToDataUrl('ProductAiSummaryCard.tsx');
const evidenceListDataUrl = transpileComponentToDataUrl('EvidenceReviewList.tsx', {
  './reviewSummaryContract': contractHref,
});
const modalSectionsDataUrl = transpileComponentToDataUrl('ProductModalSections.tsx', {
  '../lib/recommendation': recommendationHref,
  './EvidenceReviewList': evidenceListDataUrl,
  './ProductAiSummaryCard': aiCardDataUrl,
});

const { ProductAiSummaryCard } = await import(aiCardDataUrl);
const { ProductModalHeader, ProductReviewScores } = await import(modalSectionsDataUrl);

function makeSampleProduct() {
  return {
    id: 'A000000161010',
    name: '[덱스 PICK] 오브제 내추럴 커버 파운데이션 13g',
    brand: 'OBgE',
    category: '파운데이션',
    product_type: 'stick',
    price: 36800,
    original_price: 36800,
    star_rating: 4.8,
    review_count: 8890,
    thumbnail_url: '',
    product_url: 'https://www.oliveyoung.co.kr/store/goods/getGoodsDetail.do?goodsNo=A000000161010',
    ingredients_raw: null,
    ingredient_level: '성분 확인',
    coverage_score: 4.3,
    longevity_score: 4.1,
    lightweight_score: 4.2,
    suitable_shades: ['23'],
    shade_options: { '23': '2호 베이지' },
    suitable_skin_types: ['combination'],
    suitable_concerns: ['pore'],
    compat_oily: 0.75,
    compat_dry: 0.7,
    compat_sensitive: 0.72,
    compat_combination: 0.8,
    last_updated_at: '2026-12-03T00:00:00Z',
    profile_metadata: {
      version: PROFILE_VERSION,
      analyzed_count: 500,
      formulation: {
        basis: 'seller_verified',
        verified_fact: '스틱 타입 본품 확인.',
        source_url: 'https://image.oliveyoung.co.kr/uploads/sample.jpg',
        evidence_review_ids: ['rf1', 'rf2'],
      },
      evidence_counts: { coverage: 120, longevity: 95, lightweight: 80 },
      evidence_review_ids: {
        coverage: ['rc1', 'rc2', 'r_foreign'],
        longevity: ['rl1'],
        lightweight: ['rw1'],
      },
      wear_attributes: {
        naturalness: {
          score: 4.4,
          evidence_count: 60,
          positive_count: 52,
          negative_count: 8,
          mixed_count: 3,
          positive_review_ids: ['wn1'],
          negative_review_ids: ['wn2'],
          mixed_review_ids: ['wn3'],
        },
        transfer_resistance: {
          score: 3.8,
          evidence_count: 20,
          positive_count: 14,
          negative_count: 6,
          mixed_count: 1,
          positive_review_ids: ['wt1'],
          negative_review_ids: [],
          mixed_review_ids: [],
        },
        smoothness: {
          score: null,
          evidence_count: 2,
          positive_count: 2,
          negative_count: 0,
          mixed_count: 0,
          positive_review_ids: ['ws1'],
          negative_review_ids: [],
          mixed_review_ids: [],
        },
      },
      option_wear: {
        '2호 베이지': {
          review_count: 42,
          attributes: {
            naturalness: {
              score: 4.6,
              evidence_count: 15,
              positive_count: 14,
              negative_count: 1,
              mixed_count: 0,
              positive_review_ids: ['wn_opt1'],
              negative_review_ids: [],
              mixed_review_ids: [],
            },
          },
        },
      },
    },
  };
}

function makeEvidenceMap() {
  const rows = [
    { id: 'rf1', product_id: 'A000000161010', rating: 5, content: '스틱이라 간편해요.', skin_type: '복합성', option_name: '2호 베이지', author: 'PRIVATE_AUTHOR' },
    { id: 'rf2', product_id: 'A000000161010', rating: 4, content: '스틱 파데라 손에 안 묻어요.', skin_type: '지성', option_name: '2호 베이지', author: 'PRIVATE_AUTHOR' },
    { id: 'rc1', product_id: 'A000000161010', rating: 5, content: '커버력이 자연스럽게\r\n잘   가려져요.', skin_type: '지성', option_name: '2호 베이지', author: 'PRIVATE_AUTHOR' },
    { id: 'rc2', product_id: 'A000000161010', rating: 4, content: '잡티 커버가 무난합니다.', skin_type: '복합성', option_name: '3호 샌드', author: 'PRIVATE_AUTHOR' },
    { id: 'r_foreign', product_id: 'OTHER_PRODUCT', rating: 1, content: '다른 상품 리뷰는 절대 노출되면 안 됨', skin_type: '건성', option_name: '', author: 'PRIVATE_AUTHOR' },
    { id: 'wn1', product_id: 'A000000161010', rating: 5, content: '화장 티가 거의 안 나요.', skin_type: '복합성', option_name: '2호 베이지', author: 'PRIVATE_AUTHOR' },
    { id: 'wn2', product_id: 'A000000161010', rating: 3, content: '많이 바르면 티가 조금 납니다.', skin_type: '건성', option_name: '1호 아이보리', author: 'PRIVATE_AUTHOR' },
    { id: 'wn3', product_id: 'A000000161010', rating: 4, content: '자연스럽지만 밝은 호수는 티가 나요.', skin_type: '복합성', option_name: '1호 아이보리', author: 'PRIVATE_AUTHOR' },
    { id: 'wn_opt1', product_id: 'A000000161010', rating: 5, content: '2호 베이지가 특히 자연스러워요.', skin_type: '복합성', option_name: '2호 베이지', author: 'PRIVATE_AUTHOR' },
  ];
  return new Map(rows.map(row => [row.id, row]));
}

test('productAiSummaryUrl resolves relative to root and GitHub Pages basePath', () => {
  assert.equal(productAiSummaryUrl('http://127.0.0.1:3000/'), 'http://127.0.0.1:3000/product_ai_summaries.json');
  assert.equal(
    productAiSummaryUrl('https://moon001208.github.io/MANS-BEAUTY/'),
    'https://moon001208.github.io/MANS-BEAUTY/product_ai_summaries.json',
  );
  assert.equal(
    productAiSummaryUrl('https://moon001208.github.io/MANS-BEAUTY/index.html'),
    'https://moon001208.github.io/MANS-BEAUTY/product_ai_summaries.json',
  );
});

test('resolveProductAiSummary returns valid ready entry and fails closed on every invalid case', () => {
  const validCatalog = {
    schema_version: PRODUCT_AI_SUMMARY_SCHEMA_VERSION,
    generated_at: '2026-12-03T00:00:00Z',
    model: 'gemini',
    product_count: 1,
    items: {
      A000000161010: {
        product_id: 'A000000161010',
        product_name: '오브제',
        summary: '  건조하거나 들뜸이 없고 편하게 바를 수 있습니다.\n자연스러운 톤 보정으로 입문자도 무난하게 사용합니다.  ',
        review_count_used: 120,
        status: 'ready',
      },
      NO_COUNT: {
        summary: '리뷰 수 메타 없이도 정상 표시됩니다.',
        review_count_used: 0,
        status: 'ready',
      },
      PENDING: {
        product_id: 'PENDING',
        summary: '준비 중 문구',
        review_count_used: 10,
        status: 'pending',
      },
      EMPTY: {
        product_id: 'EMPTY',
        summary: '   \n\t  ',
        review_count_used: 10,
        status: 'ready',
      },
      NON_STRING: {
        product_id: 'NON_STRING',
        summary: ['배열'],
        review_count_used: 10,
        status: 'ready',
      },
      WRONG_ID: {
        product_id: 'ANOTHER_PRODUCT',
        summary: '다른 상품의 요약',
        review_count_used: 50,
        status: 'ready',
      },
    },
  };

  assert.equal(isValidProductAiSummaryCatalog(validCatalog), true);
  assert.deepEqual(resolveProductAiSummary(validCatalog, 'A000000161010'), {
    productId: 'A000000161010',
    summary: '건조하거나 들뜸이 없고 편하게 바를 수 있습니다.\n자연스러운 톤 보정으로 입문자도 무난하게 사용합니다.',
    reviewCountUsed: 120,
  });
  assert.deepEqual(resolveProductAiSummary(validCatalog, 'NO_COUNT'), {
    productId: 'NO_COUNT',
    summary: '리뷰 수 메타 없이도 정상 표시됩니다.',
    reviewCountUsed: null,
  });

  // Fail-closed cases
  assert.equal(resolveProductAiSummary(validCatalog, 'MISSING_ID'), null);
  assert.equal(resolveProductAiSummary(validCatalog, 'toString'), null);
  assert.equal(resolveProductAiSummary(validCatalog, 'PENDING'), null);
  assert.equal(resolveProductAiSummary(validCatalog, 'EMPTY'), null);
  assert.equal(resolveProductAiSummary(validCatalog, 'NON_STRING'), null);
  assert.equal(resolveProductAiSummary(validCatalog, 'WRONG_ID'), null);
  assert.equal(resolveProductAiSummary(null, 'A000000161010'), null);
  assert.equal(
    resolveProductAiSummary({ ...validCatalog, schema_version: 'ai-product-summary-v2' }, 'A000000161010'),
    null,
  );
  assert.equal(
    resolveProductAiSummary({ schema_version: PRODUCT_AI_SUMMARY_SCHEMA_VERSION, items: [] }, 'A000000161010'),
    null,
  );
});

test('loadProductAiSummaryCatalog fails closed on 404, network error, invalid JSON, and schema mismatch', async () => {
  const validPayload = {
    schema_version: PRODUCT_AI_SUMMARY_SCHEMA_VERSION,
    items: { p1: { product_id: 'p1', summary: '요약 문장입니다.', review_count_used: 15, status: 'ready' } },
  };

  const okResult = await loadProductAiSummaryCatalog({
    url: 'http://localhost/product_ai_summaries.json',
    fetcher: async () => new Response(JSON.stringify(validPayload), { status: 200 }),
  });
  assert.equal(okResult?.items.p1.summary, '요약 문장입니다.');

  const notFound = await loadProductAiSummaryCatalog({
    url: 'http://localhost/product_ai_summaries.json',
    fetcher: async () => new Response('Not Found', { status: 404 }),
  });
  assert.equal(notFound, null);

  const networkError = await loadProductAiSummaryCatalog({
    url: 'http://localhost/product_ai_summaries.json',
    fetcher: async () => { throw new Error('ECONNREFUSED'); },
  });
  assert.equal(networkError, null);

  const badJson = await loadProductAiSummaryCatalog({
    url: 'http://localhost/product_ai_summaries.json',
    fetcher: async () => new Response('<html>404</html>', { status: 200 }),
  });
  assert.equal(badJson, null);

  const wrongSchema = await loadProductAiSummaryCatalog({
    url: 'http://localhost/product_ai_summaries.json',
    fetcher: async () => new Response(JSON.stringify({ schema_version: 'wrong-v0', items: {} }), { status: 200 }),
  });
  assert.equal(wrongSchema, null);

  // Default module cache retries after transient error and caches valid catalog
  const originalFetch = globalThis.fetch;
  let calls = 0;
  resetProductAiSummaryCache();
  try {
    globalThis.fetch = async () => {
      calls += 1;
      if (calls === 1) throw new Error('temporary network glitch');
      return new Response(JSON.stringify(validPayload), { status: 200 });
    };
    assert.equal(await loadProductAiSummaryCatalog(), null);
    const second = await loadProductAiSummaryCatalog();
    const third = await loadProductAiSummaryCatalog();
    assert.equal(second?.items.p1.summary, '요약 문장입니다.');
    assert.equal(third, second);
    assert.equal(calls, 2);
  } finally {
    globalThis.fetch = originalFetch;
    resetProductAiSummaryCache();
  }
});

test('ProductAiSummaryCard renders badge, text, optional count, and returns empty markup when null', () => {
  const readyHtml = renderToStaticMarkup(
    React.createElement(ProductAiSummaryCard, {
      summary: {
        productId: 'A000000161010',
        summary: '건조하거나 들뜸이 없고 편하게 바를 수 있는 상품입니다.',
        reviewCountUsed: 120,
      },
    }),
  );
  assert.match(readyHtml, /AI 요약/);
  assert.match(readyHtml, /리뷰 120건 기반/);
  assert.match(readyHtml, /건조하거나 들뜸이 없고 편하게 바를 수 있는 상품입니다\./);

  const noCountHtml = renderToStaticMarkup(
    React.createElement(ProductAiSummaryCard, {
      summary: {
        productId: 'A000000161010',
        summary: '자연스럽게 피부 톤을 정리해 줍니다.',
        reviewCountUsed: null,
      },
    }),
  );
  assert.match(noCountHtml, /AI 요약/);
  assert.doesNotMatch(noCountHtml, /기반/);

  assert.equal(renderToStaticMarkup(React.createElement(ProductAiSummaryCard, { summary: null })), '');
  assert.equal(
    renderToStaticMarkup(
      React.createElement(ProductAiSummaryCard, {
        summary: { productId: 'p', summary: '   ', reviewCountUsed: 10 },
      }),
    ),
    '',
  );
});

test('ProductModalHeader places AI summary between formulation (with evidence toggle) and rating/price, and fails closed cleanly', () => {
  const product = makeSampleProduct();
  const evidenceById = makeEvidenceMap();
  const readySummary = {
    productId: product.id,
    summary: '건조하거나 들뜸이 없고 편하게 잘 바를 수 있는 상품입니다.\n자연스러운 톤 보정이 강점입니다.',
    reviewCountUsed: 120,
  };

  const html = renderToStaticMarkup(
    React.createElement(ProductModalHeader, {
      product,
      aiSummary: readySummary,
      evidenceById,
      openEvidence: null,
      onToggleEvidence() {},
      onClose() {},
    }),
  );

  const formIdx = html.indexOf('스틱 파운데이션');
  const sellerFactIdx = html.indexOf('스틱 타입 본품 확인.');
  const formBtnIdx = html.indexOf('제형 근거 리뷰 2건 보기');
  const aiIdx = html.indexOf('AI 요약');
  const ratingIdx = html.indexOf('리뷰 8,890개');
  const priceIdx = html.indexOf('36,800원');

  assert.ok(formIdx >= 0);
  assert.ok(sellerFactIdx > formIdx);
  assert.ok(formBtnIdx > sellerFactIdx);
  assert.ok(aiIdx > formBtnIdx, 'AI 요약 must appear below formulation and its evidence button');
  assert.ok(ratingIdx > aiIdx, 'Star rating and review count must appear below AI 요약');
  assert.ok(priceIdx > ratingIdx);
  assert.doesNotMatch(html, /PRIVATE_AUTHOR/);

  // Opening formulation evidence shows raw formulation reviews without author
  const openedFormHtml = renderToStaticMarkup(
    React.createElement(ProductModalHeader, {
      product,
      aiSummary: readySummary,
      evidenceById,
      openEvidence: 'formulation',
      onToggleEvidence() {},
      onClose() {},
    }),
  );
  assert.match(openedFormHtml, /제형 근거 리뷰 닫기/);
  assert.match(openedFormHtml, /스틱이라 간편해요\./);
  assert.doesNotMatch(openedFormHtml, /PRIVATE_AUTHOR/);

  // Fail-closed: null summary hides AI card with zero error boxes while preserving formulation + rating
  const hiddenHtml = renderToStaticMarkup(
    React.createElement(ProductModalHeader, {
      product,
      aiSummary: null,
      evidenceById,
      openEvidence: null,
      onToggleEvidence() {},
      onClose() {},
    }),
  );
  assert.match(hiddenHtml, /스틱 파운데이션/);
  assert.match(hiddenHtml, /제형 근거 리뷰 2건 보기/);
  assert.match(hiddenHtml, /리뷰 8,890개/);
  assert.doesNotMatch(hiddenHtml, /AI 요약|product-ai-summary-card|요약 자료가 없|불러오지 못/);
});

test('ProductReviewScores restores score bars + raw evidence disclosure without rule-based summary cards', () => {
  const product = makeSampleProduct();
  const evidenceById = makeEvidenceMap();

  const closedHtml = renderToStaticMarkup(
    React.createElement(ProductReviewScores, {
      product,
      wearScope: '',
      onWearScopeChange() {},
      evidenceById,
      evidenceError: '',
      openEvidence: null,
      onToggleEvidence() {},
    }),
  );
  assert.match(closedHtml, /📊 리뷰 표현 기반 점수/);
  assert.match(closedHtml, /커버력/);
  assert.match(closedHtml, /지속력/);
  assert.match(closedHtml, /착용감/);
  assert.match(closedHtml, /화장 티·묻어남·들뜸에 대한 리뷰/);
  assert.match(closedHtml, /근거 리뷰 2건 보기/); // coverage has 2 own + 1 foreign filtered out
  assert.match(closedHtml, /근거 리뷰 3건 보기/); // naturalness has 3 own reviews
  assert.doesNotMatch(closedHtml, /규칙 기반 리뷰 요약|review-summary-card|확인 표본|전체 자동 분류/);
  assert.doesNotMatch(closedHtml, /PRIVATE_AUTHOR|다른 상품 리뷰는 절대/);

  // Expanding coverage shows own raw reviews with preserved whitespace and excludes foreign product_id & author
  const openCoverageHtml = renderToStaticMarkup(
    React.createElement(ProductReviewScores, {
      product,
      wearScope: '',
      onWearScopeChange() {},
      evidenceById,
      evidenceError: '',
      openEvidence: 'coverage',
      onToggleEvidence() {},
    }),
  );
  assert.match(openCoverageHtml, /근거 리뷰 닫기/);
  assert.ok(openCoverageHtml.includes('커버력이 자연스럽게\r\n잘   가려져요.'));
  assert.doesNotMatch(openCoverageHtml, /다른 상품 리뷰는 절대|PRIVATE_AUTHOR/);

  // Option scope selector preserves option_wear switching and scoped evidence expansion
  const scopedHtml = renderToStaticMarkup(
    React.createElement(ProductReviewScores, {
      product,
      wearScope: '2호 베이지',
      onWearScopeChange() {},
      evidenceById,
      evidenceError: '',
      openEvidence: 'wear:2호 베이지:naturalness',
      onToggleEvidence() {},
    }),
  );
  assert.match(scopedHtml, /리뷰에 기록된 옵션명 그대로입니다/);
  assert.match(scopedHtml, /2호 베이지가 특히 자연스러워요\./);
  assert.doesNotMatch(scopedHtml, /규칙 기반 리뷰 요약|PRIVATE_AUTHOR/);
});

test('page.tsx connects top AI summary and removes lower ReviewSummarySection wiring', () => {
  const pageSource = readFileSync(new URL('../src/app/page.tsx', import.meta.url), 'utf8');
  assert.match(pageSource, /loadProductAiSummaryCatalog/);
  assert.match(pageSource, /resolveProductAiSummary/);
  assert.match(pageSource, /ProductModalHeader/);
  assert.match(pageSource, /ProductReviewScores/);
  assert.doesNotMatch(pageSource, /ReviewSummarySection/);
  assert.doesNotMatch(pageSource, /loadReviewSummaryCatalog/);
});
