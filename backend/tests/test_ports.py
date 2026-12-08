"""Offline algorithm parity and boundary regression checks for native ports."""
import copy
import io
import json
from pathlib import Path
import sys
import types
import unittest

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from projects import ecoanalyzer as eco
from projects import imperium as imp


def upstream_module(relative):
    source = (ROOT / 'tests' / 'upstream' / 'Image-Processing-' / relative).read_text(encoding='utf-8')
    source = '\n'.join(line for line in source.splitlines() if not line.startswith('from utils.ansi import'))
    module = types.ModuleType('upstream_test')
    module.__dict__.update({color: '' for color in ['RED', 'GREEN', 'BOLD', 'RESET', 'YELLOW']})
    exec(compile(source, relative, 'exec'), module.__dict__)
    return module


class EcoTests(unittest.TestCase):
    def test_all_index_formulas_match_original(self):
        original = upstream_module('scripts/vegetaive_indices.py').VegetationIndices
        rng = np.random.default_rng(47)
        for channels in (3, 4):
            image = rng.integers(1, 255, size=(24, 32, channels), dtype=np.uint8)
            for name, actual in eco.compute_indices(image).items():
                expected = getattr(original, 'compute_' + name)(image)
                np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)

    def test_classes_match_original(self):
        original = upstream_module('scripts/classify_region.py').ClassifierModel()
        values = np.linspace(-1, 1, 500).reshape(20, 25)
        original.tune_thresholds(values)
        result, thresholds = eco.classify(values)
        np.testing.assert_array_equal(result, original.classify(values))
        self.assertEqual(thresholds, original.thresholds)

    def test_png_real_processing_and_json(self):
        data = io.BytesIO()
        pixels = np.zeros((48, 64, 3), dtype=np.uint8)
        pixels[:24] = [20, 180, 30]
        pixels[24:] = [180, 30, 30]
        Image.fromarray(pixels).save(data, format='PNG')
        result = eco.analyze_image(data.getvalue(), 'plants.png')
        self.assertAlmostEqual(sum(v for k, v in result['metrics'].items() if k.endswith('%')), 100, places=2)
        self.assertEqual(sum(result['histogram']['counts']), 48 * 64)
        self.assertTrue(result['result_png'].startswith('data:image/png;base64,'))
        json.dumps(result, allow_nan=False)

    def test_alpha_is_not_nir(self):
        data = io.BytesIO()
        Image.new('RGBA', (20, 20), (10, 150, 20, 255)).save(data, format='PNG')
        result, _ = eco.read_image(data.getvalue(), 'alpha.png')
        self.assertEqual(result.shape[2], 3)
        with self.assertRaises(ValueError):
            eco.read_image(data.getvalue(), 'alpha.png', nir=True)

    def test_upload_bounds_and_invalid_files(self):
        with self.assertRaises(ValueError): eco.read_image(b'not png', 'test.png')
        with self.assertRaises(ValueError): eco.read_image(b'x' * (eco.MAX_BYTES + 1), 'test.png')
        with self.assertRaises(ValueError): eco._dimensions(3000, 3000)
        with self.assertRaises(ValueError): eco.analyze_images([])
        self.assertIn('error', eco.analyze_images([('broken.png', b'bad')])['results'][0])


class ImperiumTests(unittest.TestCase):
    def setUp(self):
        self.call = imp.normalize_record({'conversation_id': 'test', 'coverage': 'complete', 'transcript': 'Agent: Hello, how can I help?\nCustomer: I am frustrated about my refund.\nAgent: I understand. I will investigate.\nCustomer: Thanks.'})
        self.criteria = imp.default_criteria()

    def test_demo_contract_and_unknown_score(self):
        report = imp.analyze(self.call, self.criteria)
        self.assertIsNone(report['metrics']['score'])
        self.assertTrue(all(x['status'] == 'unknown' for x in report['analysis']['quality_checks']))
        self.assertEqual([s['label'] for s in report['analysis']['sentiment']], ['negative', 'positive'])
        self.assertTrue(report['evidence_offsets'])
        json.dumps(report, allow_nan=False)

    def test_unknown_evidence_is_rejected(self):
        raw = imp.Analysis(issues=[imp.Issue(title='Unsupported', outcome='resolved', explanation='bad', evidence=[imp.Evidence(turn_id='t002', quote='made up')])], quality_checks=[], sentiment=[], risk_flags=[])
        verified, _, rejected = imp.verify_analysis(raw, self.call, self.criteria)
        self.assertEqual(verified.issues, [])
        self.assertEqual(len(rejected), 1)

    def test_missing_turn_overrides_completeness(self):
        raw = json.dumps([{'coverage': 'complete', 'transcript': 'Customer: Need a refund\nAgent: [MISSING TEXT]'}]).encode()
        calls = imp.parse_transcripts(raw, 'calls.json', True)
        self.assertEqual(calls[0].coverage, 'incomplete')
        with self.assertRaises(imp.AnalysisError):
            imp.analyze_transcripts(raw, 'calls.json', mode='ai', api_key='test-no-network', model='test')

    def test_absence_fails_become_unknown_for_incomplete(self):
        self.call.coverage = 'incomplete'
        raw = imp.Analysis(issues=[], sentiment=[], risk_flags=[], quality_checks=[imp.QualityCheck(criterion_id='greeting', status='fail', explanation='Missing greeting', support_type='absence', evidence=[])])
        verified, _, _ = imp.verify_analysis(raw, self.call, self.criteria)
        self.assertEqual(verified.quality_checks[0].status, 'unknown')

    def test_weighted_score_excludes_unknown(self):
        raw = imp.Analysis(issues=[], sentiment=[], risk_flags=[], quality_checks=[imp.QualityCheck(criterion_id='greeting', status='pass', explanation='seen', support_type='quote', evidence=[]), imp.QualityCheck(criterion_id='acknowledgement', status='fail', explanation='bad', support_type='quote', evidence=[]), imp.QualityCheck(criterion_id='closing', status='unknown', explanation='none', support_type='insufficient_evidence', evidence=[])])
        self.assertEqual(imp.score_checks(raw, self.criteria)['score'], 33.3)

    def test_review_locks_without_changing_score(self):
        report = imp.analyze(self.call, self.criteria)
        score = copy.deepcopy(report['metrics'])
        imp.set_review(report, 'issues:0', 'accepted', '=test')
        imp.mark_review(report, 'done')
        self.assertEqual(report['metrics'], score)
        with self.assertRaises(ValueError): imp.set_review(report, 'issues:0', 'rejected')
        imp.mark_review(report, 'pending')
        imp.set_review(report, 'issues:0', 'rejected')

    def test_csv_injection_is_neutralized(self):
        report = imp.analyze(self.call, self.criteria)
        report['conversation_id'] = '=HYPERLINK("bad")'
        text = imp.report_csv(report).decode('utf-8-sig')
        self.assertIn("'=HYPERLINK", text)

    def test_batch_parsers_and_duplicate_ids(self):
        out = imp.analyze_transcripts(b'Agent: Hello\nCustomer: My refund is late', 'call.txt')
        self.assertEqual(out['conversation_count'], 1)
        raw = json.dumps([{'conversation_id': 'same', 'transcript': 'Customer: Hi'}] * 2).encode()
        with self.assertRaises(ValueError): imp.parse_transcripts(raw, 'calls.json')


if __name__ == '__main__':
    unittest.main(verbosity=2)
