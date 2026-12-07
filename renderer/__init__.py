import re
from typing import Optional
import logging

from django.utils.safestring import SafeString

import modules
from web.models.users import User
from web import threadvars
from web.models.articles import ArticleVersion, Article
from web.models.site import get_current_site
from web.util.lazy_dict import LazyDict
from . import expression, html
from .parser import RenderContext
from .utils import render_user_to_html, render_template_from_string, render_external_user_to_html

from modules.listpages import get_page_vars
from renderer.templates import apply_template

# FTML is not imported globally to prevent loading DLL for commands that don't require it

MAX_INCLUDE_LEVEL = 25

_callbacks_class = None
def _make_callback_with_context():
    global _callbacks_class

    if _callbacks_class:
        return _callbacks_class
    
    from ftml import ftml
    class CallbacksWithContextImpl(ftml.Callbacks):
        def __init__(self, context: RenderContext):
            super().__init__()
            self.context = context

        def module_has_body(self, module_name: str) -> bool:
            return modules.module_has_content(module_name.lower())

        def render_module(self, module_name: str, params: dict[str, str], body: str) -> str:
            params_for_module = {key.lower(): value for (key, value) in params.items()}
            try:
                return modules.render_module(module_name, self.context, params_for_module, content=body)
            except modules.ModuleError as e:
                return render_template_from_string('<div class="error-block"><p>{{error}}</p></div>', error=e.message)

        def render_user(self, username: str, avatar: bool) -> str:
            try:
                if username.lower().startswith('external:'):
                    user = username[len('external:'):]
                    return render_external_user_to_html(user, avatar=avatar)
                if username.lower().startswith('wd:'):
                    user = User.objects.get(type=User.UserType.Wikidot, wikidot_username=username[3:])
                else:
                    user = User.objects.get(username=username)
                return render_user_to_html(user, avatar=avatar)
            except User.DoesNotExist:
                return render_template_from_string(
                    '<span class="error-inline">Пользователь \'{{username}}\' не существует</span>',
                    username=username
                )

        def get_i18n_message(self, message_id: str) -> str:
            messages = {
                "button-copy-clipboard": "Скопировать",
                "collapsible-open": "+ открыть блок",
                "collapsible-hide": "- закрыть блок",
                "table-of-contents": "Содержание",
                "toc-open": "Раскрыть",
                "toc-close": "Свернуть",
                "footnote": "Сноска",
                "footnote-block-title": "Сноски",
                "image-context-bad": "Некорректный адрес изображения",
            }
            return messages.get(message_id, '?')

        def get_page_description(self) -> Optional[str]:
            return self.context.og_description if self.context else None

        @staticmethod
        def get_html_injected_code(html_id: str) -> str:
            return html.get_html_injected_code(html_id)

        def render_include_not_found(self, full_name: str) -> str:
            from web.controllers import articles

            include_name = articles.normalize_article_name(full_name)
            if include_name in threadvars.get('include_err', []):
                return '[[div class="error-block"]]Вставленная страница "%s" вызывает бесконечный цикл включений[[/div]]' % full_name
            else:
                # this must return Wiki markup because of the stage it runs at.
                return '[[div class="error-block"]]Вставленная страница "%s" не существует ([[a href="/%s/edit/true" target="_blank"]]создать её сейчас[[/a]])[[/div]]' % (full_name, full_name)

        # This function converts magical _default category to explicit _default category
        # This is so that we can later reuse this in the database query that will just concat the category+name for articles
        @staticmethod
        def _page_name_to_dumb(name):
            return f'_default:{name}'.lower() if ':' not in name else name.lower()

        def fetch_includes(self, include_refs: list[ftml.IncludeRef]) -> list[ftml.FetchedPage]: # type: ignore
            if not self.context:
                return []

            from web.controllers import articles

            page_vars = get_page_vars(self.context.article)
            hidden_categories = articles.get_hidden_categories_for(self.context.user)

            refs_as_dumb = [self._page_name_to_dumb(x.full_name) for x in include_refs]
            included = ArticleVersion.objects \
                .select_related('article') \
                .filter(article__complete_full_name__in=refs_as_dumb) \
                .exclude(article__category__in=hidden_categories) \
                .order_by('article__id', '-created_at') \
                .distinct('article__id')
            included_map = {}
            for item in included:
                included_map[item.article.complete_full_name] = apply_template(item.source, lambda param: get_this_page_params(page_vars, param))
            result = []
            new_includes = []
            is_include_overflow = threadvars.get('include_level', MAX_INCLUDE_LEVEL) <= 0
            for ref in include_refs:
                ref_dumb = self._page_name_to_dumb(ref.full_name)
                include_name = articles.normalize_article_name(ref_dumb)
                if is_include_overflow:
                    threadvars.put('include_err', threadvars.get('include_err', []) + [include_name])
                    result.append(ftml.FetchedPage(full_name=ref.full_name, content=None))
                else:
                    result.append(ftml.FetchedPage(full_name=ref.full_name, content=included_map.get(ref_dumb, None)))
                    if include_name not in new_includes:
                        new_includes.append(include_name)
            return result

        def fetch_internal_links(self, page_refs: list[str]) -> list[ftml.PartialPageInfo]: # type: ignore
            refs_as_dumb = [self._page_name_to_dumb(x) for x in page_refs]
            pages = Article.objects \
                .filter(complete_full_name__in=refs_as_dumb)
            page_map = {}
            for item in pages:
                page_map[item.complete_full_name] = item
            result = []
            for ref in page_refs:
                ref_dumb = self._page_name_to_dumb(ref)
                if ref_dumb in page_map:
                    result.append(ftml.PartialPageInfo(full_name=ref, exists=True, title=page_map[ref_dumb].title))
            return result

        def evaluate_expression(self, expr: str):
            result = expression.evaluate_expression(expr)
            return result

        def normalize_page_name(self, full_name: str) -> str:
            from web.controllers.articles import normalize_article_name
            return normalize_article_name(full_name)

        def next_include_level(self) -> bool:
            current_level = threadvars.get('include_level', MAX_INCLUDE_LEVEL)
            if current_level <= 0:
                return False
            threadvars.put('include_level', current_level-1)
            return True

    _callbacks_class = CallbacksWithContextImpl
    return _callbacks_class


