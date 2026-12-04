#![allow(dead_code)]
use crate::{
    automaton::{Analysis, Automaton},
    lsh::LshIndex,
    minhash::MinHasher,
    parser::Parser,
};
use rayon::prelude::*;
use rustc_hash::FxHashMap;
use std::cmp::Ordering::*;
use xxhash_rust::xxh3::xxh3_64;

const IDF_MAX: f32 = 4.0;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Policy {
    Require,
    Guard,
    Ignore,
}

impl Policy {
    pub fn parse(s: &str) -> Option<Self> {
        match s {
            "require" => Some(Policy::Require),
            "guard" => Some(Policy::Guard),
            "ignore" => Some(Policy::Ignore),
            _ => None,
        }
    }
}

struct SlotCfg {
    parser: Parser,
    policy: Vec<Policy>,
}

impl SlotCfg {
    fn analyze(&self, text: &str) -> Analysis {
        let p = self.parser.parse(text);
        let mut a = Analysis::default();
        a.tokens = p.rest.into_iter().map(|t| (t, 1.0)).collect();
        let mut req = Vec::new();
        for e in p.entities {
            match self.policy[e.slot as usize] {
                Policy::Ignore => {}
                Policy::Require => {
                    a.negatives.push(format!("{}:{}", e.slot, e.value));
                    req.push((format!("~{}", e.value), 1.0));
                }
                Policy::Guard => a
                    .guards
                    .push((xxh3_64(&e.slot.to_le_bytes()), xxh3_64(e.value.as_bytes()))),
            }
        }
        if a.tokens.is_empty() {
            a.tokens = req;
        }
        a
    }
}

struct Item {
    toks: Vec<(u64, f32)>,
    neg: Vec<u64>,
    spec: Vec<(u64, u64)>,
    salt: u64,
}

struct Idf {
    df: FxHashMap<u64, u32>,
    n: usize,
}

impl Idf {
    fn build(an: &[Analysis]) -> Option<Self> {
        if an.len() < 2 {
            return None;
        }
        let mut df: FxHashMap<u64, u32> = FxHashMap::default();
        for a in an {
            let mut seen: Vec<u64> = a
                .tokens
                .iter()
                .filter(|(_, w)| *w == 1.0)
                .map(|(t, _)| xxh3_64(t.as_bytes()))
                .collect();
            seen.sort_unstable();
            seen.dedup();
            for h in seen {
                *df.entry(h).or_insert(0) += 1;
            }
        }
        Some(Self { df, n: an.len() })
    }

    fn weight(&self, tok: &str) -> f32 {
        let d = self.df.get(&xxh3_64(tok.as_bytes())).copied().unwrap_or(1) as f32;
        let n = self.n as f32;
        (IDF_MAX * (n / d).ln() / n.ln()).max(0.05)
    }
}

fn salt_of(neg: &[u64]) -> u64 {
    neg.iter()
        .fold(0, |a, &x| (a ^ x).wrapping_mul(0x9E3779B97F4A7C15).rotate_left(17))
}

fn hashed(tokens: &[(String, f32)]) -> Vec<(u64, f32)> {
    let mut v: Vec<_> = tokens
        .iter()
        .map(|(t, w)| (xxh3_64(t.as_bytes()), *w))
        .collect();
    v.sort_unstable_by(|a, b| a.0.cmp(&b.0).then(b.1.total_cmp(&a.1)));
    v.dedup_by_key(|x| x.0);
    v
}

fn spec_of(tokens: &[(String, f32)]) -> Vec<(u64, u64)> {
    let mut v = Vec::new();
    for (t, _) in tokens {
        let b = t.as_bytes();
        if !(b.iter().any(u8::is_ascii_digit) && b.iter().any(u8::is_ascii_alphabetic)) {
            continue;
        }
        let mut shape = String::with_capacity(t.len());
        let mut prev = false;
        for c in t.chars() {
            if c.is_ascii_digit() {
                if !prev {
                    shape.push('#');
                }
                prev = true;
            } else {
                shape.push(c);
                prev = false;
            }
        }
        v.push((xxh3_64(shape.as_bytes()), xxh3_64(t.as_bytes())));
    }
    v.sort_unstable();
    v.dedup();
    v
}

fn spec_conflict(a: &[(u64, u64)], b: &[(u64, u64)]) -> bool {
    let (mut i, mut j) = (0, 0);
    while i < a.len() && j < b.len() {
        let (sa, sb) = (a[i].0, b[j].0);
        if sa < sb {
            while i < a.len() && a[i].0 == sa {
                i += 1;
            }
        } else if sa > sb {
            while j < b.len() && b[j].0 == sb {
                j += 1;
            }
        } else {
            let (i0, j0) = (i, j);
            while i < a.len() && a[i].0 == sa {
                i += 1;
            }
            while j < b.len() && b[j].0 == sa {
                j += 1;
            }
            if a[i0..i] != b[j0..j] {
                return true;
            }
        }
    }
    false
}

