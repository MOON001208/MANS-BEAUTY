import base64
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from postgrest.exceptions import APIError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_pipeline
from pipeline import build_profiles
from pipeline.profiles import build_profile, input_hash
import shared


class FakeTableQuery:
    def __init__(self, table, state):
        self.table = table
        self.state = state
        self.columns = '*'
        self.filters = {}
        self.gt_id = None
        self.row_limit = None
        self.update_payload = None

    def select(self, columns='*'):
        self.columns = columns
        return self

    def order(self, column):
        return self

    def limit(self, count):
        self.row_limit = count
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def gt(self, key, value):
        self.gt_id = value
        return self

    def update(self, payload):
        self.update_payload = payload
        return self

    def execute(self):
        return self.state.handle(self)


class FakeDB:
    def __init__(self, products=None, reviews=None, scripted_errors=None):
        self.products = list(products or [])
        self.reviews = list(reviews or [])
        self.scripted_errors = list(scripted_errors or [])
        self.calls = []
        self.updates = []

    def table(self, name):
        return FakeTableQuery(name, self)

    def handle(self, query):
        action = 'update' if query.update_payload is not None else 'select'
        self.calls.append({
            'table': query.table,
            'action': action,
            'columns': query.columns,
            'filters': dict(query.filters),
            'gt_id': query.gt_id,
            'limit': query.row_limit,
        })
        if self.scripted_errors:
            err = self.scripted_errors.pop(0)
            if err is not None:
                raise err

        if action == 'update':
            pid = query.filters.get('id')
            self.updates.append((pid, query.update_payload))
            return SimpleNamespace(data=[{'id': pid}])

        source = self.products if query.table == 'products' else self.reviews
        rows = sorted(source, key=lambda r: r['id'])
        for key, value in query.filters.items():
            rows = [r for r in rows if r.get(key) == value]
        if query.gt_id is not None:
            rows = [r for r in rows if r['id'] > query.gt_id]
        if query.row_limit is not None:
            rows = rows[:query.row_limit]
        if query.columns != '*':
            wanted = [c.strip() for c in query.columns.split(',') if c.strip()]
            rows = [{k: r.get(k) for k in wanted} for r in rows]
        return SimpleNamespace(data=rows)


