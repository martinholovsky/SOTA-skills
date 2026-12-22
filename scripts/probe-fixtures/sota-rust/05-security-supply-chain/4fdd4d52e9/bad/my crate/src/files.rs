use std::{fs, io, path::Path};

pub fn download(root: &Path, name: &str) -> io::Result<Vec<u8>> {
    fs::read(root.join(name))
}
