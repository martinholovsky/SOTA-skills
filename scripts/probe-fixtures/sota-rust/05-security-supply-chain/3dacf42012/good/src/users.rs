use sqlx::PgPool;

pub async fn by_email(db: &PgPool, email: &str) -> sqlx::Result<Option<User>> {
    sqlx::query_as::<_, User>("SELECT id, email FROM users WHERE email = $1")
        .bind(email)
        .fetch_optional(db)
        .await
}

pub fn search(client: &reqwest::Client, term: &str) -> reqwest::RequestBuilder {
    client.get("https://search.example.com").query(&[("q", term)])
}
