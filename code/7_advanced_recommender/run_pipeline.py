"""One command: catalog discovery -> review ingestion -> versioned profiles."""
import json
import sys
from scraper.crawler import parser, validate_args, run as crawl
from pipeline.build_profiles import run as profile
from shared import CACHE, format_error, format_error_line, utc_now, write_json

def main():
    p = parser()
    p.add_argument('--profiles-only', action='store_true')
    args = p.parse_args()
    validate_args(p, args)
    result = {'started_at': utc_now(), 'errors': []}
    if not args.profiles_only:
        try:
            result['crawl'] = crawl(args)
        except Exception as error:
            result['errors'].append(format_error(error, stage='crawl'))
    # Successfully stored pages remain usable even if other source requests failed.
    try:
        # A source query can return reviews owned by another known product.
        # Rebuild every affected profile rather than leaving related rows stale.
        result['profiles'] = profile(args.write, args.product if args.profiles_only else None)
    except Exception as error:
        result['profiles'] = {'updated': [], 'errors': [format_error(error, stage='profiles')]}
    result['finished_at'] = utc_now()
    write_json(CACHE / 'pipeline-report.json', result)
    all_errors = [*result['errors'], *result.get('crawl', {}).get('errors', []), *result['profiles']['errors']]
    errors = len(all_errors)
    incomplete = result.get('crawl', {}).get('incomplete_products', 0)
    summary = {'errors': errors, 'incomplete_products': incomplete, 'profiles_updated': len(result['profiles']['updated'])}
    if all_errors:
        summary['error_summary'] = all_errors[:10]
        for entry in all_errors[:10]:
            print(f'[error] {format_error_line(entry)}', file=sys.stderr, flush=True)
    print(json.dumps(summary, ensure_ascii=False))
    return bool(errors or incomplete)

if __name__ == '__main__':
    raise SystemExit(main())
