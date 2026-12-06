//! Text output, with an optional bounded, line-normalized excerpt.

#[derive(Debug)]
pub(super) enum TextOutput {
    Full(String),
    Excerpt(Excerpt),
}

impl TextOutput {
    pub fn new(limit: Option<usize>) -> Self {
        match limit {
            Some(limit) => Self::Excerpt(Excerpt::new(limit)),
            None => Self::Full(String::new()),
        }
    }

    pub fn push(&mut self, ch: char) {
        match self {
            Self::Full(output) => output.push(ch),
            Self::Excerpt(output) => output.push(ch),
        }
    }

    pub fn push_str(&mut self, text: &str) {
        match self {
            Self::Full(output) => output.push_str(text),
            Self::Excerpt(output) => {
                for ch in text.chars() {
                    if output.truncated {
                        break;
                    }
                    output.push(ch);
                }
            }
        }
    }

    pub fn is_full(&self) -> bool {
        matches!(self, Self::Excerpt(output) if output.truncated)
    }

    pub fn ends_with_newline(&self) -> bool {
        match self {
            Self::Full(output) => output.ends_with('\n'),
            // Layout decisions must use the raw output, before normalization.
            Self::Excerpt(output) => output.ends_with_newline,
        }
    }

    pub fn finish(self) -> String {
        match self {
            Self::Full(mut output) => {
                output.truncate(output.trim_end_matches('\n').len());
                let start = output.len() - output.trim_start_matches('\n').len();
                output.drain(..start);
                output
            }
            Self::Excerpt(mut output) => {
                if output.truncated {
                    output.text.push_str("...");
                }
                output.text
            }
        }
    }
}

/// Matches the old Python excerpt normalization:
/// trim raw boundary newlines, strip each line, collapse newline runs, then
/// take `limit` Unicode characters and append "..." only if more text exists.
#[derive(Debug)]
pub(super) struct Excerpt {
    text: String,
    limit: usize,
    chars: usize,
    truncated: bool,
    pending_space: String,
    pending_space_chars: usize,
    pending_newline: bool,
    started: bool,
    line_has_text: bool,
    ends_with_newline: bool,
}

impl Excerpt {
    fn new(limit: usize) -> Self {
        Self {
            text: String::new(),
            limit,
            chars: 0,
            truncated: false,
            pending_space: String::new(),
            pending_space_chars: 0,
            pending_newline: false,
            started: false,
            line_has_text: false,
            ends_with_newline: false,
        }
    }

    fn emit(&mut self, ch: char) {
        if self.chars < self.limit {
            self.text.push(ch);
            self.chars += 1;
        } else {
            self.truncated = true;
        }
    }

    fn push(&mut self, ch: char) {
        if self.truncated {
            return;
        }
        self.ends_with_newline = ch == '\n';
        if ch == '\n' {
            // Ignore leading raw newlines and defer trailing ones.
            self.pending_newline = self.started;
            self.pending_space.clear();
            self.pending_space_chars = 0;
            self.line_has_text = false;
            return;
        }

        self.started = true;
        if self.pending_newline {
            if !self.text.ends_with('\n') {
                self.emit('\n');
            }
            self.pending_newline = false;
            if self.truncated {
                return;
            }
        }

        // Python str.strip() also treats these four control characters as space.
        if ch.is_whitespace() || matches!(ch, '\u{1c}'..='\u{1f}') {
            if self.line_has_text
                && self.pending_space_chars
                    < self.limit.saturating_sub(self.chars).saturating_add(1)
            {
                self.pending_space.push(ch);
                self.pending_space_chars += 1;
            }
            return;
        }

        // Whitespace only counts when followed by text on the same line.
        let pending = std::mem::take(&mut self.pending_space);
        self.pending_space_chars = 0;
        for space in pending.chars() {
            self.emit(space);
            if self.truncated {
                return;
            }
        }
        self.emit(ch);
        self.line_has_text = true;
    }
}

#[cfg(test)]
mod tests {
    use super::TextOutput;
    use proptest::prelude::*;

    fn excerpt(text: &str, limit: usize) -> String {
        let mut output = TextOutput::new(Some(limit));
        output.push_str(text);
        output.finish()
    }

    fn reference(text: &str, limit: usize) -> String {
        let normalized = text
            .trim_matches('\n')
            .split('\n')
            .map(|line| {
                line.trim_matches(|ch: char| {
                    ch.is_whitespace() || matches!(ch, '\u{1c}'..='\u{1f}')
                })
            })
            .collect::<Vec<_>>()
            .join("\n");
        let normalized = regex::Regex::new("\n+")
            .unwrap()
            .replace_all(&normalized, "\n")
            .into_owned();
        let mut result: String = normalized.chars().take(limit).collect();
        if normalized.chars().count() > limit {
            result.push_str("...");
        }
        result
    }

    #[test]
    fn unicode_boundaries_and_whitespace() {
        assert_eq!(excerpt("Привет🙂", 6), "Привет...");
        assert_eq!(excerpt("Привет🙂", 7), "Привет🙂");
        assert_eq!(excerpt("\n \nА \t Б\n\nВ\n \n", 100), "\nА \t Б\nВ\n");
        assert_eq!(excerpt("А \t\n\n", 1), "А");
        assert_eq!(excerpt("А \t\n \n", 1), "А...");
        assert_eq!(excerpt("А  Б", 2), "А ...");
        assert_eq!(excerpt(" \t\n", 0), "");
        assert_eq!(excerpt("А", 0), "...");
    }

    #[test]
    fn stops_only_after_confirming_overflow() {
        let mut output = TextOutput::new(Some(3));
        output.push_str("абв \t");
        assert!(!output.is_full());
        output.push_str("г");
        assert!(output.is_full());
        assert_eq!(output.finish(), "абв...");
    }

    proptest! {
        #[test]
        fn matches_full_text_normalization(
            chars in prop::collection::vec(
                prop_oneof![
                    any::<char>(),
                    prop::sample::select(vec![' ', '\n', '\t', '\r', '\u{a0}', '\u{1c}']),
                ],
                0..600,
            ),
            limit in 0usize..100,
        ) {
            let text: String = chars.into_iter().collect();
            prop_assert_eq!(excerpt(&text, limit), reference(&text, limit));
        }
    }
}
