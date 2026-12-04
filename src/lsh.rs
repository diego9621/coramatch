#![allow(dead_code)]
use rayon::prelude::*;
use rustc_hash::FxHashMap;

pub struct LshIndex {
    rows: usize,
    buckets: Vec<FxHashMap<u64, Vec<u32>>>,
}

fn band_hash(band: usize, salt: u64, rows: &[u64]) -> u64 {
    rows.iter().fold(band as u64 ^ salt, |acc, &x| {
        (acc ^ x).wrapping_mul(0x9E3779B97F4A7C15).rotate_left(29)
    })
}

impl LshIndex {
    pub fn new(num_perm: usize, bands: usize) -> Self {
        assert!(
            bands > 0 && num_perm % bands == 0,
            "num_perm must be divisible by bands"
        );
        Self {
            rows: num_perm / bands,
            buckets: (0..bands).map(|_| FxHashMap::default()).collect(),
        }
    }

    pub fn insert(&mut self, id: u32, sig: &[u64], salt: u64) {
        for (b, chunk) in sig.chunks(self.rows).enumerate() {
            self.buckets[b]
                .entry(band_hash(b, salt, chunk))
                .or_default()
                .push(id);
        }
    }

    pub fn insert_many(&mut self, start: u32, items: &[(&[u64], u64)]) {
        let rows = self.rows;
        self.buckets.par_iter_mut().enumerate().for_each(|(b, map)| {
            for (k, (sig, salt)) in items.iter().enumerate() {
                map.entry(band_hash(b, *salt, &sig[b * rows..(b + 1) * rows]))
                    .or_default()
                    .push(start + k as u32);
            }
        });
    }

    pub fn query(&self, sig: &[u64], salt: u64) -> Vec<u32> {
        let mut out = Vec::new();
        for (b, chunk) in sig.chunks(self.rows).enumerate() {
            if let Some(v) = self.buckets[b].get(&band_hash(b, salt, chunk)) {
                out.extend_from_slice(v);
            }
        }
        out.sort_unstable();
        out.dedup();
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::minhash::MinHasher;

    fn toks(v: &[(&str, f32)]) -> Vec<(String, f32)> {
        v.iter().map(|(t, w)| (t.to_string(), *w)).collect()
    }

    fn base() -> Vec<(&'static str, f32)> {
        vec![
            ("apple", 3.0),
            ("airpods pro", 3.5),
            ("usb c", 2.0),
            ("w1", 1.0),
            ("w2", 1.0),
            ("w3", 1.0),
            ("w4", 1.0),
            ("w5", 1.0),
            ("w6", 1.0),
        ]
    }

    #[test]
    fn finds_itself_and_near_duplicate() {
        let h = MinHasher::new(128, 42);
        let mut idx = LshIndex::new(128, 32);
        let a = h.signature(&toks(&base()));
        let mut v = base();
        v[8] = ("w7", 1.0);
        let b = h.signature(&toks(&v));
        idx.insert(0, &a, 0);
        assert_eq!(idx.query(&a, 0), vec![0]);
        assert_eq!(idx.query(&b, 0), vec![0]);
    }

    #[test]
    fn skips_dissimilar() {
        let h = MinHasher::new(128, 42);
        let mut idx = LshIndex::new(128, 32);
        idx.insert(0, &h.signature(&toks(&base())), 0);
        let other = h.signature(&toks(&[
            ("samsung", 3.0),
            ("galaxy s24", 3.5),
            ("w1", 1.0),
            ("x1", 1.0),
            ("x2", 1.0),
            ("x3", 1.0),
            ("x4", 1.0),
            ("x5", 1.0),
        ]));
        assert!(idx.query(&other, 0).is_empty());
    }

    #[test]
    fn dedups_ids_across_bands() {
        let h = MinHasher::new(128, 42);
        let mut idx = LshIndex::new(128, 16);
        let s = h.signature(&toks(&base()));
        idx.insert(7, &s, 0);
        idx.insert(3, &s, 0);
        assert_eq!(idx.query(&s, 0), vec![3, 7]);
    }

    #[test]
    fn insert_many_matches_sequential() {
        let h = MinHasher::new(128, 42);
        let sigs: Vec<Vec<u64>> = (0..20)
            .map(|i| h.signature(&toks(&[("a", 1.0), (&format!("t{}", i % 5), 1.0), (&format!("u{i}"), 1.0)])))
            .collect();
        let (mut one, mut many) = (LshIndex::new(128, 32), LshIndex::new(128, 32));
        for (i, s) in sigs.iter().enumerate() {
            one.insert(i as u32, s, (i % 2) as u64);
        }
        let items: Vec<(&[u64], u64)> = sigs.iter().enumerate().map(|(i, s)| (s.as_slice(), (i % 2) as u64)).collect();
        many.insert_many(0, &items);
        for (i, s) in sigs.iter().enumerate() {
            assert_eq!(one.query(s, (i % 2) as u64), many.query(s, (i % 2) as u64));
        }
    }

    #[test]
    fn salt_separates_buckets() {
        let h = MinHasher::new(128, 42);
        let mut idx = LshIndex::new(128, 32);
        let s = h.signature(&toks(&base()));
        idx.insert(0, &s, 1);
        assert!(idx.query(&s, 2).is_empty());
        assert_eq!(idx.query(&s, 1), vec![0]);
    }
}
