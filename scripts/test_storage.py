import copy
import json
from pathlib import Path
import tempfile
import unittest
import storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = storage.initial_policy('p', self.root)
        self.catalog = storage.empty_catalog('p')
        self.catalog['artifacts'] = [dict(id='art001', run_id='r001', kind='metrics', root='execution',
            path='runs/r001/metrics.json', version='v1', size_bytes=12,
            availability='available', access_status='accessible', derived_from=[])]

    def ready(self):
        self.policy['roots']['execution']['location'] = 'ssh://research/project'
        self.policy['transfer'].update(max_file_bytes=100, max_total_bytes=200, max_files=3, max_local_bytes=1000)

    def inspect(self):
        return storage.inspect(self.policy, self.catalog, 'p', {'r001'}, self.root)

    def plan(self, ids=None):
        return storage.plan_transfer(self.policy, self.catalog, ids or ['art001'], self.root,
                                     project_id='p', run_ids={'r001'})

    def test_unconfigured_valid_metadata_but_no_transfer(self):
        self.assertEqual(self.inspect()['errors'], [])
        self.assertTrue(self.inspect()['warnings'])
        result = self.plan()
        self.assertEqual(result['status'], 'blocked')
        self.assertFalse(result['execution_requested'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_plan_deduplicates_and_never_writes(self):
        self.ready()
        result = self.plan(['art001', 'art001'])
        self.assertEqual(result['status'], 'eligible')
        self.assertEqual(len(result['eligible']), 1)
        self.assertEqual(result['planned_bytes'], 12)
        self.assertEqual(result['eligible'][0]['destination'], 'results/downloads/art001/metrics.json')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bulk_not_downloaded_even_small(self):
        self.ready()
        for kind in storage.BULK_KINDS:
            with self.subTest(kind=kind):
                self.catalog['artifacts'][0]['kind'] = kind
                self.assertEqual(self.plan()['status'], 'blocked')
        self.policy['transfer']['allowed_kinds'].append('checkpoint')
        self.assertTrue(self.inspect()['errors'])

    def test_unknown_size_or_unavailable_source_not_zero(self):
        self.ready()
        a = self.catalog['artifacts'][0]
        a['size_bytes'] = None
        self.assertIn('unknown', self.plan()['blocked'][0]['reason'])
        a['size_bytes'] = 12
        a['access_status'] = 'inaccessible'
        self.assertIn('inaccessible', self.plan()['blocked'][0]['reason'])
        self.assertEqual(a['availability'], 'available')
        a['access_status'] = 'unknown'; a['availability'] = 'unknown'
        self.assertEqual(self.plan()['status'], 'blocked')

    def test_file_total_and_count_limits(self):
        self.ready()
        self.policy['transfer']['max_file_bytes'] = 11
        self.assertEqual(self.plan()['status'], 'blocked')
        self.policy['transfer']['max_file_bytes'] = 100
        other = copy.deepcopy(self.catalog['artifacts'][0]);other.update(id='art002', path='runs/r001/config.json')
        self.catalog['artifacts'].append(other)
        self.policy['transfer']['max_total_bytes'] = 23
        result = self.plan(['art001', 'art002'])
        self.assertEqual(result['status'], 'blocked');self.assertEqual(result['eligible'], [])
        self.policy['transfer']['max_total_bytes'] = 200;self.policy['transfer']['max_files'] = 1
        self.assertEqual(self.plan(['art001', 'art002'])['status'], 'blocked')

    def test_bad_ids_versions_sizes_and_run_references(self):
        for change in [dict(id='../bad'), dict(version=''), dict(size_bytes=True), dict(size_bytes=-1),
                       dict(run_id='other'), dict(run_id=['bad']), dict(project_id='other')]:
            old = copy.deepcopy(self.catalog)
            with self.subTest(change=change):
                self.catalog['artifacts'][0].update(change)
                self.assertTrue(self.inspect()['errors'])
            self.catalog = old
        self.catalog['project_id'] = 'other'
        self.assertTrue(self.inspect()['errors'])

    def test_paths_reject_traversal_glob_absolute_and_source_alias_conflicts(self):
        self.ready()
        for path in ['../x', '/tmp/x', 'runs/*', 'runs/', 'runs//x', 'runs/./x', 'http://x']:
            with self.subTest(path=path):
                self.catalog['artifacts'][0]['path'] = path
                self.assertTrue(self.inspect()['errors'])
        self.catalog['artifacts'][0]['path'] = 'runs/r001/metrics.json'
        self.policy['roots']['another'] = dict(kind='remote', location='ssh://research/project/')
        other = copy.deepcopy(self.catalog['artifacts'][0]);other.update(id='art002', root='another')
        self.catalog['artifacts'].append(other)
        self.assertTrue(self.inspect()['errors'])

    def test_derived_artifact_refs_and_cycles(self):
        a = self.catalog['artifacts'][0];a['derived_from'] = ['absent']
        self.assertTrue(self.inspect()['errors'])
        a['derived_from'] = ['art001']
        self.assertTrue(self.inspect()['errors'])
        a['derived_from'] = []
        self.assertEqual(self.inspect()['errors'], [])

    def test_destination_exists_never_overwritten(self):
        self.ready()
        path = self.root/'results/downloads/art001/metrics.json'
        path.parent.mkdir(parents=True);path.write_text('keep me')
        self.assertEqual(self.plan()['status'], 'blocked')
        self.assertEqual(path.read_text(), 'keep me')

    def test_symlink_escape_never_followed_for_download(self):
        self.ready()
        with tempfile.TemporaryDirectory() as outside:
            (self.root/'results').mkdir()
            (self.root/'results/downloads').symlink_to(outside, target_is_directory=True)
            self.assertTrue(self.inspect()['errors'])
            self.assertEqual(self.plan()['status'], 'blocked')
            self.assertEqual(list(Path(outside).iterdir()), [])

    def test_source_local_symlink_escape_detected(self):
        with tempfile.TemporaryDirectory() as outside:
            (self.root/'link').symlink_to(outside, target_is_directory=True)
            self.catalog['artifacts'][0].update(root='local_project', path='link/metrics.json')
            self.assertTrue(self.inspect()['errors'])

    def test_download_root_or_parent_must_not_redirect_into_data(self):
        from unittest.mock import patch
        self.ready()
        (self.root/'data').mkdir()
        (self.root/'results').symlink_to(self.root/'data',target_is_directory=True)
        with patch.object(storage.os,'scandir',side_effect=AssertionError('must not scan data')):
            self.assertEqual(self.plan()['status'],'blocked')
        (self.root/'results').unlink()
        (self.root/'results').mkdir()
        (self.root/'results/downloads').symlink_to(self.root/'data',target_is_directory=True)
        with patch.object(storage.os,'scandir',side_effect=AssertionError('must not scan data')):
            self.assertEqual(self.plan()['status'],'blocked')

    def test_verified_replica_needs_real_file_matching_receipt(self):
        self.ready()
        a = self.catalog['artifacts'][0]
        a['local_copy'] = dict(path='results/downloads/art001/metrics.json',status='verified',receipt_ref='ops/transfer.json')
        self.assertTrue(self.inspect()['errors'])
        path = self.root/a['local_copy']['path'];path.parent.mkdir(parents=True);path.write_bytes(b'123456789012')
        self.assertTrue(self.inspect()['errors'])
        receipt = dict(artifact_id=a['id'],version=a['version'],size_bytes=12,local_path=a['local_copy']['path'],source=dict(root=a['root'],path=a['path']))
        record = self.root/'ops/transfer.json';record.parent.mkdir();record.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()['errors'], [])
        plan = self.plan();self.assertEqual(plan['eligible'], []);self.assertEqual(len(plan['skipped']), 1)
        for change in [dict(project_id='foreign'),dict(run_id='other')]:
            record.write_text(json.dumps(dict(receipt,**change)))
            self.assertTrue(self.inspect()['errors'])
            self.assertEqual(self.plan()['status'], 'blocked')
        receipt['version'] = 'v0';record.write_text(json.dumps(receipt))
        self.assertTrue(self.inspect()['errors'])
        self.assertEqual(self.plan()['status'], 'blocked')

    def test_partial_replica_not_silently_restarted(self):
        self.ready()
        self.catalog['artifacts'][0]['local_copy'] = dict(path='results/downloads/art001/metrics.json.partial', status='partial')
        self.assertEqual(self.inspect()['errors'], [])
        self.assertEqual(self.plan()['status'], 'blocked')

    def test_local_available_file_size_is_checked(self):
        self.catalog['artifacts'][0].update(root='local_project', path='metrics.json')
        self.assertTrue(self.inspect()['errors'])
        (self.root/'metrics.json').write_bytes(b'x')
        self.assertTrue(self.inspect()['errors'])
        (self.root/'metrics.json').write_bytes(b'123456789012')
        self.assertEqual(self.inspect()['errors'], [])

    def test_malformed_top_levels_return_errors(self):
        for policy, catalog in [(None, self.catalog), (self.policy, None), ({}, {}),
                                 (self.policy, {**self.catalog, 'artifacts':{}})]:
            with self.subTest(policy=policy,catalog=catalog):
                report = storage.inspect(policy,catalog,'p',{'r001'},self.root)
                self.assertTrue(report['errors'])
                self.assertEqual(storage.plan_transfer(policy,catalog,['art001'],self.root)['status'], 'blocked')

    def test_cumulative_local_cap_counts_unregistered_partial_files(self):
        self.ready()
        cache = self.root/'results/downloads/old'
        cache.mkdir(parents=True)
        (cache/'partial.bin.partial').write_bytes(b'x' * 990)
        result = self.plan()
        self.assertEqual(result['local_bytes'], 990)
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('cumulative', result['blocked'][0]['reason'])
        self.assertEqual((cache/'partial.bin.partial').stat().st_size, 990)

    def test_download_tree_symlink_blocks_uncertain_accounting(self):
        self.ready()
        cache = self.root/'results/downloads'
        cache.mkdir(parents=True)
        with tempfile.TemporaryDirectory() as outside:
            (cache/'old').symlink_to(outside, target_is_directory=True)
            result = self.plan()
            self.assertEqual(result['status'], 'blocked')
            self.assertIsNone(result['local_bytes'])
            self.assertEqual(list(Path(outside).iterdir()), [])

    def test_disk_reserve_checked_without_allocating(self):
        from unittest.mock import patch
        from collections import namedtuple
        self.ready()
        self.policy['transfer']['min_free_bytes'] = 20
        usage = namedtuple('usage', 'total used free')(100, 70, 30)
        with patch.object(storage.shutil, 'disk_usage', return_value=usage):
            self.assertEqual(self.plan()['status'], 'blocked')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_portable_project_root_anchors_to_argument_not_cwd(self):
        import os
        self.assertEqual(self.policy['roots']['local_project']['location'], '.')
        self.catalog['artifacts'][0].update(root='local_project', path='metrics.json')
        (self.root/'metrics.json').write_bytes(b'123456789012')
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as outside:
            try:
                os.chdir(outside)
                self.assertEqual(self.inspect()['errors'], [])
            finally:
                os.chdir(previous)

    def test_wrong_absolute_or_other_relative_local_roots_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            self.policy['roots']['local_project']['location'] = outside
            self.assertTrue(self.inspect()['errors'])
        self.policy['roots']['local_project']['location'] = '.'
        self.policy['roots']['other_local'] = dict(kind='local', location='.')
        self.assertTrue(self.inspect()['errors'])

    def test_boolean_budget_rejected_and_unknown_selection_blocked(self):
        self.ready();self.policy['transfer']['max_files'] = True
        self.assertTrue(self.inspect()['errors'])
        self.policy['transfer']['max_files'] = 3
        self.assertEqual(self.plan(['not_registered'])['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()