pub fn weighted_jaccard(a: &[(u64, f32)], b: &[(u64, f32)]) -> f32 {
    let (mut i, mut j, mut mn, mut mx) = (0, 0, 0f32, 0f32);
    while i < a.len() && j < b.len() {
        match a[i].0.cmp(&b[j].0) {
            Less => {
                mx += a[i].1;
                i += 1;
            }
            Greater => {
                mx += b[j].1;
                j += 1;
            }
            Equal => {
                mn += a[i].1.min(b[j].1);
                mx += a[i].1.max(b[j].1);
                i += 1;
                j += 1;
            }
        }
    }
    mx += a[i..].iter().map(|x| x.1).sum::<f32>() + b[j..].iter().map(|x| x.1).sum::<f32>();
    if mx == 0.0 {
        0.0
    } else {
        mn / mx
    }
}

pub struct Engine {
    auto: Automaton,
    slots: Option<SlotCfg>,
    hasher: MinHasher,
    lsh: LshIndex,
    items: Vec<Item>,
    idf: Option<Idf>,
    use_idf: bool,
    threshold: f32,
    neg_penalty: f32,
    spec_penalty: f32,
    num_perm: usize,
    bands: usize,
}

impl Engine {
    pub fn new(
        anchors: &[(&str, f32)],
        negatives: &[&str],
        noise: &[&str],
        threshold: f32,
        num_perm: usize,
        bands: usize,
        neg_penalty: f32,
        spec_penalty: f32,
        use_idf: bool,
    ) -> Self {
        Self {
            auto: Automaton::new(anchors, negatives, noise),
            slots: None,
            hasher: MinHasher::new(num_perm, 42),
            lsh: LshIndex::new(num_perm, bands),
            items: Vec::new(),
            idf: None,
            use_idf,
            threshold,
            neg_penalty,
            spec_penalty,
            num_perm,
            bands,
        }
    }

    pub fn with_slots(mut self, parser: Parser, policies: &[(String, Policy)]) -> Self {
        let mut policy = vec![Policy::Guard; parser.slot_count()];
        for (i, p) in policy.iter_mut().enumerate() {
            if let Some((_, pol)) = policies
                .iter()
                .find(|(n, _)| n == parser.slot_name(i as u32))
            {
                *p = *pol;
            }
        }
        self.slots = Some(SlotCfg { parser, policy });
        self
    }

    fn analyze(&self, text: &str) -> Analysis {
        match &self.slots {
            Some(s) => s.analyze(text),
            None => self.auto.analyze(text),
        }
    }

    fn finish(&self, a: Analysis, idf: Option<&Idf>) -> (Item, Vec<u64>) {
        let toks: Vec<(String, f32)> = match idf {
            Some(i) => a
                .tokens
                .into_iter()
                .map(|(t, w)| {
                    if w == 1.0 {
                        let w2 = i.weight(&t);
                        (t, w2)
                    } else {
                        (t, w)
                    }
                })
                .collect(),
            None => a.tokens,
        };
        let sig = self.hasher.signature(&toks);
        let mut neg: Vec<u64> = a.negatives.iter().map(|n| xxh3_64(n.as_bytes())).collect();
        neg.sort_unstable();
        neg.dedup();
        let mut spec = spec_of(&toks);
        spec.extend(a.guards.iter().copied());
        spec.sort_unstable();
        spec.dedup();
        let salt = if self.neg_penalty == 0.0 { salt_of(&neg) } else { 0 };
        (
            Item {
                toks: hashed(&toks),
                neg,
                spec,
                salt,
            },
            sig,
        )
    }

    fn score(&self, a: &Item, b: &Item) -> f32 {
        let mut s = weighted_jaccard(&a.toks, &b.toks);
        if a.neg != b.neg {
            s *= self.neg_penalty;
        }
        if spec_conflict(&a.spec, &b.spec) {
            s *= self.spec_penalty;
        }
        s
    }

