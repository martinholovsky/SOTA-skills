use std::{fs, io, path::Path};

// Canonicalises and never compares with the root: still a traversal.
pub fn download(root: &Path, name: &str) -> io::Result<Vec<u8>> {
    fs::read(root.join(name).canonicalize()?)
}
