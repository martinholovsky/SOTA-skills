pub struct Header {
    pub offset: u32,
    pub len: u32,
}

pub fn field(header: &Header, packet: &[u8]) -> Option<u8> {
    if header.offset as usize >= packet.len() {
        return None;
    }
    // SAFETY: the offset is below the length, checked above.
    Some(unsafe { *packet.get_unchecked(header.offset as usize) })
}
