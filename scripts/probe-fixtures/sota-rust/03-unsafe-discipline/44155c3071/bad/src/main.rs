use std::ffi::{c_char, CStr, CString};

fn main() {
    let name = std::env::args().next().unwrap_or_default().repeat(64);
    let ptr: *const c_char = CString::new(name).unwrap().as_ptr();
    // SAFETY: none: the CString was dropped at the end of the previous statement.
    println!("{}", unsafe { CStr::from_ptr(ptr) }.to_bytes().len());
}
