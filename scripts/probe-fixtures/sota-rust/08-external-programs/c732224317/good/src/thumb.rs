use std::{io, process::Command};

pub fn thumbnail(upload: &str) -> io::Result<bool> {
    let status = Command::new("/usr/bin/convert").arg("--").arg(upload).arg("thumb.png").status()?;
    Ok(status.success())
}
