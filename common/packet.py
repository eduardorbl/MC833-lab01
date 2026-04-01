import socket
import struct
import subprocess


ETH_P_IP = 0x0800
_INTERFACE_MAC_CACHE: dict[str, bytes] = {}
_NEIGHBOR_MAC_CACHE: dict[tuple[str, str], bytes] = {}


def get_next_hop_ip(interface: str, dest_ip: str) -> str:
    """
    Resolve o IP do próximo salto consultando a tabela de rotas do sistema.

    - Se o destino estiver na mesma rede, retorna o próprio destino.
    - Se o destino estiver em outra rede, retorna o gateway ("via ...").
    """
    try:
        output = subprocess.check_output(
            ["ip", "route", "get", dest_ip],
            text=True,
        ).strip()
    except subprocess.CalledProcessError:
        return dest_ip

    tokens = output.split()

    if "dev" in tokens:
        route_dev = tokens[tokens.index("dev") + 1]
        if route_dev != interface:
            raise RuntimeError(
                f"Rota para {dest_ip} usa interface {route_dev}, mas o envio foi solicitado pela interface {interface}"
            )

    if "via" in tokens:
        return tokens[tokens.index("via") + 1]

    return dest_ip


def _ipv4_offset(packet: bytes) -> int | None:
    """
    Retorna o offset onde começa o header IPv4.

    - Pacote vindo de socket AF_INET/RAW: offset 0
    - Quadro vindo de AF_PACKET (Ethernet): offset 14 quando EtherType = IPv4
    """
    if len(packet) < 20:
        return None

    # Caso comum em sockets raw de camada 3.
    if (packet[0] >> 4) == 4:
        return 0

    # Caso AF_PACKET: [Ethernet(14)][IP...]
    if len(packet) >= 34 and packet[12:14] == b"\x08\x00" and (packet[14] >> 4) == 4:
        return 14

    return None


def _mac_str_to_bytes(mac: str) -> bytes:
    return bytes.fromhex(mac.replace(":", ""))


def get_interface_mac(interface: str) -> bytes:
    if interface in _INTERFACE_MAC_CACHE:
        return _INTERFACE_MAC_CACHE[interface]

    with open(f"/sys/class/net/{interface}/address", "r", encoding="utf-8") as f:
        mac = _mac_str_to_bytes(f.read().strip())

    _INTERFACE_MAC_CACHE[interface] = mac
    return mac


def get_neighbor_mac(interface: str, ip_addr: str) -> bytes:
    """
    Resolve o MAC do próximo salto consultando a tabela ARP/NDP do sistema.
    """
    cache_key = (interface, ip_addr)
    if cache_key in _NEIGHBOR_MAC_CACHE:
        return _NEIGHBOR_MAC_CACHE[cache_key]

    subprocess.run(
        ["ping", "-c", "1", "-W", "1", ip_addr],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )

    try:
        output = subprocess.check_output(
            ["ip", "neigh", "show", ip_addr, "dev", interface],
            text=True,
        ).strip()
    except subprocess.CalledProcessError:
        output = ""

    if "lladdr" in output:
        parts = output.split()
        mac = _mac_str_to_bytes(parts[parts.index("lladdr") + 1])
        _NEIGHBOR_MAC_CACHE[cache_key] = mac
        return mac

    raise RuntimeError(f"MAC nao resolvido para {ip_addr}")


def build_ethernet_frame(src_mac: bytes, dst_mac: bytes, payload: bytes, ethertype: int = ETH_P_IP) -> bytes:
    ethernet_header = struct.pack("!6s6sH", dst_mac, src_mac, ethertype)
    return ethernet_header + payload


def create_l2_socket(interface: str) -> socket.socket:
    sender = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_IP))
    sender.bind((interface, 0))
    return sender


def send_udp_packet_l2(
    sender: socket.socket,
    interface: str,
    src_ip: str,
    dest_ip: str,
    src_port: int,
    dest_port: int,
    data,
):
    """
    Envia um datagrama IPv4/UDP encapsulado em Ethernet via AF_PACKET.
    """
    packet = build_udp_packet(src_ip, dest_ip, src_port, dest_port, data)
    src_mac = get_interface_mac(interface)
    next_hop_ip = get_next_hop_ip(interface, dest_ip)
    dst_mac = get_neighbor_mac(interface, next_hop_ip)
    frame = build_ethernet_frame(src_mac, dst_mac, packet)
    sender.send(frame)


def checksum(data: bytes) -> int:
    """
    Calcula checksum de 16 bits.
    Usado no header IP.
    """
    if len(data) % 2 == 1:
        data += b'\x00'

    s = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        s += word

    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)

    s = ~s & 0xFFFF
    return s


