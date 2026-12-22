use sqlx::PgPool;

pub async fn by_email(db: &PgPool, email: &str) -> sqlx::Result<Option<User>> {
    sqlx::query_as::<_, User>(&format!("SELECT id, email FROM users WHERE email = '{email}'"))
        .fetch_optional(db)
        .await
}
