pub async fn country(db: &sqlx::PgPool, id: i64) -> sqlx::Result<Country> {
    // Reference data with no owner.
    sqlx::query_as("SELECT id, name FROM countries WHERE id = $1").bind(id).fetch_one(db).await
}
