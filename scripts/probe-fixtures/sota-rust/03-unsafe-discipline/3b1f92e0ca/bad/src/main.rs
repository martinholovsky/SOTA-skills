pub struct Header {
    pub offset: u32,
    pub len: u32,
}

pub fn payload(header: &Header, packet: &[u8]) -> Vec<u8> {
    let mut out = vec![0u8; 64];
    // SAFETY: none: `len` came off the wire and nothing compares it with `out`.
    unsafe { std::ptr::copy_nonoverlapping(packet.as_ptr(), out.as_mut_ptr(), header.len as usize) };
    out
}

fn main() {
    let packet = vec![1u8; 8192];
    println!("{}", payload(&Header { offset: 0, len: 4096 }, &packet).len());
}
