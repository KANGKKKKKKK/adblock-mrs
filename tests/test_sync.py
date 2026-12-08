# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('sync', Path(__file__).resolve().parents[1]/'scripts/sync.py')
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

def source(lines, count=None):
    if count is None:
        count = len(lines)
    return ('# Version: 2026.1\n# Number of entries: '+str(count)+'\n'+'\n'.join(lines)+'\n').encode()

class ParserTests(unittest.TestCase):
    def test_suffix_semantics(self):
        domains, _ = sync.parse_source(source(['example.com','foo.example.net']))
        self.assertEqual(sync.canonical(domains), b'+.example.com\n+.foo.example.net\n')
        self.assertEqual(sync.parse_roundtrip(sync.canonical(domains)), {'+.example.com','+.foo.example.net'})

    def test_reject_invalid_formats(self):
        for invalid in ['||example.com^','+.example.com','*.example.com','.example.com','@@||example.com^','example.com/path','http://example.com','127.0.0.1','1.2.3.4','localhost','a..com','foo.-bar.com','foo.bar-.com','Example.com',' example.com','example.com ','a_b.com','例子.com','x'*64+'.com','example.com$important','0.0.0.0 example.com','a.com\x00']:
            with self.subTest(invalid=invalid), self.assertRaises(sync.Failure):
                sync.parse_source(source([invalid]))

    def test_valid_punycode(self):
        self.assertEqual(sync.parse_source(source(['xn--bcher-kva.example']))[0], {'xn--bcher-kva.example'})

    def test_declared_count_mismatch(self):
        with self.assertRaises(sync.Failure): sync.parse_source(source(['example.com'],2))

    def test_duplicate(self):
        with self.assertRaises(sync.Failure): sync.parse_source(source(['example.com','example.com']))

    def test_empty(self):
        for data in [b'',source([]),b'<html>error</html>',b'# only comments\n']:
            with self.subTest(data=data),self.assertRaises(sync.Failure): sync.parse_source(data)

    def test_ambiguous_header(self):
        with self.assertRaises(sync.Failure): sync.parse_source(source(['example.com'])+b'# Number of entries: 1\n')

    def test_roundtrip_exact_or_suffix_loss(self):
        for data in [b'example.com\n',b'.example.com\n',b'+.example.com\n+.example.com\n',b'']:
            with self.subTest(data=data),self.assertRaises(sync.Failure): sync.parse_roundtrip(data)

    def test_full_set_mismatch_detectable(self):
        self.assertNotEqual(sync.parse_roundtrip(b'+.a.com\n'),sync.parse_roundtrip(b'+.b.com\n'))

class GuardsTests(unittest.TestCase):
    def setUp(self):
        self.policy={'absolute_min':1,'absolute_max':1000,'max_count_change_ratio':0.1,'max_churn_ratio':0.2}
        self.before={f'a{x}.example' for x in range(100)}
        self.commit='a'*40
        self.source_sha='b'*64

    def check(self, after, inputs=None, event='schedule'):
        with patch('builtins.print'):
            return sync.check_size(self.before,after,self.policy,self.source_sha,self.commit,inputs or {},event)

    def test_small_delta(self):
        d,g=self.check(self.before|{'new.example'})
        self.assertEqual(d['added'],1)
        self.assertFalse(g['large_change'])

    def test_count_large_stops(self):
        with self.assertRaises(sync.Failure): self.check(set(sorted(self.before)[:80]))

    def test_churn_same_count_stops(self):
        with self.assertRaises(sync.Failure): self.check({f'b{x}.example' for x in range(100)})

    def test_exact_manual_ack_required(self):
        after=set(sorted(self.before)[:80])
        inputs={'upstream_commit':self.commit,'reviewed_source_sha256':self.source_sha,'reviewed_delta_sha256':sync.delta_info(self.before,after)['delta_sha256'],'reviewed_count':'80','review_reason':'Reviewed complete upstream changes and confirmed expected maintenance.'}
        d,g=self.check(after,inputs,'workflow_dispatch')
        self.assertTrue(g['large_change'])
        self.assertEqual(g['manual_approval'],inputs)
        for field in inputs:
            bad=dict(inputs);bad[field]='wrong'
            with self.subTest(field=field),self.assertRaises(sync.Failure): self.check(after,bad,'workflow_dispatch')
        with self.assertRaises(sync.Failure): self.check(after,inputs,'schedule')

    def test_absolute_bounds_not_overridable(self):
        with self.assertRaises(sync.Failure): self.check(set())
        with self.assertRaises(sync.Failure): self.check({f'z{x}.example' for x in range(1001)})

    def test_delta_digest_order_independent(self):
        self.assertEqual(sync.delta_info({'a.com','b.com'},{'c.com'}),sync.delta_info(set(['b.com','a.com']),{'c.com'}))

    def test_policy_pins(self):
        root=Path(__file__).resolve().parents[1]
        policy=json.loads((root/'policy.json').read_text());lock=json.loads((root/'converter.lock.json').read_text())
        self.assertRegex(policy['bootstrap']['commit'],r'^[0-9a-f]{40}$')
        for asset in lock['assets'].values():
            self.assertRegex(asset['sha256'],r'^[0-9a-f]{64}$')
            self.assertIn('/releases/download/'+lock['version']+'/',asset['url'])

if __name__=='__main__': unittest.main()
