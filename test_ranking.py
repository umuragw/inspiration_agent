import unittest
from unittest.mock import patch

from analysis_model import Search, analyze
from ranking import WEIGHTS, ordered_labels, query_features, rank
from vision import topology


def query(kind, text):
    return dict(
        analyze(text), pattern=kind, method='', task='', innovation='', functions={}, facts={}, transfers=[]
    )


def candidate(key, kind, title):
    return dict(id=key, pattern=kind, title=title, tags=[], year=2025, venue='iclr')


class RankingTests(unittest.TestCase):
    def compare(self, kind, text, titles, visual=None, labels=None, **fields):
        entries = [candidate(key, kind, title) for key, title in titles.items()]
        searcher = Search(entries, positions=labels)
        graph = query(kind, text)
        graph.update(fields)
        with patch('semantic.compare', return_value={}), patch(
            'vision.load', return_value=([], None, visual or {})
        ):
            return rank(searcher, text, graph, text, kind, None, None)

    def test_architecture_does_not_define_task(self):
        from analysis_model import terms

        self.assertNotIn('segmentation', terms('U-Net generator'))
        self.assertIn('segmentation', terms('U-Net 医学分割'))

    def test_profiles(self):
        for profile in WEIGHTS.values():
            self.assertEqual(sum(profile.values()), 100)
        self.assertEqual([max(w, key=w.get) for w in WEIGHTS.values()], ['topology', 'method', 'order'])

    def test_same_modules_different_topology(self):
        nodes = ['Encoder', 'Attention', 'Residual', 'Fusion', 'Decoder']
        branch = [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4)]
        chain = [(0, 1), (1, 2), (2, 3), (3, 4)]

        def features(edges):
            return dict(topo=topology(5, edges), links=edges)

        rows = self.compare(
            'architecture',
            ' '.join(nodes),
            dict(a='Encoder Fusion', b='Encoder Fusion'),
            visual=dict(a=features(chain), b=features(branch)),
            nodes=nodes,
            edges=[[nodes[i], nodes[j]] for i, j in branch],
        )
        self.assertEqual(rows[0]['id'], 'b')
        self.assertTrue(any('拓扑' in r for r in rows[0]['reasons']))

    def test_framework_mechanism(self):
        rows = self.compare(
            'framework',
            'Teacher Student Domain Adaptation for Detection',
            dict(a='Detection: confidence feedback', b='Teacher Student Domain Adaptation for Detection'),
            method='Teacher Student',
            innovation='Domain Adaptation',
            task='Detection',
        )
        self.assertEqual(rows[0]['id'], 'b')
        self.assertTrue(any('方法机制' in r for r in rows[0]['reasons']))

    def test_pipeline_order(self):
        a, b = [1, 2, 8, 9, 'Encoder'], [51, 2, 58, 9, 'Decoder']
        labels = dict(a=[a[:4] + ['Decoder'], b[:4] + ['Encoder']], b=[a, b])
        rows = self.compare(
            'pipeline', 'Encoder -> Decoder', dict(a='Encoder Decoder', b='Encoder Decoder'), labels=labels
        )
        self.assertEqual(rows[0]['id'], 'b')
        self.assertTrue(any('顺序一致' in r for r in rows[0]['reasons']))
        self.assertEqual(ordered_labels([({'encoder'}, {'decoder'})], [a, b], '纵向'), (0, 0))

    def test_pipeline_prose(self):
        text = '首先预处理，然后筛选，最后评估。'
        self.assertEqual(len(query_features(query('pipeline', text), text)[2]), 2)
        self.assertFalse(query_features(query('pipeline', ''), '预处理、筛选、评估')[2])
