import json

from django.contrib.auth.models import AnonymousUser
from django.contrib.postgres.search import SearchVector
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from web import permissions, threadvars
from web.models import Article, ArticleSearchIndex, Category, Role, RolePermissionsOverride, Settings, Site, User, Vote
from web.permissions.articles import ViewArticlesPermission
from web.views.api.search import SearchView


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        permissions.register_role_permissions()
        cls.site = Site.objects.create(slug='test', domain='example.org', media_domain='media.example.org')
        cls.author = User.objects.create(username='author')
        for i in range(26):
            article = Article.objects.create(name=f'page-{i}', title='Статья')
            ArticleSearchIndex.objects.create(
                article=article, content_plaintext='Статья\n\nТест поиска', content_source='Статья\n\nТест поиска',
            )
        ArticleSearchIndex.objects.update(vector_plaintext=SearchVector('content_plaintext', config='russian'))

    def search(self, mode='plain', user=None, **params):
        request = RequestFactory().get('/api/search', {'text': 'тест', 'mode': mode, **params})
        request.user = user if user is not None else AnonymousUser()
        with threadvars.context():
            threadvars.put('current_site', self.site)
            response = SearchView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    def test_last_page_and_deletion_in_both_modes(self):
        for mode in ('plain', 'source'):
            page = self.search(mode)
            self.assertEqual(len(page['results']), 25)
            self.assertIsNotNone(page['cursor'])
            last = self.search(mode, cursor=page['cursor'])
            self.assertEqual(len(last['results']), 1)
            self.assertIsNone(last['cursor'])
            self.assertNotIn(last['results'][0]['uid'], [r['uid'] for r in page['results']])
        deleted = Article.objects.get(name='page-0')
        entry_id = ArticleSearchIndex.objects.get(article=deleted).pk
        deleted.delete()
        self.assertFalse(ArticleSearchIndex.objects.filter(pk=entry_id).exists())
        for mode in ('plain', 'source'):
            page = self.search(mode)
            self.assertEqual(len(page['results']), 25)
            self.assertIsNone(page['cursor'])
            self.assertEqual(self.search(mode, text='несовпадение'), {'results': [], 'cursor': None})

    def test_visibility_applies_before_pagination(self):
        category = Category.objects.create(name='restricted')
        override = RolePermissionsOverride.objects.create(role=Role.get_or_create_default_role())
        override.restrictions.add(ViewArticlesPermission.as_permission())
        category.permissions_override.add(override)
        readers = Role.objects.create(slug='readers')
        allowed = RolePermissionsOverride.objects.create(role=readers)
        allowed.permissions.add(ViewArticlesPermission.as_permission())
        category.permissions_override.add(allowed)
        self.author.roles.add(readers)
        Article.objects.exclude(name='page-0').update(category=category.name)
        for mode in ('plain', 'source'):
            guest = self.search(mode, limit=1)
            self.assertEqual([r['pageId'] for r in guest['results']], ['page-0'])
            self.assertIsNone(guest['cursor'])
            reader = self.search(mode, self.author, limit=1)
            self.assertTrue(reader['results'][0]['pageId'].startswith('restricted:'))
            self.assertIsNotNone(reader['cursor'])

    def test_rating_visibility_uses_votes_and_authorship(self):
        article = Article.objects.get(name='page-25')
        article.authors.add(self.author)
        voter = User.objects.create(username='voter')
        Vote.objects.create(article=article, user=voter, rate=4)
        Settings.objects.create(site=self.site, rating_visibility_mode=Settings.RatingVisibilityMode.AfterVote)
        hidden = self.search('source', limit=1)['results'][0]
        self.assertTrue(hidden['rating']['hidden'])
        self.assertEqual(hidden['rating']['votes'], 0)
        self.assertEqual(hidden['authors'][0]['id'], self.author.pk)
        for user in (voter, self.author):
            rating = self.search('source', user, limit=1)['results'][0]['rating']
            self.assertFalse(rating['hidden'])
            self.assertEqual((rating['value'], rating['votes'], rating['popularity']), (4, 1, 100))

    def test_page_metadata_does_not_query_per_article(self):
        for mode in ('plain', 'source'):
            with CaptureQueriesContext(connection) as queries:
                page = self.search(mode)
            self.assertEqual(len(page['results']), 25)
            self.assertLess(len(queries), 12)
