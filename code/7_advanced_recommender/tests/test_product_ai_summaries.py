"""Regression tests for public product_ai_summaries.json and its validator."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.verify_product_ai_summaries import (
    DEFAULT_ARTIFACT,
    DEFAULT_CATALOG,
    ITEM_KEYS,
    SCHEMA_VERSION,
    TOP_LEVEL_KEYS,
    verify_artifact_data,
    verify_artifact_file,
)


def _sample_catalog() -> list[dict]:
    return [
        {"id": "P1", "name": "테스트 파운데이션 1"},
        {"id": "P2", "name": "테스트 팩트 2"},
    ]


def _sample_artifact() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": "2026-12-03T06:00:00Z",
        "model": "Gemini 4",
        "product_count": 2,
        "items": {
            "P1": {
                "product_id": "P1",
                "product_name": "테스트 파운데이션 1",
                "summary": "부드럽게 발리고 자연스럽게 피부톤을 정돈해 데일리로 쓰기 편하다는 후기가 많습니다. 다만 짙은 잡티 커버력은 약한 편이라 컨실러와 함께 쓰는 의견이 있습니다.",
                "review_count_used": 42,
                "status": "ready",
            },
            "P2": {
                "product_id": "P2",
                "product_name": "테스트 팩트 2",
                "summary": None,
                "review_count_used": 0,
                "status": "insufficient",
            },
        },
    }


class ProductAiSummariesTests(unittest.TestCase):
    def test_public_artifact_passes_all_gates(self):
        errors, stats = verify_artifact_file(DEFAULT_ARTIFACT, DEFAULT_CATALOG)
        self.assertEqual(errors, [], f"Validation errors: {errors}")
        self.assertEqual(stats["catalog_count"], 87)
        self.assertEqual(stats["item_count"], 87)
        self.assertEqual(stats["ready_count"] + stats["insufficient_count"], 87)
        self.assertEqual(stats["sentence_count_set"], [2])
        self.assertEqual(stats["in_recommended_range"], stats["ready_count"])
        self.assertEqual(stats["pii_hits"], 0)

        data = json.loads(DEFAULT_ARTIFACT.read_text(encoding="utf-8"))
        self.assertEqual(set(data.keys()), TOP_LEVEL_KEYS)
        for item in data["items"].values():
            self.assertEqual(set(item.keys()), ITEM_KEYS)

    def test_missing_or_extra_product_id_fails(self):
        artifact = _sample_artifact()
        del artifact["items"]["P2"]
        errors, _ = verify_artifact_data(artifact, _sample_catalog())
        self.assertTrue(any("Missing catalog product_ids" in e for e in errors))

        artifact2 = _sample_artifact()
        artifact2["items"]["P3"] = deepcopy(artifact2["items"]["P2"])
        artifact2["items"]["P3"]["product_id"] = "P3"
        errors2, _ = verify_artifact_data(artifact2, _sample_catalog())
        self.assertTrue(any("Unexpected extra product_ids" in e for e in errors2))

    def test_extra_debug_keys_and_status_mismatch_fail(self):
        artifact = _sample_artifact()
        artifact["items"]["P1"]["debug_prompt"] = "leak"
        errors, _ = verify_artifact_data(artifact, _sample_catalog())
        self.assertTrue(any("keys mismatch" in e for e in errors))

        artifact2 = _sample_artifact()
        artifact2["items"]["P2"]["summary"] = "충분하지 않은데 작성된 문장입니다. 두 번째 문장입니다."
        errors2, _ = verify_artifact_data(artifact2, _sample_catalog())
        self.assertTrue(any("non-null summary" in e for e in errors2))

        artifact3 = _sample_artifact()
        artifact3["items"]["P1"]["review_count_used"] = 2
        errors3, _ = verify_artifact_data(artifact3, _sample_catalog())
        self.assertTrue(any("status='ready'" in e for e in errors3))

    def test_forbidden_patterns_length_and_unclosed_quotes_fail(self):
        cases = [
            "확인한 표본에는 부드럽게 발리고 자연스럽다는 의견이 많습니다. 다만 커버력이 다소 아쉽다는 후기가 있습니다.",
            '부드럽게 "발리고 자연스럽게 피부톤을 정돈해 데일리로 쓰기 편하다는 후기가 많습니다. 다만 커버력이 다소 아쉽습니다.',
            "너무 짧습니다. 짧아요.",
            "첫 문장입니다. 둘째 문장입니다. 셋째 문장까지 길게 작성해서 세 문장 초과 규칙에 걸리게 만든 테스트입니다.",
        ]
        for bad_summary in cases:
            with self.subTest(bad_summary=bad_summary):
                artifact = _sample_artifact()
                artifact["items"]["P1"]["summary"] = bad_summary
                errors, _ = verify_artifact_data(artifact, _sample_catalog())
                self.assertTrue(errors, f"Expected validation error for: {bad_summary}")

    def test_pii_and_secret_leakage_and_bom_fail(self):
        for leak in [
            "부드럽게 발리고 문의는 user@example.com 으로 달라는 후기가 많습니다. 다만 커버력은 자연스러운 편이라 덧바르는 편이 좋습니다.",
            "부드럽게 발리고 연락처 010-1234-5678 남긴 후기가 많습니다. 다만 커버력은 자연스러운 편이라 덧바르는 편이 좋습니다.",
            "부드럽게 발리고 키 sb_secret_1234567890abcdef 가 노출된 문장입니다. 다만 커버력은 자연스러운 편이라 덧바르는 편이 좋습니다.",
        ]:
            with self.subTest(leak=leak):
                artifact = _sample_artifact()
                artifact["items"]["P1"]["summary"] = leak
                errors, _ = verify_artifact_data(artifact, _sample_catalog())
                self.assertTrue(any("PII/secret pattern" in e for e in errors))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cat_path = tmp_dir / "catalog.json"
            art_path = tmp_dir / "summaries.json"
            cat_path.write_text(json.dumps({"products": _sample_catalog()}, ensure_ascii=False), encoding="utf-8")
            art_path.write_bytes(b"\xef\xbb\xbf" + json.dumps(_sample_artifact(), ensure_ascii=False).encode("utf-8"))
            errors, _ = verify_artifact_file(art_path, cat_path)
            self.assertTrue(any("without BOM" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
