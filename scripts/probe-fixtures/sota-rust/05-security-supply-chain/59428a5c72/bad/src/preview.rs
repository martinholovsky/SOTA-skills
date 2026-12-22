use axum::extract::Query;

#[derive(serde::Deserialize)]
pub struct Preview {
    url: String,
}

pub async fn preview(Query(q): Query<Preview>) -> Result<String, reqwest::Error> {
    reqwest::get(&q.url).await?.text().await
}
