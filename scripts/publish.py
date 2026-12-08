#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Publish only verified data; this job never executes converter/upstream code."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {'hagezi-pro-mini.mrs', 'hagezi-pro-mini.txt', 'source.txt', 'metadata.json', 'LICENSE', 'NOTICE', 'README.md', 'SHA256SUMS'}
HEX = re.compile('[0-9a-f]{40}')

def require(value, message):
    if not value:
        raise RuntimeError(message)

def run(args, cwd, env=None):
    return subprocess.check_output(args, cwd=cwd, text=True, env=env, stderr=subprocess.PIPE).strip()

def main():
    artifact = Path(sys.argv[1]).resolve()
    require(artifact.is_dir() and {p.name for p in artifact.iterdir()} == ALLOWED, 'artifact allowlist failed')
    require(all(p.is_file() and not p.is_symlink() and 0 < p.stat().st_size < 20_000_000 for p in artifact.iterdir()), 'invalid artifact object')
    sums = {}
    for line in (artifact/'SHA256SUMS').read_text().splitlines():
        require(re.fullmatch(r'[0-9a-f]{64}  [a-zA-Z0-9._-]+', line), 'invalid SHA256SUMS syntax')
        digest, name = line.split('  ')
        require(name not in sums, 'duplicate checksum')
        sums[name] = digest
    require(set(sums) == ALLOWED - {'SHA256SUMS'}, 'checksum coverage failed')
    for name, digest in sums.items():
        require(hashlib.sha256((artifact/name).read_bytes()).hexdigest() == digest, 'artifact checksum failed')
    metadata = json.loads((artifact/'metadata.json').read_text())
    policy = json.loads((ROOT/'policy.json').read_text())
    repository = os.environ['GITHUB_REPOSITORY']
    require(repository == policy['repository'] == metadata['repository'], 'repository mismatch')
    require(metadata['code_commit'] == os.environ['GITHUB_SHA'], 'build/publish code mismatch')
    require(metadata['roundtrip']['complete_set_equal'] is True and metadata['roundtrip']['count'] == metadata['rule_count'], 'roundtrip missing')
    require(policy['absolute_min'] <= metadata['rule_count'] <= policy['absolute_max'], 'count rejected')
    require(HEX.fullmatch(metadata['upstream']['commit']), 'invalid upstream commit')
    prior = metadata['previous_dist_commit']
    require(prior is None or HEX.fullmatch(prior), 'invalid previous dist commit')
    require(metadata['files']['LICENSE']['sha256'] == policy['upstream_license_sha256'], 'license mismatch')
    for name, info in metadata['files'].items():
        require(name in sums and sums[name] == info['sha256'] and (artifact/name).stat().st_size == info['bytes'], 'manifest integrity failed')
    require(set(metadata['files']) == ALLOWED - {'metadata.json', 'SHA256SUMS'}, 'manifest coverage failed')
    url = 'https://github.com/' + repository + '.git'
    with tempfile.TemporaryDirectory(prefix='publish-dist-') as tmp:
        cwd = Path(tmp)
        run(['git','init','-q'], cwd)
        run(['git','remote','add','origin',url], cwd)
        actual = run(['git','ls-remote','--heads','origin','refs/heads/dist'], cwd)
        if prior:
            require(actual.split()[0] == prior if actual else False, 'dist moved since build; abort, rerun from latest')
            run(['git','fetch','--no-tags','--depth=1','origin','refs/heads/dist'], cwd)
            require(run(['git','rev-parse','FETCH_HEAD'],cwd) == prior, 'dist moved during fetch')
            run(['git','checkout','-q','-B','dist','FETCH_HEAD'],cwd)
            known = set(run(['git','ls-files'],cwd).splitlines())
            require(known == ALLOWED, 'unknown existing dist files; do not overwrite')
        else:
            require(not actual, 'dist already exists; abort rather than overwrite')
            run(['git','checkout','-q','--orphan','dist'],cwd)
        for name in sorted(ALLOWED):
            shutil.copyfile(artifact/name,cwd/name)
        run(['git','config','user.name','github-actions[bot]'],cwd)
        run(['git','config','user.email','41898282+github-actions[bot]@users.noreply.github.com'],cwd)
        run(['git','add','--',*sorted(ALLOWED)],cwd)
        if subprocess.run(['git','diff','--cached','--quiet'],cwd=cwd).returncode == 0:
            print('No data changes; no commit/push')
            return
        run(['git','commit','-q','-m','rules: HaGeZi PRO mini '+metadata['upstream']['commit'][:12]],cwd)
        # Ephemeral, scoped HTTPS credential; never stored in .git/config or command arguments.
        env = os.environ.copy()
        credential = base64.b64encode(('x-access-token:'+env.pop('PUBLISH_TOKEN')).encode()).decode()
        env.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',GIT_CONFIG_VALUE_0='AUTHORIZATION: basic '+credential,GIT_TERMINAL_PROMPT='0')
        # Non-force push: concurrent changes cannot be overwritten.
        run(['git','push','origin','HEAD:refs/heads/dist'],cwd,env)
        commit = run(['git','rev-parse','HEAD'],cwd)
        print('Published dist commit: '+commit)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
                f.write('Published [`'+commit+'`](https://github.com/'+repository+'/commit/'+commit+').\n')

if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Do not dump subprocess environment or stderr that could contain credentials.
        print('Publish stopped: '+type(error).__name__+': '+(str(error) if not isinstance(error,subprocess.SubprocessError) else 'git command failed'),file=sys.stderr)
        raise SystemExit(1)