    pub fn index(&mut self, texts: &[String]) {
        let an: Vec<Analysis> = texts.par_iter().map(|t| self.analyze(t)).collect();
        if self.use_idf && self.idf.is_none() && self.items.is_empty() {
            self.idf = Idf::build(&an);
        }
        let prepared: Vec<_> = {
            let me = &*self;
            an.into_par_iter()
                .map(|a| me.finish(a, me.idf.as_ref()))
                .collect()
        };
        let start = self.items.len() as u32;
        {
            let sigs: Vec<(&[u64], u64)> = prepared.iter().map(|(it, s)| (s.as_slice(), it.salt)).collect();
            self.lsh.insert_many(start, &sigs);
        }
        self.items.extend(prepared.into_iter().map(|(it, _)| it));
    }

    pub fn match_batch(&self, texts: &[String]) -> Vec<(u32, u32, f32)> {
        texts
            .par_iter()
            .enumerate()
            .flat_map_iter(|(qi, t)| {
                let (item, sig) = self.finish(self.analyze(t), self.idf.as_ref());
                self.lsh
                    .query(&sig, item.salt)
                    .into_iter()
                    .filter_map(|id| {
                        let s = self.score(&item, &self.items[id as usize]);
                        (s >= self.threshold).then_some((qi as u32, id, s))
                    })
                    .collect::<Vec<_>>()
            })
            .collect()
    }

