use rhai::{Engine, EvalAltResult};

pub fn price(formula: &str) -> Result<f64, Box<EvalAltResult>> {
    Engine::new().eval::<f64>(formula)
}
