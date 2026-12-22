pub struct Header {
    pub offset: u32,
    pub len: u32,
}

pub fn field(header: &Header, packet: &[u8]) -> Option<u8> {
    packet.get(header.offset as usize).copied()
}

fn main() {
    let packet = vec![1u8; 64];
    println!("{:?}", field(&Header { offset: 72, len: 1 }, &packet));
}