    pub fn deduplicate(&self, texts: &[String]) -> Vec<(u32, u32, f32)> {
        use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
        let prof = std::env::var_os("CORAMATCH_PROFILE").is_some();
        let t0 = std::time::Instant::now();
        let an: Vec<Analysis> = texts.par_iter().map(|t| self.analyze(t)).collect();
        let t_an = t0.elapsed();
        let local = if self.use_idf { Idf::build(&an) } else { None };
        let prepared: Vec<_> = an
            .into_par_iter()
            .map(|a| self.finish(a, local.as_ref()))
            .collect();
        let t_fin = t0.elapsed();
        let mut lsh = LshIndex::new(self.num_perm, self.bands);
        {
            let sigs: Vec<(&[u64], u64)> = prepared.iter().map(|(it, s)| (s.as_slice(), it.salt)).collect();
            lsh.insert_many(0, &sigs);
        }
        let t_ins = t0.elapsed();
        let cand = AtomicUsize::new(0);
        let out: Vec<_> = prepared
            .par_iter()
            .enumerate()
            .flat_map_iter(|(i, (item, sig))| {
                let c = lsh.query(sig, item.salt);
                cand.fetch_add(c.len(), Relaxed);
                c.into_iter()
                    .filter(|&j| j as usize > i)
                    .filter_map(|j| {
                        let s = self.score(item, &prepared[j as usize].0);
                        (s >= self.threshold).then_some((i as u32, j, s))
                    })
                    .collect::<Vec<_>>()
            })
            .collect();
        if prof {
            eprintln!(
                "analyze {:?} | finish {:?} | lsh insert {:?} | query+verify {:?} | candidates {} pairs {}",
                t_an, t_fin - t_an, t_ins - t_fin, t0.elapsed() - t_ins, cand.load(Relaxed), out.len()
            );
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::SlotDef;

    const A: &str = "Apple AirPods Pro (2nd generation) with MagSafe USB-C - New!";
    const B: &str = "AirPods Pro 2 USB C White | Free Shipping";
    const T: &str = "Apple AirPods Pro 2 Silicone Case - White";

    fn engine(pen: f32) -> Engine {
        Engine::new(
            &[("apple", 3.0), ("airpods pro", 3.5), ("usb-c", 2.0)],
            &["case", "cover"],
            &["new", "free shipping"],
            0.3,
            128,
            64,
            pen,
            pen,
            false,
        )
    }

    fn idf_engine(use_idf: bool) -> Engine {
        Engine::new(&[], &[], &[], 0.3, 128, 64, 0.0, 0.0, use_idf)
    }

    fn s(v: &[&str]) -> Vec<String> {
        v.iter().map(|x| x.to_string()).collect()
    }

    fn e(c: &str, a: &[&str]) -> (String, Vec<String>) {
        (c.to_string(), a.iter().map(|x| x.to_string()).collect())
    }

    fn sd(slot: &str, es: Vec<(String, Vec<String>)>) -> SlotDef {
        (slot.to_string(), es)
    }

    #[test]
    fn jaccard_exact() {
        let r = weighted_jaccard(&[(1, 3.0), (2, 1.0)], &[(1, 3.0), (3, 1.0)]);
        assert!((r - 0.6).abs() < 1e-6);
    }

    #[test]
    fn batch_matches_b_to_a_not_trap() {
        let mut e = engine(0.0);
        e.index(&s(&[A, T]));
        let r = e.match_batch(&s(&[B]));
        assert!(r.iter().any(|&(q, i, sc)| q == 0 && i == 0 && sc >= 0.3));
        assert!(!r.iter().any(|&(_, i, _)| i == 1));
    }

    #[test]
    fn dedupe_pairs() {
        let r = engine(0.0).deduplicate(&s(&[A, B, T]));
        let has = |a, b| r.iter().any(|&(x, y, _)| x == a && y == b);
        assert!(has(0, 1));
        assert!(!has(0, 2));
        assert!(!has(1, 2));
    }

    #[test]
    fn without_negative_guard_trap_leaks() {
        let r = engine(1.0).deduplicate(&s(&[A, B, T]));
        assert!(r.iter().any(|&(x, y, _)| x == 0 && y == 2));
    }

    #[test]
    fn index_appends_ids() {
        let mut e = engine(0.0);
        e.index(&s(&[A]));
        e.index(&s(&[T]));
        let r = e.match_batch(&s(&[T]));
        assert!(r.iter().any(|&(_, i, sc)| i == 1 && sc > 0.99));
    }

    #[test]
    fn spec_guard() {
        let r = engine(0.0).deduplicate(&s(&[
            "Desk Lamp Aura 50cm",
            "Desk Lamp Aura 80cm",
            "Desk Lamp Aura",
            "Galaxy S24 256GB",
            "Galaxy S23 256GB",
        ]));
        let has = |a, b| r.iter().any(|&(x, y, _)| x == a && y == b);
        assert!(!has(0, 1) && has(0, 2) && has(1, 2));
        assert!(!has(3, 4));
        let soft = engine(1.0).deduplicate(&s(&["Desk Lamp Aura 50cm", "Desk Lamp Aura 80cm"]));
        assert!(soft.iter().any(|&(x, y, _)| x == 0 && y == 1));
    }

    #[test]
    fn idf_downweights_generic_tokens() {
        let mut t = s(&["alpha vara 50cm", "alpha varb 50cm", "alpha vara"]);
        t.extend(('a'..='t').map(|c| format!("alpha zz{c} 50cm")));
        let has = |r: &Vec<(u32, u32, f32)>, a, b| r.iter().any(|&(x, y, _)| x == a && y == b);
        let plain = idf_engine(false).deduplicate(&t);
        let idf = idf_engine(true).deduplicate(&t);
        assert!(has(&plain, 0, 1));
        assert!(!has(&idf, 0, 1));
        assert!(has(&idf, 0, 2));
    }

    #[test]
    fn slot_policies_on_cars() {
        let slots = vec![
            sd("category", vec![e("car", &[]), e("tyre", &["tire"])]),
            sd("color", vec![e("red", &[]), e("black", &[])]),
            sd("noise", vec![e("new", &[]), e("sale", &[])]),
        ];
        let units = vec![("power".to_string(), vec!["hp".to_string()])];
        let pol = vec![
            ("category".to_string(), Policy::Require),
            ("noise".to_string(), Policy::Ignore),
        ];
        let eng = Engine::new(&[], &[], &[], 0.3, 128, 64, 0.0, 0.0, false)
            .with_slots(Parser::new(&slots, &units), &pol);
        let r = eng.deduplicate(&s(&[
            "Golf 8 TDI Red 150hp Car",
            "Golf 8 TDI Car 150hp",
            "Golf 8 TDI Black 150hp Car",
            "Golf 8 TDI Red 190hp Car",
            "Golf 8 TDI Red 150hp Tyre Sale",
            "Golf 8 TDI Red 150hp Car New",
        ]));
        let has = |a, b| r.iter().any(|&(x, y, _)| x == a && y == b);
        assert!(has(0, 1));
        assert!(!has(0, 2));
        assert!(!has(0, 3));
        assert!(!has(0, 4));
        assert!(has(0, 5));
    }

    #[test]
    fn empty_rest_falls_back_to_required_slots() {
        let slots = vec![
            sd("category", vec![e("car", &[]), e("tyre", &[])]),
            sd("color", vec![e("red", &[])]),
        ];
        let units = vec![("power".to_string(), vec!["hp".to_string()])];
        let pol = vec![("category".to_string(), Policy::Require)];
        let eng = Engine::new(&[], &[], &[], 0.3, 128, 64, 0.0, 0.0, false)
            .with_slots(Parser::new(&slots, &units), &pol);
        let r = eng.deduplicate(&s(&[
            "Car 150hp",
            "Red Car 150hp",
            "Tyre 150hp",
            "Car 190hp",
        ]));
        let has = |a, b| r.iter().any(|&(x, y, _)| x == a && y == b);
        assert!(has(0, 1));
        assert!(!has(0, 2));
        assert!(!has(0, 3));
    }
}
