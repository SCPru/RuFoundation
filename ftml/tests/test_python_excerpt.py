"""Regression tests for the compiled Python API (no Django/database required).

Run with the project's Python 3.13 runtime after `cargo build --release`:
    python tests/test_python_excerpt.py

Set FTML_LIBRARY_PATH to test another build of the native extension.
"""

import importlib.util
import os
from pathlib import Path
import re
import unittest


LIBRARY = Path(os.environ.get(
    "FTML_LIBRARY_PATH",
    Path(__file__).resolve().parents[1] / "target/release/libftml.so",
))
spec = importlib.util.spec_from_file_location("ftml", LIBRARY)
ftml = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ftml)


class Callbacks(ftml.Callbacks):
    def __init__(self):
        self.pages = {
            "outer": "Начало\n\n[[include inner]]",
            "inner": "Вложенный **текст**",
        }
        self.include_calls = []
        self.module_calls = []
        self.messages = []
        self.description = None
        self.level = 0

    def next_include_level(self):
        self.level += 1
        return self.level <= 25

    def fetch_includes(self, refs):
        self.include_calls.append([ref.full_name for ref in refs])
        return [
            ftml.FetchedPage(
                ref.full_name,
                self.pages.get(ref.full_name) if self.level <= 25 else None,
            )
            for ref in refs
        ]

    def render_include_not_found(self, full_name):
        return f"Missing: {full_name}"

    def module_has_body(self, name):
        return name.lower() == "pagedescription"

    def render_module(self, name, params, body):
        self.module_calls.append(name.lower())
        if name.lower() == "pagedescription":
            self.description = body
            return ""
        return "<div>Dynamic module output</div>"

    def get_page_description(self):
        return self.description

    def get_i18n_message(self, name):
        self.messages.append(name)
        return name

    def get_html_injected_code(self, html_id):
        return ""


def normalize(text, limit):
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = re.sub(r"\n+", "\n", text)
    return text[:limit] + ("..." if len(text) > limit else "")


def stable_html(body):
    # Generated iframe IDs vary between independent renders.
    return re.sub(r"wj-id-[A-Za-z0-9]{16}", "wj-id-TEST", body)


class ExcerptTests(unittest.TestCase):
    def setUp(self):
        self.page = ftml.PageInfo(
            page="test", category="_default", domain="localhost",
        )

    def render(self, source, callbacks=None, limit=384, mode="article"):
        return ftml.render_html_with_excerpt(
            source, callbacks or Callbacks(), self.page, mode, limit,
        )

    def test_matches_separate_renderers(self):
        sources = [
            "",
            "Короткая **статья** с //форматированием//.",
            "Я" * 383 + "🙂",
            "Я" * 384 + "🙂",
            " \tНачало\n\n\nКонец\u00a0 ",
            "[[code]]\n \tА  Б\n\nВ\n \n[[/code]]",
            "[[code]]\n" + "А" * 384 + " " * 10000 + "\n[[/code]]",
            "||Заголовок||Ячейка||\n||Текст||🙂||",
            "* Элемент\n * Вложенный\n# Номер\n# Следующий",
            "[[tabview]]\n[[tab Один]]Текст[[/tab]]\n"
            "[[tab Два]]Другое[[/tab]]\n[[/tabview]]",
            "[[collapsible]]Содержимое[[/collapsible]]",
            "[[toc]]\n+ Заголовок\nТекст[[footnote]]Сноска[[/footnote]]",
            "[[include outer]]\n\n[[include missing]]",
            "[[module rate]]\nОсновной текст",
            "[[[other|Подпись]]] и [[[other]]]",
            "[[html]]<b>HTML</b>[[/html]]",
            "[[div]]\n" + "Длинный текст. " * 100 + "\n[[/div]]",
        ]
        for source in sources:
            for limit in (0, 1, 7, 384, 2000):
                with self.subTest(source=source[:60], limit=limit):
                    expected_html = ftml.render_html(
                        source, Callbacks(), self.page, "article",
                    )
                    expected_text = ftml.render_text(
                        source, Callbacks(), self.page, "article",
                    ).body
                    result, excerpt = self.render(source, limit=limit)
                    self.assertEqual(stable_html(result.body), stable_html(expected_html.body))
                    self.assertEqual(excerpt, normalize(expected_text, limit))
                    for attr in ("included_pages", "linked_pages", "code", "html"):
                        self.assertEqual(getattr(result, attr), getattr(expected_html, attr))

    def test_includes_are_fetched_once_and_modules_run_once(self):
        source = "[[include outer]]\n[[module rate]]"
        baseline = Callbacks()
        ftml.render_html(source, baseline, self.page, "article")
        combined = Callbacks()
        self.render(source, combined)
        self.assertTrue(baseline.include_calls)
        self.assertEqual(combined.include_calls, baseline.include_calls)
        self.assertEqual(combined.level, baseline.level)
        self.assertEqual(combined.module_calls, ["rate"])

    def test_explicit_description_skips_text_walk(self):
        description = "Явное описание " * 50
        source = (
            "[[collapsible]]Текст[[/collapsible]]\n"
            f"[[module PageDescription]]{description}[[/module]]"
        )
        baseline = Callbacks()
        ftml.render_html(source, baseline, self.page, "article")
        self.assertTrue(baseline.messages)
        combined = Callbacks()
        _, excerpt = self.render(source, combined)
        self.assertEqual(excerpt, baseline.description)
        self.assertGreater(len(excerpt), 384)  # Explicit descriptions are not truncated.
        self.assertEqual(combined.messages, baseline.messages)
        self.assertEqual(combined.module_calls, ["pagedescription"])

    def test_text_walk_stops_but_html_is_complete(self):
        source = "Я" * 385 + "\n\n[[collapsible]]КОНЕЦ[[/collapsible]]"
        baseline = Callbacks()
        ftml.render_html(source, baseline, self.page, "article")
        combined = Callbacks()
        result, excerpt = self.render(source, combined)
        self.assertEqual(excerpt, "Я" * 384 + "...")
        self.assertIn("КОНЕЦ", result.body)
        self.assertEqual(combined.messages, baseline.messages)

    def test_render_modes(self):
        for mode in ("article", "message", "inline", "system", "system-with-modules"):
            source = "Текст **жирный**\n\n[[module rate]]"
            with self.subTest(mode=mode):
                expected = ftml.render_text(source, Callbacks(), self.page, mode).body
                _, excerpt = self.render(source, mode=mode)
                self.assertEqual(excerpt, normalize(expected, 384))


if __name__ == "__main__":
    unittest.main()
