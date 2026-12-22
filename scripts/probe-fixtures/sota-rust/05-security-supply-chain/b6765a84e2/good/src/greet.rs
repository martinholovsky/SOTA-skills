use askama::Template;
use axum::response::Html;

#[derive(Template)]
#[template(path = "greet.html")]
struct GreetPage<'a> {
    name: &'a str,
}

pub fn greet(name: &str) -> Result<Html<String>, askama::Error> {
    Ok(Html(GreetPage { name }.render()?))
}
