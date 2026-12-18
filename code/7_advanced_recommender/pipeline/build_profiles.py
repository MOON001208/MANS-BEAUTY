"""Build versioned profiles from all stored reviews, without Gemini or paid APIs."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import (
    CACHE,
    database,
    format_error,
    format_error_line,
    read_all,
    run_with_retry,
    utc_now,
    write_json,
)
from pipeline.profiles import build_profile, input_hash, VERSION

# Exact columns read by build_profile, input_hash, and classify_product.
PRODUCT_COLUMNS = 'id,name,category,product_type,ingredients_raw,source_options,profile_metadata'
PRODUCT_PAGE_SIZE = 20

def run(write=False, product_ids=None):
    db = database()
    report = {'started_at': utc_now(), 'provider': VERSION, 'dry_run': not write, 'updated': [], 'unchanged': [], 'errors': []}
    try:
        # Fail before writing anything if the migration has not been applied.
        if write:
            run_with_retry(lambda: db.table('products').select('id,profile_metadata,source_options').limit(1).execute())
        selected_ids = list(dict.fromkeys(product_ids)) if product_ids else None
        product_filters = {'id': selected_ids[0]} if selected_ids and len(selected_ids) == 1 else None
        products = [
            p for p in read_all(db, 'products', PRODUCT_COLUMNS, product_filters, page_size=PRODUCT_PAGE_SIZE)
            if not selected_ids or p['id'] in selected_ids
        ]
    except Exception as error:
        report['errors'].append(format_error(error, stage='profiles'))
        report['finished_at'] = utc_now()
        write_json(CACHE / 'profile-report.json', report)
        raise

    for product in products:
        pid = product['id']
        try:
            reviews = list(read_all(db, 'reviews', 'id,content,rating,skin_type,option_name', {'product_id': pid}))
            fingerprint = input_hash(product, reviews)
            if (product.get('profile_metadata') or {}).get('input_hash') == fingerprint:
                report['unchanged'].append(pid)
                continue
            profile = build_profile(product, reviews)
            profile['profile_metadata']['analyzed_at'] = utc_now()
            if write:
                response = run_with_retry(lambda: db.table('products').update(profile).eq('id', pid).execute())
                if not response.data:
                    raise RuntimeError('프로필 갱신 결과 0행')
            write_json(CACHE / 'profiles' / f'{pid}.json', profile)
            report['updated'].append({'id': pid, 'reviews': len(reviews), 'evidence': profile['profile_metadata']['evidence_counts']})
        except Exception as error:
            report['errors'].append(format_error(error, id=pid))
        finally:
            report['finished_at'] = utc_now()
            write_json(CACHE / 'profile-report.json', report)
    if not products:
        report['finished_at'] = utc_now()
        write_json(CACHE / 'profile-report.json', report)
    return report

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--product', action='append')
    args = parser.parse_args()
    try:
        result = run(args.write, args.product)
    except Exception as error:
        entry = format_error(error, stage='profiles')
        print(f'[error] {format_error_line(entry)}', file=sys.stderr, flush=True)
        print(json.dumps({'updated': 0, 'unchanged': 0, 'errors': 1, 'error_summary': [entry]}, ensure_ascii=False))
        raise SystemExit(1)
    summary = {k: len(result[k]) for k in ['updated', 'unchanged', 'errors']}
    if result['errors']:
        summary['error_summary'] = result['errors'][:10]
        for entry in result['errors'][:10]:
            print(f'[error] {format_error_line(entry)}', file=sys.stderr, flush=True)
    print(json.dumps(summary, ensure_ascii=False))
    raise SystemExit(1 if result['errors'] else 0)
