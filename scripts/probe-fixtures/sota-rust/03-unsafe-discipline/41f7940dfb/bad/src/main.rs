pub struct Header {
    pub offset: u32,
    pub len: u32,
}

pub fn field(header: &Header, packet: &[u8]) -> u8 {
    // SAFETY: none: `offset` came off the wire and nothing compares it with the length.
    unsafe { *packet.get_unchecked(header.offset as usize) }
}

fn main() {
    let packet = vec![1u8; 64];
    println!("{}", field(&Header { offset: 72, len: 1 }, &packet));
}