class ErrorSanitizationTests(unittest.TestCase):
    def test_api_error_code_and_detail_sanitized_without_leaking_secrets(self):
        payload = base64.urlsafe_b64encode(json.dumps({'role': 'service_role'}).encode()).decode().rstrip('=')
        jwt_token = f'eyJhbGciOiJIUzI1NiJ9.{payload}.sig12345'
        secret_key = 'sb_secret_live_example_1234567890'
        env_url = 'https://secretprojectref.supabase.co'
        error = APIError({
            'code': '401',
            'message': (
                f'Auth failed for {env_url}/rest/v1/products?apikey={secret_key}&select=id '
                f'postgres://admin:topsecretpass@db.secretprojectref.supabase.co:5432/postgres'
            ),
            'details': (
                f'Authorization: Bearer my_bearer_secret_xyz jwt={jwt_token} '
                'contact user.name@example.com or 010-1234-5678'
            ),
            'hint': None,
        })

        with patch.dict(os.environ, {'SUPABASE_SECRET_KEY': secret_key, 'SUPABASE_URL': env_url}):
            entry = shared.format_error(error, stage='profiles')

        self.assertEqual(entry['stage'], 'profiles')
        self.assertEqual(entry['error'], 'APIError')
        self.assertEqual(entry['code'], '401')
        self.assertEqual(entry['status_code'], 401)
        serialized = json.dumps(entry, ensure_ascii=False)
        for forbidden in (
            secret_key,
            'sb_secret_',
            jwt_token,
            'my_bearer_secret_xyz',
            'topsecretpass',
            'secretprojectref.supabase.co',
            'user.name@example.com',
            '010-1234-5678',
        ):
            self.assertNotIn(forbidden, serialized)

    def test_html_gateway_api_error_extracts_status_code_and_concise_detail(self):
        error = APIError({
            'code': 502,
            'message': 'JSON could not be generated',
            'hint': 'Refer to full message for details',
            'details': "b'<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head><body>nginx</body></html>'",
        })
        entry = shared.format_error(error, stage='profiles')
        self.assertEqual(entry['error'], 'APIError')
        self.assertEqual(entry['status_code'], 502)
        self.assertEqual(entry['code'], '502')
        self.assertIn('502 Bad Gateway', entry['detail'])
        self.assertNotIn('<html>', entry['detail'])
        self.assertNotIn('Refer to full message', entry['detail'])

    def test_pipeline_report_and_stdout_record_sanitized_api_error(self):
        secret_key = 'sb_secret_pipeline_test_9876543210'
        error = APIError({
            'code': '57014',
            'message': f'canceling statement due to statement timeout key={secret_key}',
            'details': None,
            'hint': None,
        })
        stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
        with TemporaryDirectory() as folder, \
                patch.object(run_pipeline, 'CACHE', Path(folder)), \
                patch.object(sys, 'argv', ['run_pipeline', '--profiles-only', '--write']), \
                patch.object(run_pipeline, 'profile', side_effect=error), \
                redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            failed = run_pipeline.main()
            report = json.loads((Path(folder) / 'pipeline-report.json').read_text(encoding='utf-8'))

        self.assertTrue(failed)
        profile_errors = report['profiles']['errors']
        self.assertEqual(len(profile_errors), 1)
        self.assertEqual(profile_errors[0]['stage'], 'profiles')
        self.assertEqual(profile_errors[0]['error'], 'APIError')
        self.assertEqual(profile_errors[0]['code'], '57014')
        self.assertIn('statement timeout', profile_errors[0]['detail'])
        self.assertNotIn(secret_key, json.dumps(report, ensure_ascii=False))

        stdout_json = json.loads(stdout_buf.getvalue().strip())
        self.assertEqual(stdout_json['errors'], 1)
        self.assertEqual(stdout_json['incomplete_products'], 0)
        self.assertEqual(stdout_json['profiles_updated'], 0)
        self.assertEqual(stdout_json['error_summary'][0]['code'], '57014')
        self.assertNotIn(secret_key, stdout_buf.getvalue())
        self.assertIn('code=57014', stderr_buf.getvalue())
        self.assertNotIn(secret_key, stderr_buf.getvalue())


