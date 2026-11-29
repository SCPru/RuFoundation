import json
import base64
import re

from typing import Literal
from uuid import uuid4

from django.db import models
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector, SearchHeadline

from renderer import RenderContext, single_pass_render_text

from web.controllers import articles
from web.models import ArticleSearchIndex, Article
from web.models.users import User


def search_articles(text, user: User=None, is_source=False, cursor=None, limit=25, explain=False):
    if not text.strip() or limit < 1:
        return [], None
    hidden_categories = articles.get_hidden_categories_for(user)
    results = ArticleSearchIndex.objects.select_related('article').filter(
        article__isnull=False,
    ).exclude(article__category__in=hidden_categories)
    if is_source:
        cursor_parameters = decode_cursor(cursor, 'source', ['id__lt', 'id'])
        results = results.filter(content_source__icontains=text).order_by('-id')
    else:
        cursor_parameters = decode_cursor(cursor, 'plain', ['rank_str__lt', 'rank_str', 'id__lt', 'id'])
        search_query_en = SearchQuery(text, config='english', search_type="websearch")
        search_query_ru = SearchQuery(text, config='russian', search_type="websearch")
        search_query = search_query_en | search_query_ru
        mark_name = str(uuid4())
        mark_open = f'<{mark_name}>'
        mark_close = f'</{mark_name}>'
        results = results.annotate(
            rank=SearchRank(
                models.F('vector_plaintext'),
                search_query,
                cover_density=True,
                normalization=32
            ),
            rank_str=models.Func(
                'rank',
                template="TO_CHAR(%(expressions)s, '000.999999')",
                output_field=models.CharField()
            ),
            headline_en=SearchHeadline(
                models.F('content_plaintext'),
                search_query,
                config='english',
                start_sel=mark_open,
                stop_sel=mark_close,
                max_words=35,
                min_words=20,
                max_fragments=3,
                fragment_delimiter=' ... '
            ),
            headline_ru=SearchHeadline(
                models.F('content_plaintext'),
                search_query,
                config='russian',
                start_sel=mark_open,
                stop_sel=mark_close,
                max_words=35,
                min_words=20,
                max_fragments=3,
                fragment_delimiter=' ... '
            )
        ).filter(vector_plaintext=search_query).order_by('-rank_str', '-id')

    if cursor_parameters:
        results = results.filter(cursor_parameters)
    results = results[:limit + 1]
    if explain:
        print(results.explain(analyze=True))
    page = list(results)
    next_cursor = None
    if len(page) > limit:
        page.pop()
        last = page[-1]
        if is_source:
            next_cursor = encode_cursor('source', [dict(id__lt=last.id)])
        else:
            next_cursor = encode_cursor('plain', [
                dict(rank_str__lt=last.rank_str),
                dict(rank_str=last.rank_str, id__lt=last.id)
            ])

    output = []
    for entry in page:
        words = [text]
        if not is_source:
            snippet = entry.headline_en + entry.headline_ru
            words = list(set(re.findall(r'<%s>(.*?)</%s>' % (mark_name, mark_name), snippet)))
        output.append({'article': entry, 'words': words})
    return output, next_cursor


def decode_cursor(cursor: str | None, expected_type: Literal['source', 'plain'], whitelist=None) -> models.Q | None:
    if cursor is None:
        return None
    try:
        data = base64.b64decode(cursor).decode('utf-8')
        data = json.loads(data)
        if (expected_type == 'source' and data.get('t') == 'source') or \
                (expected_type == 'plain' and data.get('t') == 'plain'):
            options = None
            for option in data.get('o'):
                for k in option:
                    if whitelist is None or k not in whitelist:
                        del option[k]
                if options is None:
                    options = models.Q(**option)
                else:
                    options |= models.Q(**option)
            return options
        return None
    except:
        return None


def encode_cursor(cursor_type: Literal['source', 'plain'], parameters: list[dict[str, any]]) -> str:
    data = {'t': cursor_type, 'o': parameters}
    data = json.dumps(data)
    data = base64.b64encode(data.encode('utf-8')).decode('ascii')
    return data


def update_search_index(article: Article):
    version = articles.get_latest_version(article)

    if version is None:
        return

    search_obj, created = ArticleSearchIndex.objects.get_or_create(article=article)
    context = RenderContext(article=version.article, source_article=article)
    search_obj.content_source = article.title + '\n\n' + version.source
    try:
        search_obj.content_plaintext = article.title + '\n\n' + single_pass_render_text(version.source, context, 'system')
    except:
        search_obj.content_plaintext = search_obj.content_source
    search_obj.save()

    ArticleSearchIndex.objects.filter(pk=search_obj.pk).update(
        vector_plaintext=SearchVector('content_plaintext', config='english') + SearchVector('content_plaintext', config='russian')
    )
