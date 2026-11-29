from unittest import TestCase
from unittest.mock import patch

from shared_data.interwiki_batcher import fetch_batch


class InterwikiBatchTests(TestCase):
    def setUp(self):
        self.site = {'language': 'zh-TW', 'url': 'http://nationarea.wikidot.com',
                     'displayName': 'The Nationarea', 'type': None}
        self.type_error = {'message': 'Enum "SiteType" cannot represent value: "OTHER"',
                           'path': ['sites', 0, 'type']}

    @patch('shared_data.interwiki_batcher.requests.post')
    def test_unknown_type_keeps_site_and_does_not_mask_page_errors(self, post):
        page = {'translations': [], 'translationOf': None}
        page_error = {'message': 'Page unavailable', 'path': ['page']}
        post.return_value.json.return_value = [
            {'data': {'sites': [self.site]}, 'errors': [self.type_error]},
            {'data': {'page': page}},
            {'data': {'page': None}, 'errors': [page_error]},
        ]

        results = fetch_batch(['http://example.org/one', 'http://example.org/two'])
        self.assertEqual(results['http://example.org/one'],
                         {'data': {'page': page, 'sites': [self.site]}})
        self.assertEqual(results['http://example.org/two']['errors'], [page_error])

    @patch('shared_data.interwiki_batcher.requests.post')
    def test_other_catalog_errors_and_incomplete_sites_still_fail(self, post):
        other_error = {'message': 'Site lookup failed', 'path': ['sites', 0, 'type']}
        for site, expected in [(self.site, [other_error]),
                               ({**self.site, 'url': None}, [self.type_error, other_error])]:
            with self.subTest(site=site):
                post.return_value.json.return_value = [
                    {'data': {'sites': [site]}, 'errors': [self.type_error, other_error]},
                    {'data': {'page': None}},
                ]
                result = fetch_batch(['http://example.org/one'])
                self.assertEqual(result['http://example.org/one']['errors'], expected)
