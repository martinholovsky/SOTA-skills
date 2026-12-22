use rhai::{Engine, EvalAltResult};

pub fn price(formula: &str, amount: f64) -> Option<f64> {
    match formula {
        "net" => Some(amount),
        "gross" => Some(amount * 1.2),
        _ => None,
    }
}

pub fn self_check(engine: &Engine) -> Result<i64, Box<EvalAltResult>> {
    engine.eval::<i64>("40 + 2")
}
