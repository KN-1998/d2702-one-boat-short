from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.report_evidence import select


class ReportEvidenceTest(TestCase):
    def test_paired_export_rejects_distinct_demand_with_same_number_of_arrivals(self):
        with TemporaryDirectory() as tmp:
            results = Path(tmp)
            (results / 'summary.csv').write_text(
                'case,demand_sha256,arrivals\nsurge,demand-a,100\ncombined,demand-b,100\n',
                encoding='utf-8',
            )
            with self.assertRaisesRegex(ValueError, 'do not share demand_sha256'):
                list(select(results, 'Q2', 'summary.csv', [{'case': 'surge'}, {'case': 'combined'}],
                            {'arrivals': 'people'}, '', paired_by='demand_sha256'))

    def test_cancellation_label_requires_an_existing_change_record(self):
        with TemporaryDirectory() as tmp:
            results = Path(tmp)
            (results / 'calls.csv').write_text('minute,trial_hull\n3550,\n', encoding='utf-8')
            labels = {'trial_hull': 'not sailed'}
            columns = {'trial_hull': 'vessel'}
            [record] = select(results, 'Q5', 'calls.csv', [{'minute': '3550'}], columns, '', blank_labels=labels)
            self.assertEqual(record[4], 'not sailed')
            with self.assertRaisesRegex(ValueError, 'expected one row'):
                list(select(results, 'Q5', 'calls.csv', [{'minute': '3690'}], columns, '', blank_labels=labels))
