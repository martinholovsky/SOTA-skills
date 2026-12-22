use axum::extract::{Path, State};

pub async fn invoice(
    user: AuthUser,
    State(db): State<sqlx::PgPool>,
    Path(id): Path<i64>,
) -> Result<Json<Invoice>, Error> {
    let row = sqlx::query_as("SELECT id, total_cents FROM invoices WHERE id = $1 AND owner_id = $2")
        .bind(id)
        .bind(user.id)
        .fetch_one(&db)
        .await?;
    Ok(Json(row))
}
