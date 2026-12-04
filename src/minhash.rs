#![allow(dead_code)]
use xxhash_rust::xxh3::xxh3_64_with_seed;

const SCALE: f32 = 2.0;

pub struct MinHasher {
    a: Vec<u64>,
    b: Vec<u64>,
}

fn splitmix(s: &mut u64) -> u64 {
    *s = s.wrapping_add(0x9E3779B97F4A7C15);
    let mut z = *s;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
    z ^ (z >> 31)
}

impl MinHasher {
    pub fn new(num_perm: usize, seed: u64) -> Self {
        let mut s = seed;
        let a = (0..num_perm).map(|_| splitmix(&mut s) | 1).collect();
        let b = (0..num_perm).map(|_| splitmix(&mut s)).collect();
        Self { a, b }
    }

    pub fn num_perm(&self) -> usize {
        self.a.len()
    }

    pub fn signature(&self, tokens: &[(String, f32)]) -> Vec<u64> {
        let mut sig = vec![u64::MAX; self.a.len()];
        for (t, w) in tokens {
            let reps = ((w * SCALE).round() as u64).max(1);
            for i in 0..reps {
                let h = xxh3_64_with_seed(t.as_bytes(), i);
                for (j, s) in sig.iter_mut().enumerate() {
                    let v = self.a[j].wrapping_mul(h).wrapping_add(self.b[j]);
                    if v < *s {
                        *s = v;
                    }
                }
            }
        }
        sig
    }
}

pub fn estimate(a: &[u64], b: &[u64]) -> f32 {
    let eq = a.iter().zip(b).filter(|(x, y)| x == y).count();
    eq as f32 / a.len() as f32
}

#[cfg(test)]
mod tests {
    use super::*;

    fn toks(v: &[(&str, f32)]) -> Vec<(String, f32)> {
        v.iter().map(|(t, w)| (t.to_string(), *w)).collect()
    }

    #[test]
    fn deterministic_and_identical() {
        let h = MinHasher::new(128, 42);
        let t = toks(&[("apple", 3.0), ("pro", 1.0)]);
        let (s1, s2) = (h.signature(&t), h.signature(&t));
        assert_eq!(s1, s2);
        assert_eq!(estimate(&s1, &s2), 1.0);
    }

    #[test]
    fn disjoint_is_near_zero() {
        let h = MinHasher::new(256, 42);
        let a = h.signature(&toks(&[("a", 1.0), ("b", 1.0)]));
        let b = h.signature(&toks(&[("c", 1.0), ("d", 1.0)]));
        assert!(estimate(&a, &b) < 0.05);
    }

    #[test]
    fn weighted_jaccard_estimate() {
        let h = MinHasher::new(512, 42);
        let a = h.signature(&toks(&[("x", 3.0), ("y", 1.0)]));
        let b = h.signature(&toks(&[("x", 3.0), ("z", 1.0)]));
        let e = estimate(&a, &b);
        assert!((e - 0.6).abs() < 0.1, "estimate {e}");
    }

    #[test]
    fn anchor_weight_dominates() {
        let h = MinHasher::new(512, 42);
        let base = h.signature(&toks(&[("airpods pro", 3.5), ("white", 1.0)]));
        let same_anchor = h.signature(&toks(&[("airpods pro", 3.5), ("black", 1.0)]));
        let same_plain = h.signature(&toks(&[("max", 3.5), ("white", 1.0)]));
        assert!(estimate(&base, &same_anchor) > estimate(&base, &same_plain));
    }
}
