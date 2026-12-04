use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rayon::prelude::*;

mod automaton;
mod lsh;
mod matcher;
mod minhash;
mod parser;

use matcher::{Engine, Policy};

#[pyclass]
struct Core {
    inner: Engine,
}

#[pymethods]
impl Core {
    #[new]
    #[pyo3(signature = (anchors, negatives, noise, threshold=0.85, num_perm=128, bands=16, neg_penalty=0.0, spec_penalty=0.0, idf=false, slots=None, units=None, policies=None))]
    fn new(
        anchors: Vec<(String, f32)>,
        negatives: Vec<String>,
        noise: Vec<String>,
        threshold: f32,
        num_perm: usize,
        bands: usize,
        neg_penalty: f32,
        spec_penalty: f32,
        idf: bool,
        slots: Option<Vec<(String, Vec<(String, Vec<String>)>)>>,
        units: Option<Vec<(String, Vec<String>)>>,
        policies: Option<Vec<(String, String)>>,
    ) -> PyResult<Self> {
        if bands == 0 || num_perm % bands != 0 {
            return Err(PyValueError::new_err("num_perm must be divisible by bands"));
        }
        let a: Vec<(&str, f32)> = anchors.iter().map(|(s, w)| (s.as_str(), *w)).collect();
        let n: Vec<&str> = negatives.iter().map(String::as_str).collect();
        let z: Vec<&str> = noise.iter().map(String::as_str).collect();
        let mut inner = Engine::new(&a, &n, &z, threshold, num_perm, bands, neg_penalty, spec_penalty, idf);
        if slots.is_some() || units.is_some() {
            let parser = parser::Parser::new(&slots.unwrap_or_default(), &units.unwrap_or_default());
            let mut pol = Vec::new();
            for (name, p) in policies.unwrap_or_default() {
                let p = Policy::parse(&p).ok_or_else(|| PyValueError::new_err(format!("unknown policy: {p}")))?;
                pol.push((name, p));
            }
            inner = inner.with_slots(parser, &pol);
        }
        Ok(Self { inner })
    }

    fn index(&mut self, py: Python<'_>, texts: Vec<String>) {
        py.detach(|| self.inner.index(&texts));
    }

    fn match_batch(&self, py: Python<'_>, texts: Vec<String>) -> Vec<(u32, u32, f32)> {
        py.detach(|| self.inner.match_batch(&texts))
    }

    fn deduplicate(&self, py: Python<'_>, texts: Vec<String>) -> Vec<(u32, u32, f32)> {
        py.detach(|| self.inner.deduplicate(&texts))
    }
}

type Parsed = (Vec<(String, String)>, Vec<String>);

#[pyclass(name = "Parser")]
struct ParserPy {
    inner: parser::Parser,
}

#[pymethods]
impl ParserPy {
    #[new]
    #[pyo3(signature = (slots, units=Vec::new()))]
    fn new(
        slots: Vec<(String, Vec<(String, Vec<String>)>)>,
        units: Vec<(String, Vec<String>)>,
    ) -> Self {
        Self {
            inner: parser::Parser::new(&slots, &units),
        }
    }

    fn parse(&self, text: &str) -> Parsed {
        self.inner.parse_named(text)
    }

    fn parse_batch(&self, py: Python<'_>, texts: Vec<String>) -> Vec<Parsed> {
        py.detach(|| {
            texts
                .par_iter()
                .map(|t| self.inner.parse_named(t))
                .collect()
        })
    }
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Core>()?;
    m.add_class::<ParserPy>()?;
    Ok(())
}
