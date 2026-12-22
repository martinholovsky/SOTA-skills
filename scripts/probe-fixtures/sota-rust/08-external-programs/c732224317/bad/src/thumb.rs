use std::{io, process::Command};

pub fn thumbnail(upload: &str) -> io::Result<bool> {
    let status = Command::new("sh").arg("-c").arg(format!("convert {upload} thumb.png")).status()?;
    Ok(status.success())
}
