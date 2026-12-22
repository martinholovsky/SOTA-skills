use std::{fs, io, path::Path};

pub fn download(root: &Path, name: &str) -> io::Result<Vec<u8>> {
    let root = root.canonicalize()?;
    let file = root.join(name).canonicalize()?;
    if !file.starts_with(&root) {
        return Err(io::Error::from(io::ErrorKind::PermissionDenied));
    }
    fs::read(file)
}
