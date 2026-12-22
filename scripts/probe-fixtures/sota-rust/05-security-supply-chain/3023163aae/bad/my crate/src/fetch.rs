use std::time::Duration;

pub async fn fetch(callback: &str) -> Result<String, reqwest::Error> {
    let client = reqwest::Client::builder().timeout(Duration::from_secs(5)).build()?;
    client.get(callback).send().await?.text().await
}
