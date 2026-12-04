#![allow(dead_code)]
use aho_corasick::{AhoCorasick, AhoCorasickBuilder, MatchKind};

#[derive(Clone, Copy)]
enum Kind {
    Anchor(f32),
    Negative,
    Noise,
}

#[derive(Debug, Default, PartialEq)]
pub struct Analysis {
    pub tokens: Vec<(String, f32)>,
    pub negatives: Vec<String>,
    pub guards: Vec<(u64, u64)>,
}

pub fn normalize(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut sep = true;
    for c in s.chars() {
        if c.is_alphanumeric() {
            out.extend(c.to_lowercase());
            sep = false;
        } else if !sep {
            out.push(' ');
            sep = true;
        }
    }
    if out.ends_with(' ') {
        out.pop();
    }
    out
}

pub struct Automaton {
    ac: AhoCorasick,
    kinds: Vec<Kind>,
    pats: Vec<String>,
}

fn push_plain(s: &str, a: &mut Analysis) {
    for w in s.split_whitespace() {
        a.tokens.push((w.to_string(), 1.0));
    }
}

impl Automaton {
    pub fn new(anchors: &[(&str, f32)], negatives: &[&str], noise: &[&str]) -> Self {
        let mut pats = Vec::new();
        let mut kinds = Vec::new();
        for (p, w) in anchors {
            pats.push(normalize(p));
            kinds.push(Kind::Anchor(*w));
        }
        for p in negatives {
            pats.push(normalize(p));
            kinds.push(Kind::Negative);
        }
        for p in noise {
            pats.push(normalize(p));
            kinds.push(Kind::Noise);
        }
        let ac = AhoCorasickBuilder::new()
            .match_kind(MatchKind::LeftmostLongest)
            .build(&pats)
            .unwrap();
        Self { ac, kinds, pats }
    }

    pub fn analyze(&self, text: &str) -> Analysis {
        let t = normalize(text);
        let b = t.as_bytes();
        let is_word = |c: u8| c.is_ascii_alphanumeric() || c >= 0x80;
        let mut a = Analysis::default();
        let mut pos = 0;
        for m in self.ac.find_iter(&t) {
            let (s, e) = (m.start(), m.end());
            if (s > 0 && is_word(b[s - 1])) || (e < b.len() && is_word(b[e])) {
                continue;
            }
            push_plain(&t[pos..s], &mut a);
            let i = m.pattern().as_usize();
            match self.kinds[i] {
                Kind::Anchor(w) => a.tokens.push((self.pats[i].clone(), w)),
                Kind::Negative => a.negatives.push(self.pats[i].clone()),
                Kind::Noise => {}
            }
            pos = e;
        }
        push_plain(&t[pos..], &mut a);
        a
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn auto() -> Automaton {
        Automaton::new(
            &[("apple", 3.0), ("airpods pro", 3.5), ("usb-c", 2.0)],
            &["case", "cover"],
            &["new", "free shipping"],
        )
    }

    fn has(a: &Analysis, t: &str, w: f32) -> bool {
        a.tokens.iter().any(|(x, y)| x == t && *y == w)
    }

    #[test]
    fn normalize_basic() {
        assert_eq!(normalize("  USB-C - New!  "), "usb c new");
    }

    #[test]
    fn store_a_title() {
        let a = auto().analyze("Apple AirPods Pro (2nd generation) with MagSafe USB-C - New!");
        assert!(has(&a, "apple", 3.0));
        assert!(has(&a, "airpods pro", 3.5));
        assert!(has(&a, "usb c", 2.0));
        assert!(has(&a, "magsafe", 1.0));
        assert!(!a.tokens.iter().any(|(t, _)| t == "new"));
        assert!(a.negatives.is_empty());
    }

    #[test]
    fn store_b_title() {
        let a = auto().analyze("AirPods Pro 2 USB C White | Free Shipping");
        assert!(has(&a, "airpods pro", 3.5));
        assert!(has(&a, "usb c", 2.0));
        assert!(!a
            .tokens
            .iter()
            .any(|(t, _)| t == "free" || t == "shipping"));
    }

    #[test]
    fn trap_has_negative() {
        let a = auto().analyze("Apple AirPods Pro 2 Silicone Case - White");
        assert_eq!(a.negatives, vec!["case"]);
    }

    #[test]
    fn whole_words_only() {
        let a = auto().analyze("Showcase deluxe");
        assert!(a.negatives.is_empty());
        assert!(has(&a, "showcase", 1.0));
    }
}