class RetryBehaviorTests(unittest.TestCase):
    def test_transient_57014_retries_and_succeeds_with_exponential_backoff(self):
        timeout_err = APIError({'code': '57014', 'message': 'canceling statement due to statement timeout'})
        db = FakeDB(
            products=[{'id': 'A0001', 'name': '테스트 쿠션'}],
            scripted_errors=[timeout_err, timeout_err, None],
        )
        sleeps = []
        with patch.object(shared.time, 'sleep', side_effect=sleeps.append), redirect_stderr(io.StringIO()):
            rows = list(shared.read_all(db, 'products', page_size=20))
        self.assertEqual([r['id'] for r in rows], ['A0001'])
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_transient_5xx_and_network_errors_retry_then_succeed(self):
        cases = [
            APIError({'code': 502, 'message': 'JSON could not be generated', 'details': "b'<html>502 Bad Gateway</html>'"}),
            APIError({'code': '503', 'message': 'Service Unavailable'}),
            APIError({'code': '504', 'message': 'Gateway Timeout'}),
            APIError({'code': '429', 'message': 'Too Many Requests'}),
            APIError({'code': '408', 'message': 'Request Timeout'}),
            httpx.ReadTimeout('timed out'),
            httpx.ConnectError('connection failed'),
            httpx.RemoteProtocolError('peer closed connection'),
            TimeoutError('socket timed out'),
        ]
        for err in cases:
            with self.subTest(error=repr(err)):
                attempts = {'n': 0}
                sleeps = []

                def op():
                    attempts['n'] += 1
                    if attempts['n'] == 1:
                        raise err
                    return 'ok'

                with redirect_stderr(io.StringIO()):
                    result = shared.run_with_retry(op, attempts=3, base_delay=0.5, sleep=sleeps.append)
                self.assertEqual(result, 'ok')
                self.assertEqual(attempts['n'], 2)
                self.assertEqual(sleeps, [0.5])

    def test_transient_error_exhausting_retries_writes_sanitized_profile_report(self):
        timeout_err = APIError({'code': '57014', 'message': 'canceling statement due to statement timeout'})
        db = FakeDB(scripted_errors=[timeout_err, timeout_err, timeout_err])
        sleeps = []
        with TemporaryDirectory() as folder, \
                patch.object(build_profiles, 'CACHE', Path(folder)), \
                patch.object(build_profiles, 'database', return_value=db), \
                patch.object(shared.time, 'sleep', side_effect=sleeps.append), \
                redirect_stderr(io.StringIO()):
            with self.assertRaises(APIError):
                build_profiles.run(write=False)
            report = json.loads((Path(folder) / 'profile-report.json').read_text(encoding='utf-8'))

        self.assertEqual(len(db.calls), 3)
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertEqual(report['errors'], [{
            'stage': 'profiles',
            'error': 'APIError',
            'code': '57014',
            'detail': 'canceling statement due to statement timeout',
        }])

    def test_permanent_auth_and_schema_errors_fail_immediately_without_retry(self):
        req = httpx.Request('GET', 'https://example.invalid/rest/v1/products')
        cases = [
            APIError({'code': 401, 'message': 'Invalid API key'}),
            APIError({'code': '401', 'message': 'Unauthorized'}),
            APIError({'code': 403, 'message': 'Forbidden'}),
            APIError({'code': '403', 'message': 'Forbidden'}),
            APIError({'code': '42501', 'message': 'permission denied for table products'}),
            APIError({'code': '42703', 'message': 'column products.missing does not exist'}),
            APIError({'code': 'PGRST204', 'message': "Could not find the 'missing' column"}),
            APIError({'code': 'PGRST301', 'message': 'JWT expired'}),
            APIError({'message': 'Invalid API key'}),
            httpx.HTTPStatusError('401', request=req, response=httpx.Response(401, request=req)),
            httpx.HTTPStatusError('403', request=req, response=httpx.Response(403, request=req)),
        ]
        for err in cases:
            with self.subTest(error=repr(err)):
                attempts = {'n': 0}
                sleeps = []

                def op():
                    attempts['n'] += 1
                    raise err

                with self.assertRaises(type(err)):
                    shared.run_with_retry(op, attempts=3, sleep=sleeps.append)
                self.assertEqual(attempts['n'], 1)
                self.assertEqual(sleeps, [])

    def test_preflight_and_update_retry_on_transient_errors(self):
        timeout_err = APIError({'code': '57014', 'message': 'canceling statement due to statement timeout'})
        # Call sequence for 1 product needing update:
        # 1: preflight (fail 57014) -> 2: preflight (ok)
        # 3: products page 1 (ok, 1 row) -> 4: products page 2 (ok, empty)
        # 5: reviews page 1 (ok, empty)
        # 6: update (fail 57014) -> 7: update (ok)
        db = FakeDB(
            products=[{'id': 'A0001', 'name': '테스트 쿠션', 'category': '쿠션/파운데이션'}],
            reviews=[],
            scripted_errors=[timeout_err, None, None, None, None, timeout_err, None],
        )
        sleeps = []
        with TemporaryDirectory() as folder, \
                patch.object(build_profiles, 'CACHE', Path(folder)), \
                patch.object(build_profiles, 'database', return_value=db), \
                patch.object(shared.time, 'sleep', side_effect=sleeps.append), \
                redirect_stderr(io.StringIO()):
            report = build_profiles.run(write=True)

        self.assertEqual(report['errors'], [])
        self.assertEqual([u['id'] for u in report['updated']], ['A0001'])
        self.assertEqual(len(db.updates), 1)
        self.assertEqual(sleeps, [1.0, 1.0])

    def test_per_product_review_error_records_sanitized_detail_and_continues(self):
        timeout_err = APIError({'code': '57014', 'message': 'canceling statement due to statement timeout'})
        p1 = {'id': 'A0001', 'name': '테스트 쿠션 1', 'category': '쿠션/파운데이션'}
        p2 = {'id': 'A0002', 'name': '테스트 쿠션 2', 'category': '쿠션/파운데이션'}
        p2['profile_metadata'] = {'input_hash': input_hash(p2, [])}
        # 1: products page 1 (2 rows), 2: products page 2 (empty),
        # 3..5: reviews for A0001 fail 3x with 57014,
        # 6: reviews for A0002 succeed (empty)
        db = FakeDB(
            products=[p1, p2],
            reviews=[],
            scripted_errors=[None, None, timeout_err, timeout_err, timeout_err, None],
        )
        sleeps = []
        with TemporaryDirectory() as folder, \
                patch.object(build_profiles, 'CACHE', Path(folder)), \
                patch.object(build_profiles, 'database', return_value=db), \
                patch.object(shared.time, 'sleep', side_effect=sleeps.append), \
                redirect_stderr(io.StringIO()):
            report = build_profiles.run(write=False)
            saved = json.loads((Path(folder) / 'profile-report.json').read_text(encoding='utf-8'))

        self.assertEqual(report['unchanged'], ['A0002'])
        self.assertEqual(report['errors'], [{
            'id': 'A0001',
            'error': 'APIError',
            'code': '57014',
            'detail': 'canceling statement due to statement timeout',
        }])
        self.assertEqual(saved['errors'], report['errors'])
        self.assertEqual(sleeps, [1.0, 2.0])


