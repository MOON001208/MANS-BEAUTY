export const PRODUCT_AI_SUMMARY_SCHEMA_VERSION = 'ai-product-summary-v1' as const;

export interface ProductAiSummaryItem {
  product_id?: string;
  product_name?: string;
  summary: string;
  review_count_used?: number;
  status: string;
}

export interface ProductAiSummaryCatalog {
  schema_version: typeof PRODUCT_AI_SUMMARY_SCHEMA_VERSION;
  generated_at?: string;
  model?: string;
  product_count?: number;
  items: Record<string, ProductAiSummaryItem>;
}

export interface ResolvedProductAiSummary {
  productId: string;
  summary: string;
  reviewCountUsed: number | null;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function isValidProductAiSummaryCatalog(value: unknown): value is ProductAiSummaryCatalog {
  if (!isPlainObject(value)) return false;
  if (value.schema_version !== PRODUCT_AI_SUMMARY_SCHEMA_VERSION) return false;
  if (!isPlainObject(value.items)) return false;
  return true;
}

/**
 * Resolves a single product's precomputed AI summary with strict fail-closed validation.
 * Returns null whenever the catalog or entry is missing, malformed, not ready, empty,
 * or attributed to a different product ID.
 */
export function resolveProductAiSummary(
  catalog: ProductAiSummaryCatalog | null | undefined,
  productId: string,
): ResolvedProductAiSummary | null {
  if (!isValidProductAiSummaryCatalog(catalog)) return null;
  if (typeof productId !== 'string' || !productId.trim()) return null;
  if (!Object.prototype.hasOwnProperty.call(catalog.items, productId)) return null;

  const entry: unknown = catalog.items[productId];
  if (!isPlainObject(entry)) return null;
  if (entry.status !== 'ready') return null;
  if (typeof entry.summary !== 'string') return null;

  const summary = entry.summary.trim();
  if (!summary) return null;

  if (entry.product_id !== undefined) {
    if (typeof entry.product_id !== 'string') return null;
    if (entry.product_id && entry.product_id !== productId) return null;
  }

  const rawCount = entry.review_count_used;
  const reviewCountUsed =
    typeof rawCount === 'number' && Number.isFinite(rawCount) && rawCount > 0
      ? Math.floor(rawCount)
      : null;

  return {
    productId,
    summary,
    reviewCountUsed,
  };
}

let cachedCatalogPromise: Promise<ProductAiSummaryCatalog | null> | undefined;

export function resetProductAiSummaryCache() {
  cachedCatalogPromise = undefined;
}

export function productAiSummaryUrl(baseHref = globalThis.location?.href ?? 'http://localhost/'): string {
  return new URL('./product_ai_summaries.json', baseHref).href;
}

export interface LoadProductAiSummaryOptions {
  fetcher?: typeof fetch;
  url?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
}

async function fetchProductAiSummaryCatalog(
  fetcher: typeof fetch,
  url: string,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<{ catalog: ProductAiSummaryCatalog | null; cacheable: boolean }> {
  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  const combinedSignal = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal;
  try {
    const response = await fetcher(url, { signal: combinedSignal });
    if (!response.ok) {
      return { catalog: null, cacheable: response.status === 404 };
    }
    const parsed: unknown = await response.json();
    if (!isValidProductAiSummaryCatalog(parsed)) {
      return { catalog: null, cacheable: true };
    }
    return { catalog: parsed, cacheable: true };
  } catch {
    return { catalog: null, cacheable: false };
  }
}

/**
 * Loads ./product_ai_summaries.json relative to the current page (safe with GitHub Pages basePath).
 * Always fails closed to null without throwing so the modal renders cleanly without an error box.
 */
export function loadProductAiSummaryCatalog(
  options: LoadProductAiSummaryOptions = {},
): Promise<ProductAiSummaryCatalog | null> {
  const { fetcher, url, signal, timeoutMs = 10_000 } = options;
  const useDefaultCache = !fetcher && !url && !signal;

  if (useDefaultCache && cachedCatalogPromise) {
    return cachedCatalogPromise;
  }

  const resolvedFetcher = fetcher ?? fetch;
  const resolvedUrl = url ?? productAiSummaryUrl();

  const request = fetchProductAiSummaryCatalog(resolvedFetcher, resolvedUrl, timeoutMs, signal).then(
    ({ catalog, cacheable }) => {
      if (useDefaultCache && !cacheable) {
        cachedCatalogPromise = undefined;
      }
      return catalog;
    },
  );

  if (useDefaultCache) {
    cachedCatalogPromise = request;
  }

  return request;
}