def build_udp_packet(src_ip: str, dest_ip: str, src_port: int, dest_port: int, data) -> bytes:
    """
    Monta um pacote IPv4 + UDP bruto.

    Retorna:
        bytes: [IP header][UDP header][payload]
    """
    if isinstance(data, str):
        payload = data.encode("utf-8")
    else:
        payload = data

    # HEADER UDP
    udp_length = 8 + len(payload)
    udp_checksum = 0

    udp_header = struct.pack(
        "!HHHH",
        src_port,
        dest_port,
        udp_length,
        udp_checksum
    )

    # HEADER IP
    version = 4
    ihl = 5
    ver_ihl = (version << 4) + ihl

    tos = 0
    total_length = 20 + udp_length
    identification = 54321
    flags_fragment_offset = 0
    ttl = 64
    protocol = socket.IPPROTO_UDP
    ip_checksum = 0
    src_addr = socket.inet_aton(src_ip)
    dest_addr = socket.inet_aton(dest_ip)

    ip_header = struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl,
        tos,
        total_length,
        identification,
        flags_fragment_offset,
        ttl,
        protocol,
        ip_checksum,
        src_addr,
        dest_addr
    )

    pseudo_header = struct.pack(
        "!4s4sBBH",
        src_addr,
        dest_addr,
        0,
        socket.IPPROTO_UDP,
        udp_length,
    )

    udp_checksum = checksum(pseudo_header + udp_header + payload)
    if udp_checksum == 0:
        udp_checksum = 0xFFFF

    udp_header = struct.pack(
        "!HHHH",
        src_port,
        dest_port,
        udp_length,
        udp_checksum,
    )

    ip_checksum = checksum(ip_header)

    ip_header = struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl,
        tos,
        total_length,
        identification,
        flags_fragment_offset,
        ttl,
        protocol,
        ip_checksum,
        src_addr,
        dest_addr
    )

    return ip_header + udp_header + payload


def build_rtp_packet(
    payload: bytes,
    sequence_number: int,
    timestamp: int,
    ssrc: int,
    marker: bool = False,
    payload_type: int = 33,
) -> bytes:
    """
    Constrói um pacote RTP mínimo com header fixo de 12 bytes.
    """
    v_p_x_cc = (2 << 6)  # Version=2, P=0, X=0, CC=0
    m_pt = ((1 if marker else 0) << 7) | (payload_type & 0x7F)

    header = struct.pack(
        "!BBHII",
        v_p_x_cc,
        m_pt,
        sequence_number & 0xFFFF,
        timestamp & 0xFFFFFFFF,
        ssrc & 0xFFFFFFFF,
    )
    return header + payload


def unpack_rtp(packet: bytes):
    """
    Extrai campos básicos do RTP (header fixo de 12 bytes).
    """
    if len(packet) < 12:
        return None

    b0, b1, seq, ts, ssrc = struct.unpack("!BBHII", packet[:12])
    version = (b0 >> 6) & 0x03
    if version != 2:
        return None

    cc = b0 & 0x0F
    has_extension = (b0 >> 4) & 0x01
    marker = (b1 >> 7) & 0x01
    payload_type = b1 & 0x7F

    header_len = 12 + (cc * 4)
    if len(packet) < header_len:
        return None

    # Nesta aplicação, o emissor constrói apenas o cabeçalho RTP fixo de 12 bytes
    # e nunca ativa o bit de extensão. Por isso, ao detectar X=1, tratamos o
    # pacote como incompatível com o formato negociado entre cliente e servidor.
    if has_extension:
        return None

    payload = packet[header_len:]
    return {
        "marker": marker,
        "payload_type": payload_type,
        "sequence_number": seq,
        "timestamp": ts,
        "ssrc": ssrc,
        "payload": payload,
    }


def unpack_iph(packet: bytes):
    """
    Extrai o header IPv4 do pacote.

    Retorna uma tupla no formato do struct.unpack:
    (ver_ihl, tos, total_length, identification, flags_frag, ttl, protocol, checksum, src_ip_bytes, dst_ip_bytes)

    Se o pacote for pequeno demais, retorna None.
    """
    offset = _ipv4_offset(packet)
    if offset is None or len(packet) < offset + 20:
        return None

    iph = struct.unpack("!BBHHHBBH4s4s", packet[offset:offset + 20])
    return iph


def unpack_udp(packet: bytes):
    """
    Extrai o header UDP do pacote.

    Assume IPv4 sem opções (header IP de 20 bytes).
    Retorna:
    (src_port, dst_port, length, checksum)

    Se o pacote for pequeno demais, retorna None.
    """
    offset = _ipv4_offset(packet)
    if offset is None or len(packet) < offset + 28:
        return None

    ver_ihl = packet[offset]
    ihl = ver_ihl & 0x0F
    ip_header_len = ihl * 4
    udp_start = offset + ip_header_len

    if len(packet) < udp_start + 8:
        return None

    udph = struct.unpack("!HHHH", packet[udp_start:udp_start + 8])
    return udph


def unpack_data(packet: bytes) -> bytes:
    """
    Extrai o payload da aplicação.

    Assume IPv4 sem opções (20 bytes) + UDP (8 bytes).
    """
    offset = _ipv4_offset(packet)
    if offset is None:
        return b""

    ver_ihl = packet[offset]
    ihl = ver_ihl & 0x0F
    ip_header_len = ihl * 4
    payload_start = offset + ip_header_len + 8

    if len(packet) <= payload_start:
        return b""

    return packet[payload_start:]
