#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Strict HaGeZi PRO mini -> mihomo MRS build. Standard library only."""
import argparse
import datetime
import gzip
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
UA = 'Mozilla/5.0 (adblock-mrs; auditable rule conversion)'
UPSTREAM = 'hagezi/dns-blocklists'
SOURCE_PATH = 'wildcard/pro.mini-onlydomains.txt'
HEX40 = re.compile(r'[0-9a-f]{40}')
HEX64 = re.compile(r'[0-9a-f]{64}')
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
FILES = {'hagezi-pro-mini.mrs', 'hagezi-pro-mini.txt', 'source.txt', 'metadata.json', 'LICENSE', 'NOTICE', 'README.md', 'SHA256SUMS'}

class Failure(Exception):
    pass

def require(condition, message):
    if not condition:
        raise Failure(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def canonical(domains):
    return ''.join('+.' + d + '\n' for d in sorted(domains)).encode('ascii')

def domain_ok(domain):
    if not domain.isascii() or len(domain) > 253 or '.' not in domain:
        return False
    parts = domain.split('.')
    if not all(LABEL.fullmatch(p) for p in parts) or not re.search('[a-z]', parts[-1]):
        return False
    try:
        ipaddress.ip_address(domain)
        return False
    except ValueError:
        return True

def parse_source(data):
    require(0 < len(data) <= 20_000_000, 'source empty or oversized')
    text = data.decode('utf-8', errors='strict')
    domains, counts, versions = set(), [], []
    for line in text.splitlines():
        if not line:
            continue
        require(line == line.strip(), 'unexpected whitespace')
        if line.startswith('#'):
            if line.startswith('# Number of entries: '):
                value = line.removeprefix('# Number of entries: ')
                require(value.isascii() and value.isdecimal(), 'invalid declared count')
                counts.append(int(value))
            if line.startswith('# Version: '):
                value = line.removeprefix('# Version: ')
                require(re.fullmatch(r'[0-9.]{1,50}', value), 'invalid version marker')
                versions.append(value)
            continue
        require(domain_ok(line), 'invalid domain syntax (no rule is silently skipped)')
        require(line not in domains, 'duplicate domain')
        domains.add(line)
    require(len(counts) == 1 and counts[0] == len(domains) and counts[0] > 0, 'declared count mismatch or empty list')
    require(len(versions) == 1, 'missing/ambiguous upstream version')
    return domains, versions[0]

def parse_roundtrip(data):
    # Independent shape check: neither exact domains nor suffix-only .domain are accepted.
    lines = data.decode('ascii', errors='strict').splitlines()
    require(lines and all(x.startswith('+.') and domain_ok(x[2:]) for x in lines), 'roundtrip lost +.domain semantics')
    require(len(lines) == len(set(lines)), 'roundtrip has duplicates')
    return set(lines)

def fetch(url, limit=30_000_000):
    require(url.startswith('https://'), 'HTTPS required')
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/vnd.github+json' if url.startswith('https://api.github.com/') else '*/*'})
    with urllib.request.urlopen(req, timeout=90) as response:
        require(response.status == 200 and response.url.startswith('https://'), 'invalid HTTP response')
        data = response.read(limit + 1)
    require(len(data) <= limit, 'download size limit exceeded')
    return data

def raw(commit, path, repository=UPSTREAM):
    require(HEX40.fullmatch(commit), 'not an immutable commit')
    return 'https://raw.githubusercontent.com/' + repository + '/' + commit + '/' + path

def delta_info(before, after):
    added, removed = sorted(after - before), sorted(before - after)
    payload = json.dumps({'added': added, 'removed': removed}, separators=(',', ':'), sort_keys=True).encode()
    return {'added': len(added), 'removed': len(removed), 'net': len(after) - len(before), 'delta_sha256': sha(payload), 'added_sample': added[:20], 'removed_sample': removed[:20]}

def check_size(before, after, policy, source_sha, upstream_commit, inputs, event):
    require(policy['absolute_min'] <= len(after) <= policy['absolute_max'], 'absolute count limits failed; change reviewed policy in source (manual dispatch cannot bypass)')
    diff = delta_info(before, after)
    count_ratio = abs(len(after) - len(before)) / len(before)
    churn_ratio = (diff['added'] + diff['removed']) / len(before)
    flagged = count_ratio > policy['max_count_change_ratio'] or churn_ratio > policy['max_churn_ratio']
    approval = None
    if flagged:
        review = {'upstream_commit': upstream_commit, 'source_sha256': source_sha, 'count': len(after), **diff, 'count_change_ratio': count_ratio, 'churn_ratio': churn_ratio}
        print('LARGE_CHANGE_REVIEW=' + json.dumps(review, sort_keys=True))
        allowed = (event == 'workflow_dispatch' and inputs.get('upstream_commit') == upstream_commit
                   and inputs.get('reviewed_source_sha256') == source_sha
                   and inputs.get('reviewed_delta_sha256') == diff['delta_sha256']
                   and str(inputs.get('reviewed_count', '')) == str(len(after))
                   and 20 <= len(inputs.get('review_reason', '')) <= 500)
        require(allowed, 'large change stopped; follow README manual review flow, previous dist remains intact')
        approval = {k: inputs[k] for k in ['upstream_commit', 'reviewed_source_sha256', 'reviewed_delta_sha256', 'reviewed_count', 'review_reason']}
    return diff, {'count_change_ratio': count_ratio, 'churn_ratio': churn_ratio, 'large_change': flagged, 'manual_approval': approval}

def previous(repository):
    try:
        ref = json.loads(fetch('https://api.github.com/repos/' + repository + '/git/ref/heads/dist'))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            # Confirm repository exists, not a masked auth/network error.
            info = json.loads(fetch('https://api.github.com/repos/' + repository))
            require(info['full_name'].lower() == repository.lower() and not info['private'], 'unexpected repository')
            return None
        raise
    commit = ref['object']['sha']
    require(ref['object']['type'] == 'commit' and HEX40.fullmatch(commit), 'invalid dist reference')
    metadata = json.loads(fetch(raw(commit, 'metadata.json', repository)))
    source = fetch(raw(commit, 'source.txt', repository))
    require(sha(source) == metadata['files']['source.txt']['sha256'], 'previous source integrity failed')
    domains, _ = parse_source(source)
    require(len(domains) == metadata['rule_count'] and sha(canonical(domains)) == metadata['semantic_sha256'], 'previous metadata mismatch')
    return {'dist_commit': commit, 'metadata': metadata, 'domains': domains}

def converter(lock, work):
    arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine())
    require(platform.system() == 'Linux' and arch in lock['assets'], 'unsupported build host')
    asset = lock['assets'][arch]
    blob = fetch(asset['url'])
    require(sha(blob) == asset['sha256'], 'converter compressed SHA-256 failed; will NOT execute')
    with gzip.GzipFile(fileobj=__import__('io').BytesIO(blob)) as gz:
        binary = gz.read(100_000_001)
    require(0 < len(binary) <= 100_000_000 and binary.startswith(b'\x7fELF'), 'invalid converter binary')
    path = work / 'mihomo'
    path.write_bytes(binary)
    path.chmod(0o700)
    return path, {**asset, 'architecture': arch, 'binary_sha256': sha(binary), 'version': lock['version'], 'source_commit': lock['source_commit']}

