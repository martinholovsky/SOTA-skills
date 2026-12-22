use std::{fs, io, thread};

pub fn total(parts: Vec<String>) -> io::Result<String> {
    let sum = thread::spawn(|| 1 + 1).join();
    fs::write("total.txt", format!("{sum:?}"))?;
    Ok(parts.join(","))
}
