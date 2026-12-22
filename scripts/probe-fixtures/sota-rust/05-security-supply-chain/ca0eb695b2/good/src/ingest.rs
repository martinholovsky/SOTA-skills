use axum::{body::Bytes, extract::DefaultBodyLimit, routing::post, Router};

async fn ingest(body: Bytes) -> String {
    body.len().to_string()
}

pub fn app() -> Router {
    Router::new().route("/ingest", post(ingest)).layer(DefaultBodyLimit::max(8 * 1024 * 1024))
}
