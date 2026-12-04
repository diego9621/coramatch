#![allow(dead_code)]
use crate::automaton::normalize;
use aho_corasick::{AhoCorasick, AhoCorasickBuilder, MatchKind};
use rustc_hash::FxHashMap;

#[derive(Debug, Clone, PartialEq)]
pub struct Entity {
    pub slot: u32,
    pub value: String,
}

#[derive(Debug, Default, PartialEq)]
pub struct Parsed {
    pub entities: Vec<Entity>,
    pub rest: Vec<String>,
}

pub type Entry = (String, Vec<String>);
pub type SlotDef = (String, Vec<Entry>);

pub struct Parser {
    ac: AhoCorasick,
    target: Vec<(u32, String)>,
    names: Vec<String>,
    units: FxHashMap<String, u32>,
}

fn slot_id(names: &mut Vec<String>, name: &str) -> u32 {
    if let Some(i) = names.iter().position(|n| n == name) {
        return i as u32;
    }
    names.push(name.to_string());
    (names.len() - 1) as u32
}

impl Parser {
    pub fn new(slots: &[SlotDef], units: &[(String, Vec<String>)]) -> Self {
        let mut names = Vec::new();
        let (mut pats, mut target) = (Vec::new(), Vec::new());
        for (slot, entries) in slots {
            let id = slot_id(&mut names, slot);
            for (canon, aliases) in entries {
                let c = normalize(canon);
                for p in std::iter::once(canon).chain(aliases.iter()) {
                    let p = normalize(p);
                    if !p.is_empty() {
                        pats.push(p);
                        target.push((id, c.clone()));
                    }
                }
            }
        }
        let mut um = FxHashMap::default();
        for (slot, us) in units {
            let id = slot_id(&mut names, slot);
            for u in us {
                let u = normalize(u);
                if !u.is_empty() {
                    um.insert(u, id);
                }
            }
        }
        let ac = AhoCorasickBuilder::new()
            .match_kind(MatchKind::LeftmostLongest)
            .build(&pats)
            .unwrap();
        Self {
            ac,
            target,
            names,
            units: um,
        }
    }

    pub fn slot_name(&self, i: u32) -> &str {
        &self.names[i as usize]
    }

    pub fn slot_count(&self) -> usize {
        self.names.len()
    }

    fn rest_tokens(&self, s: &str, out: &mut Parsed) {
        let mut it = s.split_whitespace().peekable();
        while let Some(tok) = it.next() {
            if let Some(i) = tok.find(|c: char| !c.is_ascii_digit()) {
                if i > 0 {
                    if let Some(&slot) = self.units.get(&tok[i..]) {
                        out.entities.push(Entity {
                            slot,
                            value: tok.to_string(),
                        });
                        continue;
                    }
                }
            } else if let Some(&nx) = it.peek() {
                if let Some(&slot) = self.units.get(nx) {
                    out.entities.push(Entity {
                        slot,
                        value: format!("{tok}{nx}"),
                    });
                    it.next();
                    continue;
                }
            }
            out.rest.push(tok.to_string());
        }
    }

    pub fn parse(&self, text: &str) -> Parsed {
        let t = normalize(text);
        let b = t.as_bytes();
        let is_word = |c: u8| c.is_ascii_alphanumeric() || c >= 0x80;
        let mut out = Parsed::default();
        let mut pos = 0;
        for m in self.ac.find_iter(&t) {
            let (s, e) = (m.start(), m.end());
            if (s > 0 && is_word(b[s - 1])) || (e < b.len() && is_word(b[e])) {
                continue;
            }
            self.rest_tokens(&t[pos..s], &mut out);
            let (slot, val) = &self.target[m.pattern().as_usize()];
            out.entities.push(Entity {
                slot: *slot,
                value: val.clone(),
            });
            pos = e;
        }
        self.rest_tokens(&t[pos..], &mut out);
        out
    }

    pub fn parse_named(&self, text: &str) -> (Vec<(String, String)>, Vec<String>) {
        let p = self.parse(text);
        let ents = p
            .entities
            .into_iter()
            .map(|e| (self.names[e.slot as usize].clone(), e.value))
            .collect();
        (ents, p.rest)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn e(c: &str, a: &[&str]) -> Entry {
        (c.to_string(), a.iter().map(|x| x.to_string()).collect())
    }

    fn s(name: &str, es: Vec<Entry>) -> SlotDef {
        (name.to_string(), es)
    }

    fn parser() -> Parser {
        let slots = vec![
            s("brand", vec![e("apple", &[]), e("samsung", &[])]),
            s("color", vec![e("red", &["crimson"]), e("black", &["jet"])]),
            s(
                "category",
                vec![
                    e("case", &["cover"]),
                    e("lamp", &["lamps"]),
                    e("floor lamp", &["floor lamps"]),
                ],
            ),
        ];
        let units = vec![
            ("length".to_string(), vec!["cm".to_string()]),
            ("storage".to_string(), vec!["gb".to_string()]),
        ];
        Parser::new(&slots, &units)
    }

    fn pairs(v: &[(&str, &str)]) -> Vec<(String, String)> {
        v.iter()
            .map(|(a, b)| (a.to_string(), b.to_string()))
            .collect()
    }

    fn strs(v: &[&str]) -> Vec<String> {
        v.iter().map(|x| x.to_string()).collect()
    }

    #[test]
    fn phone_title() {
        let (en, rest) = parser().parse_named("Apple iPhone 15 256 GB Crimson - New");
        assert_eq!(
            en,
            pairs(&[("brand", "apple"), ("storage", "256gb"), ("color", "red")])
        );
        assert_eq!(rest, strs(&["iphone", "15", "new"]));
    }

    #[test]
    fn alias_and_longest_match() {
        let (en, rest) = parser().parse_named("Floor Lamps Aura Crimson 60cm");
        assert_eq!(
            en,
            pairs(&[
                ("category", "floor lamp"),
                ("color", "red"),
                ("length", "60cm")
            ])
        );
        assert_eq!(rest, strs(&["aura"]));
    }

    #[test]
    fn whole_words_only() {
        let (en, rest) = parser().parse_named("Showcase deluxe");
        assert!(en.is_empty());
        assert_eq!(rest, strs(&["showcase", "deluxe"]));
    }

    #[test]
    fn bare_numbers_stay_in_rest() {
        let (en, rest) = parser().parse_named("Garland 10");
        assert!(en.is_empty());
        assert_eq!(rest, strs(&["garland", "10"]));
    }
}
