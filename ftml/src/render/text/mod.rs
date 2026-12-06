/*
 * render/text/mod.rs
 *
 * ftml - Library to parse Wikidot text
 * Copyright (C) 2019-2022 Wikijump Team
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Affero General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU Affero General Public License for more details.
 *
 * You should have received a copy of the GNU Affero General Public License
 * along with this program. If not, see <http://www.gnu.org/licenses/>.
 */

mod context;
mod elements;
mod output;

use self::context::TextContext;
use self::elements::render_elements;
use crate::data::{PageCallbacks, PageInfo};
use crate::render::{Handle, Render};
use crate::settings::WikitextSettings;
use crate::tree::{Element, SyntaxTree};
use std::rc::Rc;

#[derive(Debug)]
pub struct TextRender;

impl TextRender {
    #[inline]
    pub fn render_partial(
        &self,
        elements: &[Element],
        page_info: &PageInfo,
        page_callbacks: Rc<dyn PageCallbacks>,
        settings: &WikitextSettings,
    ) -> String {
        self.render_partial_direct(
            elements,
            page_info,
            page_callbacks.clone(),
            settings,
            &[],
            &[],
            None,
        )
    }

    /// Render a normalized description without building the entire plain text.
    pub fn render_excerpt(
        &self,
        tree: &SyntaxTree,
        page_info: &PageInfo,
        page_callbacks: Rc<dyn PageCallbacks>,
        settings: &WikitextSettings,
        limit: usize,
    ) -> String {
        self.render_partial_direct(
            &tree.elements,
            page_info,
            page_callbacks,
            settings,
            &tree.table_of_contents,
            &tree.footnotes,
            Some(limit),
        )
    }

    fn render_partial_direct(
        &self,
        elements: &[Element],
        page_info: &PageInfo,
        page_callbacks: Rc<dyn PageCallbacks>,
        settings: &WikitextSettings,
        table_of_contents: &[Element],
        footnotes: &[Vec<Element>],
        excerpt_limit: Option<usize>,
    ) -> String {
        info!(
            "Rendering text (site {}, page {}, category {})",
            page_info.site.as_ref(),
            page_info.page.as_ref(),
            match &page_info.category {
                Some(category) => category.as_ref(),
                None => "_default",
            },
        );

        let handle = Handle::new(page_callbacks.clone(), &vec![]);

        let mut ctx = TextContext::new(
            page_info,
            page_callbacks.clone(),
            &handle,
            settings,
            table_of_contents,
            footnotes,
            excerpt_limit,
        );
        render_elements(&mut ctx, elements);

        ctx.into()
    }
}

impl Render for TextRender {
    type Output = String;

    #[inline]
    fn render(
        &self,
        tree: &SyntaxTree,
        page_info: &PageInfo,
        page_callbacks: Rc<dyn PageCallbacks>,
        settings: &WikitextSettings,
    ) -> String {
        self.render_partial_direct(
            &tree.elements,
            page_info,
            page_callbacks.clone(),
            settings,
            &tree.table_of_contents,
            &tree.footnotes,
            None,
        )
    }
}
