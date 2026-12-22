use axum::extract::{Query, State};

#[derive(serde::Deserialize)]
pub struct Preview {
    source: String,
}

fn target(source: &str) -> Option<&'static str> {
    match source {
        "news" => Some("https://news.example.com/latest"),
        "docs" => Some("https://docs.example.com/latest"),
        _ => None,
    }
}

pub async fn preview(
    State(client): State<reqwest::Client>,
    Query(q): Query<Preview>,
) -> Result<String, Error> {
    let url = target(&q.source).ok_or(Error::UnknownSource)?;
    Ok(client.get(url).send().await?.text().await?)
}