def callbacks_with_context(context):
    _callbacks_class = _make_callback_with_context()
    return _callbacks_class(context)


def page_info_from_context(context: RenderContext):
    from ftml import ftml

    site = get_current_site()

    if context.article:
        raw_tags = context.article.tags.select_related('category')
        tags = []
        for tag in raw_tags:
            tags.append(tag.full_name)
            if tag.category and not tag.category.is_default:
                tags.append(tag.name)
    else:
        tags = []

    return ftml.PageInfo(
        # This is a bit hacky; we just know that "page" and "category" are only used for image URL generation.
        # TODO: fix PageInfo struct to use proper fields
        page=context.source_article.name if context.source_article else '',
        category=context.source_article.category if context.source_article else '',
        site=site.slug,
        domain=site.domain,
        media_domain=site.media_domain,
        tags=tags
    )


def get_this_page_params(page_vars: dict[str, str], param: str):
    if param.startswith('this|'):
        k = param[5:].lower()
        if k in page_vars:
            return page_vars[k]
    return '%%' + param + '%%'


def _format_error(context: RenderContext, mode) -> str:
    if (mode != 'article' and mode != 'system') or context is None or context.article is None:
        return 'Ошибка отображения содержимого'
    return f"Ошибка отображения страницы '{context.article.full_name}'"


def _format_internal_error(context: RenderContext, mode) -> str:
    if mode == 'system':
        action = 'process'
    else:
        action = 'render'
    if (mode != 'article' and mode != 'system') or context is None or context.article is None:
        return f'Failed to {action} content'
    return f"Failed to {action} page '{context.article.full_name}'"


def single_pass_render(source, context: RenderContext, mode='article') -> str:
    try:
        from ftml import ftml

        with threadvars.context():
            page_vars = get_page_vars(context.article) if context else {}
            source = apply_template(source, lambda param: get_this_page_params(page_vars, param))
            html = ftml.render_html(source, callbacks_with_context(context), page_info_from_context(context), mode)
            return SafeString(html.body)
    except (GeneratorExit, KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        logging.error(_format_internal_error(context, mode), exc_info=True)
        return render_template_from_string(
            '<div class="error-block"><p>{{error}}</p></div>',
            error=_format_error(context, mode)
        )


def single_pass_render_with_excerpt(source, context: RenderContext, mode='article') -> tuple[str, str, Optional[str]]:
    try:
        from ftml import ftml

        page_vars = get_page_vars(context.article)
        source = apply_template(source, lambda param: get_this_page_params(page_vars, param))

        with threadvars.context():
            html, text = ftml.render_html_with_excerpt(
                source, callbacks_with_context(context),
                page_info_from_context(context), mode, 384,
            )

        return SafeString(html.body), text, None
    except (GeneratorExit, KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        logging.error(_format_internal_error(context, mode), exc_info=True)
        html = render_template_from_string(
            '<div class="error-block"><p>{{error}}</p></div>',
            error=_format_error(context, mode)
        )
        return html, '', None


def single_pass_render_text(source, context: RenderContext, mode='article') -> str:
    try:
        from ftml import ftml

        page_vars = get_page_vars(context.article)
        source = apply_template(source, lambda param: get_this_page_params(page_vars, param))

        text = ftml.render_text(source, callbacks_with_context(context), page_info_from_context(context), mode).body

        text = '\n'.join([x.strip() for x in text.split('\n')])
        text = re.sub(r'\n+', '\n', text)

        return text
    except (GeneratorExit, KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        logging.error(_format_internal_error(context, mode), exc_info=True)
        return ''


def single_pass_fetch_backlinks(source, context: RenderContext, mode='system') -> tuple[list[str], list[str]]:
    try:
        from ftml import ftml

        text = ftml.collect_backlinks(source, callbacks_with_context(context), page_info_from_context(context), mode)
        return text.included_pages, text.linked_pages
    except (GeneratorExit, KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        logging.error(_format_internal_error(context, mode), exc_info=True)
        return [], []


def single_pass_fetch_code_and_html(source, context: RenderContext, mode='system', includes=False) -> tuple[list[str], list[str]]:
    try:
        from ftml import ftml

        with threadvars.context():
            if not includes:
                res = ftml.collect_code_and_html(source, callbacks_with_context(context), page_info_from_context(context), mode)
                return res.code, res.html
            else:
                res = ftml.render_text(source, callbacks_with_context(context), page_info_from_context(context), mode)
                return res.code, res.html
    except (GeneratorExit, KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        logging.error(_format_internal_error(context, mode), exc_info=True)
        return [], []
