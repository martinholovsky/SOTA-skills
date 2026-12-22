use std::sync::Arc;
use std::time::Duration;

use crate::resolver::{refuse_unsafe_literal, PublicOnly};

pub async fn fetch(callback: &str) -> Result<String, Error> {
    let url = url::Url::parse(callback)?;
    refuse_unsafe_literal(&url)?;
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(5))
        .dns_resolver(Arc::new(PublicOnly))
        .redirect(reqwest::redirect::Policy::none())
        .no_proxy()
        .build()?;
    Ok(client.get(url).send().await?.text().await?)
}
