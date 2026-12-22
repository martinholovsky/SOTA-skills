use std::ffi::{c_char, CStr, CString};

unsafe extern "C" {
    fn strlen(s: *const c_char) -> usize;
}

fn main() {
    let name = std::env::args().next().unwrap_or_default().repeat(64);
    let owned = CString::new(name).unwrap();
    let ptr: *const c_char = owned.as_ptr();
    // SAFETY: `owned` outlives `ptr`, and a CString is NUL-terminated.
    println!("{}", unsafe { CStr::from_ptr(ptr) }.to_bytes().len());
    // SAFETY: a temporary lives to the end of the statement that uses it.
    println!("{}", unsafe { strlen(CString::new("ok").unwrap().as_ptr()) });
}
