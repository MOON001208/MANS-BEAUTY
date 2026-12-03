"""Validate static public product_ai_summaries.json against catalog and safety gates."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT = ROOT / "web/public/product_ai_summaries.json"
DEFAULT_CATALOG = ROOT / "web/public/catalog-fallback.json"

SCHEMA_VERSION = "ai-product-summary-v1"
TOP_LEVEL_KEYS = frozenset({"schema_version", "generated_at", "model", "product_count", "items"})
ITEM_KEYS = frozenset({"product_id", "product_name", "summary", "review_count_used", "status"})
ALLOWED_STATUSES = frozenset({"ready", "insufficient"})

MIN_HARD_LENGTH = 55
MAX_HARD_LENGTH = 160
MIN_RECOMMENDED_LENGTH = 70
MAX_RECOMMENDED_LENGTH = 140
MIN_READY_REVIEWS = 3

FORBIDDEN_PATTERNS = [
    ("mechanical_meta", re.compile(r"확인한\s*표본|리뷰\s*표본|수집된\s*표본|표본에는|표본\s*기준")),
    ("error_placeholder", re.compile(r"\b(?:TODO|TBD|FIXME|undefined|NaN|Traceback|Exception|Error)\b", re.I)),
    ("ai_boilerplate", re.compile(r"AI\s*모델로서|언어\s*모델|죄송하지만|요약할\s*수\s*없")),
    ("line_break", re.compile(r"[\r\n]")),
]

PII_PATTERNS = [
    ("author_key", re.compile(r'"author"\s*:')),
    ("secret_key", re.compile(r"sb_secret_[A-Za-z0-9_-]{10,}")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone_kr", re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b")),
    ("social_handle", re.compile(r"(?:^|\s)@[A-Za-z0-9_]{3,}")),
]

JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.([A-Za-z0-9_-]+)\.[A-Za-z0-9_-]+")


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]


def _has_unbalanced_delimiters(text: str) -> bool:
    if text.count('"') % 2 != 0:
        return True
    for left, right in [("(", ")"), ("[", "]"), ("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』")]:
        if text.count(left) != text.count(right):
            return True
    return False


def _contains_service_role_jwt(raw_text: str) -> bool:
    for match in JWT_RE.finditer(raw_text):
        payload = match.group(1)
        try:
            padded = payload + "=" * (-len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(padded))
            if isinstance(claims, dict) and claims.get("role") == "service_role":
                return True
        except (ValueError, UnicodeError):
            continue
    return False


def verify_artifact_data(
    artifact: dict,
    catalog_products: list[dict],
    raw_text: str | None = None,
) -> tuple[list[str], dict]:
    """Return (errors, stats) for a loaded product_ai_summaries artifact."""
    errors: list[str] = []

    if not isinstance(artifact, dict):
        return ["Top-level JSON value must be an object"], {}

    actual_top_keys = set(artifact.keys())
    if actual_top_keys != TOP_LEVEL_KEYS:
        missing = sorted(TOP_LEVEL_KEYS - actual_top_keys)
        extra = sorted(actual_top_keys - TOP_LEVEL_KEYS)
        errors.append(f"Top-level keys mismatch: missing={missing}, extra={extra}")

    if artifact.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}, got {artifact.get('schema_version')!r}")

    generated_at = artifact.get("generated_at")
    if not isinstance(generated_at, str) or not generated_at.endswith("Z"):
        errors.append("generated_at must be an ISO-8601 UTC string ending with 'Z'")
    else:
        try:
            datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"generated_at is not valid ISO-8601: {generated_at!r}")

    model = artifact.get("model")
    if not isinstance(model, str) or not model.strip():
        errors.append("model must be a non-empty string")

    catalog_by_id = {str(p["id"]): p["name"] for p in catalog_products}
    expected_count = len(catalog_by_id)
    product_count = artifact.get("product_count")
    if type(product_count) is not int or product_count != expected_count:
        errors.append(f"product_count must equal catalog count ({expected_count}), got {product_count!r}")

    items = artifact.get("items")
    if not isinstance(items, dict):
        errors.append("items must be an object keyed by product_id")
        return errors, {}

    item_ids = set(items.keys())
    catalog_ids = set(catalog_by_id.keys())
    missing_ids = sorted(catalog_ids - item_ids)
    extra_ids = sorted(item_ids - catalog_ids)
    if missing_ids:
        errors.append(f"Missing catalog product_ids ({len(missing_ids)}): {missing_ids[:5]}")
    if extra_ids:
        errors.append(f"Unexpected extra product_ids ({len(extra_ids)}): {extra_ids[:5]}")

    ready_count = 0
    insufficient_count = 0
    lengths: list[int] = []
    sentence_counts: list[int] = []
    seen_summaries: dict[str, str] = {}

    for key, item in items.items():
        if not isinstance(item, dict):
            errors.append(f"Item {key} must be an object")
            continue

        actual_keys = set(item.keys())
        if actual_keys != ITEM_KEYS:
            errors.append(
                f"Item {key} keys mismatch: missing={sorted(ITEM_KEYS - actual_keys)}, extra={sorted(actual_keys - ITEM_KEYS)}"
            )

        if item.get("product_id") != key:
            errors.append(f"Item {key} product_id field mismatch: {item.get('product_id')!r}")

        expected_name = catalog_by_id.get(key)
        if expected_name is not None and item.get("product_name") != expected_name:
            errors.append(f"Item {key} product_name mismatch: {item.get('product_name')!r} != {expected_name!r}")

        review_count_used = item.get("review_count_used")
        if type(review_count_used) is not int or review_count_used < 0:
            errors.append(f"Item {key} review_count_used must be a non-negative integer")
            review_count_used = -1

        status = item.get("status")
        summary = item.get("summary")
        if status not in ALLOWED_STATUSES:
            errors.append(f"Item {key} invalid status: {status!r}")
            continue

        if status == "insufficient":
            insufficient_count += 1
            if summary is not None:
                errors.append(f"Item {key} has status='insufficient' but non-null summary")
            if review_count_used >= MIN_READY_REVIEWS:
                errors.append(
                    f"Item {key} has status='insufficient' with review_count_used={review_count_used} (>= {MIN_READY_REVIEWS})"
                )
            continue

        ready_count += 1
        if review_count_used < MIN_READY_REVIEWS:
            errors.append(
                f"Item {key} has status='ready' with review_count_used={review_count_used} (< {MIN_READY_REVIEWS})"
            )

        if not isinstance(summary, str) or not summary.strip():
            errors.append(f"Item {key} has status='ready' but empty/non-string summary")
            continue

        if summary != summary.strip():
            errors.append(f"Item {key} summary has leading or trailing whitespace")

        length = len(summary)
        lengths.append(length)
        if not (MIN_HARD_LENGTH <= length <= MAX_HARD_LENGTH):
            errors.append(
                f"Item {key} summary length {length} outside hard bounds [{MIN_HARD_LENGTH}, {MAX_HARD_LENGTH}]"
            )

        sentences = split_sentences(summary)
        sentence_counts.append(len(sentences))
        if not (1 <= len(sentences) <= 3) or len(sentences) != 2:
            errors.append(f"Item {key} summary expected 2 sentences, got {len(sentences)}")

        if _has_unbalanced_delimiters(summary):
            errors.append(f"Item {key} summary has unbalanced quotes or brackets")

        for label, rx in FORBIDDEN_PATTERNS:
            if rx.search(summary):
                errors.append(f"Item {key} matched forbidden pattern '{label}'")

        if summary in seen_summaries:
            errors.append(f"Item {key} duplicates summary of {seen_summaries[summary]}")
        else:
            seen_summaries[summary] = key

    serialized = raw_text if raw_text is not None else json.dumps(artifact, ensure_ascii=False)
    pii_hits = 0
    for label, rx in PII_PATTERNS:
        if rx.search(serialized):
            pii_hits += 1
            errors.append(f"PII/secret pattern detected: {label}")
    if _contains_service_role_jwt(serialized):
        pii_hits += 1
        errors.append("PII/secret pattern detected: service_role_jwt")

    lengths_sorted = sorted(lengths)
    in_recommended = sum(1 for x in lengths_sorted if MIN_RECOMMENDED_LENGTH <= x <= MAX_RECOMMENDED_LENGTH)
    stats = {
        "catalog_count": expected_count,
        "item_count": len(items),
        "ready_count": ready_count,
        "insufficient_count": insufficient_count,
        "min_length": lengths_sorted[0] if lengths_sorted else 0,
        "median_length": lengths_sorted[len(lengths_sorted) // 2] if lengths_sorted else 0,
        "max_length": lengths_sorted[-1] if lengths_sorted else 0,
        "in_recommended_range": in_recommended,
        "sentence_count_set": sorted(set(sentence_counts)),
        "pii_hits": pii_hits,
    }
    return errors, stats


def verify_artifact_file(
    artifact_path: Path = DEFAULT_ARTIFACT,
    catalog_path: Path = DEFAULT_CATALOG,
) -> tuple[list[str], dict]:
    raw_bytes = artifact_path.read_bytes()
    errors: list[str] = []
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        errors.append("Artifact must be UTF-8 without BOM")
        raw_text = raw_bytes[3:].decode("utf-8")
    else:
        raw_text = raw_bytes.decode("utf-8")
    artifact = json.loads(raw_text)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    data_errors, stats = verify_artifact_data(artifact, catalog["products"], raw_text=raw_text)
    return errors + data_errors, stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    args = parser.parse_args()

    errors, stats = verify_artifact_file(args.artifact, args.catalog)
    print(
        f"Products: {stats.get('item_count', 0)}/{stats.get('catalog_count', 0)} "
        f"(ready={stats.get('ready_count', 0)}, insufficient={stats.get('insufficient_count', 0)})"
    )
    print(
        f"Length: min={stats.get('min_length', 0)}, median={stats.get('median_length', 0)}, "
        f"max={stats.get('max_length', 0)} | within 70..140: "
        f"{stats.get('in_recommended_range', 0)}/{stats.get('ready_count', 0)}"
    )
    print(f"Sentence counts: {stats.get('sentence_count_set', [])} | PII/secret hits: {stats.get('pii_hits', 0)}")
    if errors:
        print(f"FAILED ({len(errors)} errors):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("OK: product_ai_summaries.json passed all checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