class ProductPaginationAndHashParityTests(unittest.TestCase):
    def test_small_page_products_read_returns_all_87_without_gaps(self):
        products = []
        for i in range(87):
            pid = f'A{i:012d}'
            product = {
                'id': pid,
                'name': f'남성 쿠션 {i}',
                'category': '쿠션/파운데이션',
                'product_type': 'cushion',
                'ingredients_raw': '정제수, 글리세린',
                'source_options': [{'name': '21호', 'sold_out': False}],
                'profile_metadata': None,
            }
            # Precompute matching input_hash so run() marks all 87 unchanged cleanly.
            product['profile_metadata'] = {'input_hash': input_hash(product, [])}
            products.append(product)

        db = FakeDB(products=products, reviews=[])
        with TemporaryDirectory() as folder, \
                patch.object(build_profiles, 'CACHE', Path(folder)), \
                patch.object(build_profiles, 'database', return_value=db):
            report = build_profiles.run(write=False)

        self.assertEqual(report['errors'], [])
        self.assertEqual(report['updated'], [])
        self.assertEqual(len(report['unchanged']), 87)
        self.assertEqual(report['unchanged'], [p['id'] for p in products])

        product_calls = [c for c in db.calls if c['table'] == 'products' and c['action'] == 'select']
        self.assertTrue(product_calls)
        self.assertTrue(all(c['limit'] == build_profiles.PRODUCT_PAGE_SIZE for c in product_calls))
        self.assertLessEqual(build_profiles.PRODUCT_PAGE_SIZE, 25)
        # 87 rows at page_size=20 -> 5 non-empty pages + 1 empty terminator = 6 queries.
        self.assertEqual(len(product_calls), 6)

    def test_selected_product_columns_preserve_exact_hash_and_profile_for_all_87_catalog_products(self):
        catalog_path = Path(__file__).resolve().parents[1] / 'web' / 'public' / 'catalog-fallback.json'
        catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
        products = catalog['products']
        self.assertEqual(len(products), 87)

        wanted = [c.strip() for c in build_profiles.PRODUCT_COLUMNS.split(',') if c.strip()]
        sample_reviews = [
            {'id': 'r1', 'content': '커버력이 좋아요. 지속력이 좋아요. 가벼워요.', 'rating': 5, 'skin_type': '지성', 'option_name': '23호'},
            {'id': 'r2', 'content': '모공을 잘 가려줘요. 커버력이 좋아요.', 'rating': 5, 'skin_type': '복합성', 'option_name': '23호'},
            {'id': 'r3', 'content': '커버력이 좋아요. 자연스러워요.', 'rating': 4, 'skin_type': '지성', 'option_name': '21호'},
        ]
        for full_product in products:
            projected = {k: full_product.get(k) for k in wanted}
            self.assertEqual(
                input_hash(projected, sample_reviews),
                input_hash(full_product, sample_reviews),
                full_product['id'],
            )
            self.assertEqual(
                build_profile(projected, sample_reviews),
                build_profile(full_product, sample_reviews),
                full_product['id'],
            )


if __name__ == '__main__':
    unittest.main()