def run_convert(binary, fmt, source, dest, work):
    # No inherited token/credential environment; no daemon/config/GUI is started.
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(work), 'LANG': 'C.UTF-8'}
    r = subprocess.run([str(binary), 'convert-ruleset', 'domain', fmt, str(source), str(dest)], env=env, cwd=work, capture_output=True, timeout=180)
    require(r.returncode == 0 and dest.is_file() and dest.stat().st_size > 0, 'converter failed')
    require(b'warn' not in r.stdout.lower() + r.stderr.lower(), 'converter warning: fail closed')

def output(changed):
    print('changed=' + str(changed).lower())
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write('changed=' + str(changed).lower() + '\n')

def build(out):
    policy = json.loads((ROOT / 'policy.json').read_text())
    lock = json.loads((ROOT / 'converter.lock.json').read_text())
    repository = os.environ.get('GITHUB_REPOSITORY', policy['repository'])
    require(repository == policy['repository'], 'unexpected publish repository')
    inputs = {key: os.environ.get('INPUT_' + key.upper(), '') for key in ['upstream_commit', 'reviewed_source_sha256', 'reviewed_delta_sha256', 'reviewed_count', 'review_reason']}
    event = os.environ.get('GITHUB_EVENT_NAME', 'local')
    requested = inputs['upstream_commit']
    require(not requested or event == 'workflow_dispatch', 'snapshot override only for manual dispatch')
    if requested:
        require(HEX40.fullmatch(requested), 'manual commit must be 40 lowercase hex')
        commit = requested
    else:
        commit = json.loads(fetch('https://api.github.com/repos/' + UPSTREAM + '/commits/main'))['sha']
    require(HEX40.fullmatch(commit), 'invalid upstream commit')
    source = fetch(raw(commit, SOURCE_PATH))
    source_sha = sha(source)
    domains, version = parse_source(source)
    license_data = fetch(raw(commit, 'LICENSE'), 200_000)
    require(sha(license_data) == policy['upstream_license_sha256'], 'upstream license changed; maintainer review required')
    prior = previous(repository)
    if prior:
        before = prior['domains']
    else:
        # A pinned, independently reviewed baseline also guards the first publication.
        baseline = fetch(raw(policy['bootstrap']['commit'], SOURCE_PATH))
        require(sha(baseline) == policy['bootstrap']['source_sha256'], 'bootstrap integrity failed')
        before, _ = parse_source(baseline)
        require(len(before) == policy['bootstrap']['count'], 'bootstrap count failed')
    diff, guard = check_size(before, domains, policy, source_sha, commit, inputs, event)
    text = canonical(domains)
    with tempfile.TemporaryDirectory(prefix='adblock-mrs-') as directory:
        work = Path(directory)
        binary, cv = converter(lock, work)
        src, mrs, back = work/'input.txt', work/'output.mrs', work/'roundtrip.txt'
        src.write_bytes(text)
        run_convert(binary, 'text', src, mrs, work)
        run_convert(binary, 'mrs', mrs, back, work)
        roundtrip_data = back.read_bytes()
        require(parse_roundtrip(roundtrip_data) == set(text.decode('ascii').splitlines()), 'FULL roundtrip set equality failed')
        require(0 < mrs.stat().st_size < 20_000_000, 'MRS size limit failed')
        mrs_data = mrs.read_bytes()
    summary = {'source_commit': commit, 'source_sha256': source_sha, 'rule_count': len(domains), 'semantic_sha256': sha(text), 'mrs_sha256': sha(mrs_data), 'full_roundtrip_equal': True, 'delta': diff, 'guard': guard}
    print(json.dumps(summary, sort_keys=True))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
            f.write('## Validated rule build\n```json\n' + json.dumps(summary, indent=2) + '\n```\n')
    if prior and prior['metadata']['semantic_sha256'] == sha(text) and prior['metadata']['files']['hagezi-pro-mini.mrs']['sha256'] == sha(mrs_data) and prior['metadata']['files']['LICENSE']['sha256'] == sha(license_data):
        output(False)
        return
    require(not out.exists(), 'output directory must be new')
    out.mkdir(parents=True)
    (out/'hagezi-pro-mini.mrs').write_bytes(mrs_data)
    (out/'hagezi-pro-mini.txt').write_bytes(text)
    (out/'source.txt').write_bytes(source)
    (out/'LICENSE').write_bytes(license_data)
    (out/'NOTICE').write_bytes((ROOT/'NOTICE').read_bytes())
    (out/'README.md').write_text('# HaGeZi PRO mini: derived mihomo MRS\n\nRules by HaGeZi and upstream contributors, not this repository author. GPL-3.0.\nThis is an unofficial format conversion; no blocking categories are added.\n\n- `hagezi-pro-mini.mrs`: domain/MRS subscription\n- `hagezi-pro-mini.txt`: complete `+.domain` conversion source\n- `source.txt`: unmodified original wildcard source including attribution headers\n- `metadata.json`: immutable upstream/build commits, hashes, counts and delta summary\n- `SHA256SUMS`, `LICENSE`, `NOTICE`: integrity and attribution\n\nBuild scripts and review instructions: https://github.com/' + repository + '\n')
    metadata = {'schema_version': 1, 'repository': repository, 'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'code_commit': os.environ.get('GITHUB_SHA', subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()), 'workflow_run': os.environ.get('GITHUB_SERVER_URL','https://github.com')+'/'+repository+'/actions/runs/'+os.environ.get('GITHUB_RUN_ID','local'), 'upstream': {'repository': UPSTREAM, 'commit': commit, 'path': SOURCE_PATH, 'url': raw(commit, SOURCE_PATH), 'version': version, 'source_sha256': source_sha}, 'converter': cv, 'rule_count': len(domains), 'semantic_sha256': sha(text), 'roundtrip': {'complete_set_equal': True, 'count': len(domains), 'sha256': sha(roundtrip_data)}, 'previous_dist_commit': prior['dist_commit'] if prior else None, 'baseline': 'previous published source' if prior else policy['bootstrap'], 'delta': diff, 'guard': guard, 'files': {p.name: {'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size} for p in sorted(out.iterdir())}}
    (out/'metadata.json').write_text(json.dumps(metadata, indent=2, sort_keys=True)+'\n')
    (out/'SHA256SUMS').write_text(''.join(sha(p.read_bytes())+'  '+p.name+'\n' for p in sorted(out.iterdir())))
    require({p.name for p in out.iterdir()} == FILES, 'unexpected output files')
    output(True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT/'dist-output')
    args = parser.parse_args()
    try:
        build(args.output.resolve())
    except (Failure, ValueError, KeyError, UnicodeError, OSError, subprocess.SubprocessError) as error:
        print('STOP: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        raise SystemExit(1)
