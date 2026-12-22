pub struct Header {
    pub offset: u32,
    pub len: u32,
}

pub fn payload(header: &Header, packet: &[u8]) -> Option<Vec<u8>> {
    let body = packet.get(..header.len as usize)?;
    let mut out = vec![0u8; 64];
    out.get_mut(..body.len())?.copy_from_slice(body);
    Some(out)
}

fn main() {
    let packet = vec![1u8; 8192];
    println!("{:?}", payload(&Header { offset: 0, len: 4096 }, &packet).map(|p| p.len()));
}
