import socket
import os
import time
from rich import print

from common.packet import create_l2_socket, send_udp_packet_l2, build_rtp_packet, unpack_iph, unpack_udp, unpack_data

VIDEOS_DIR = "./videos"
RTP_CLOCK_RATE = 90000
TARGET_FPS = 30
RTP_TIMESTAMP_STEP = RTP_CLOCK_RATE // TARGET_FPS
MPEG_TS_PACKET_SIZE = 188
TS_PACKETS_PER_RTP = 7
RTP_PACKET_INTERVAL = 0.002

def send_catalog(sender, interface: str, src_ip: str, src_port: int, client_ip: str, client_port: int):
    """
    Envia uma mensagem de catálogo para o cliente.

    Instruções:
    1. Defina a mensagem de resposta (ex: "Catálogo: video1, video2").
    2. Utilize a função build_udp_packet para montar o pacote completo.
    3. Envie o pacote usando o socket 'sender'.
    """
    try:
        videos = sorted(
            [
            f for f in os.listdir(VIDEOS_DIR)
            if os.path.isfile(os.path.join(VIDEOS_DIR, f)) and f.endswith(".ts")
            ]
        )
    except FileNotFoundError:
        videos = []

    if videos:
        msg = "CATALOGO:" + ",".join(videos)
    else:
        msg = "CATALOGO:"

    send_udp_packet_l2(
        sender=sender,
        interface=interface,
        src_ip=src_ip,
        dest_ip=client_ip,
        src_port=src_port,
        dest_port=client_port,
        data=msg,
    )
    print(f"[+] Catálogo enviado para {client_ip}:{client_port}")


def send_text(sender, interface: str, src_ip: str, src_port: int, client_ip: str, client_port: int, msg: str):
    """Envia uma resposta textual simples para o cliente."""
    send_udp_packet_l2(
        sender=sender,
        interface=interface,
        src_ip=src_ip,
        dest_ip=client_ip,
        src_port=src_port,
        dest_port=client_port,
        data=msg,
    )


def start_streaming(sender, interface: str, src_ip: str, src_port: int, client_ip: str, client_port: int, video_name: str):
    """
    MVP de streaming RTP: segmenta arquivo .ts em chunks e envia via UDP raw.
    """
    video_path = os.path.join(VIDEOS_DIR, video_name)
    if not os.path.isfile(video_path):
        send_text(sender, interface, src_ip, src_port, client_ip, client_port, f"ERRO: video '{video_name}' nao encontrado")
        return

    # Alinhamos o payload RTP a múltiplos de 188 bytes do MPEG-TS.
    chunk_size = MPEG_TS_PACKET_SIZE * TS_PACKETS_PER_RTP
    sequence_number = 1
    timestamp = 0
    ssrc = int(time.time() * 1000) & 0xFFFFFFFF

    # Handshake mínimo para o cliente identificar a sessão de stream.
    send_text(sender, interface, src_ip, src_port, client_ip, client_port, f"STREAM_OK:{video_name}:{ssrc}")

    print(f"[+] Iniciando stream RTP de {video_name} para {client_ip}:{client_port}")
    with open(video_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break

            rtp_payload = build_rtp_packet(
                payload=chunk,
                sequence_number=sequence_number,
                timestamp=timestamp,
                ssrc=ssrc,
                marker=False,
            )

            send_udp_packet_l2(
                sender=sender,
                interface=interface,
                src_ip=src_ip,
                dest_ip=client_ip,
                src_port=src_port,
                dest_port=client_port,
                data=rtp_payload,
            )

            sequence_number += 1
            timestamp += RTP_TIMESTAMP_STEP
            time.sleep(RTP_PACKET_INTERVAL)

    # Pacote final com marker=1 para sinalizar fim do stream.
    end_payload = build_rtp_packet(
        payload=b"",
        sequence_number=sequence_number,
        timestamp=timestamp,
        ssrc=ssrc,
        marker=True,
    )
    send_udp_packet_l2(
        sender=sender,
        interface=interface,
        src_ip=src_ip,
        dest_ip=client_ip,
        src_port=src_port,
        dest_port=client_port,
        data=end_payload,
    )
    print(f"[+] Stream finalizado: {video_name}")


def start_server(interface, src_ip, buffer_size, src_port):
    """
    Loop principal do servidor que escuta pacotes brutos e processa comandos.
    """
    sender = create_l2_socket(interface)

    sniffer = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3))
    sniffer.bind((interface, 0))

    print(f"[+] Servidor rodando em {src_ip}:{src_port} na interface {interface}")

    try:
        while True:
            raw_packet, _ = sniffer.recvfrom(buffer_size)

            # 1. Header IP
            iph = unpack_iph(raw_packet)
            if iph is None:
                continue

            protocol = iph[6]
            if protocol != socket.IPPROTO_UDP:
                continue

            server_ip_in_packet = socket.inet_ntoa(iph[9])
            if server_ip_in_packet != src_ip:
                continue

            client_ip = socket.inet_ntoa(iph[8])

            # 2. Header UDP
            udph = unpack_udp(raw_packet)
            if udph is None:
                continue

            client_port = udph[0]
            dest_port = udph[1]

            if dest_port != src_port:
                continue

            # 3. Payload
            data = unpack_data(raw_packet).decode("utf-8", errors="ignore").strip()

            if not data:
                continue

            print(f"[>] Recebido de {client_ip}:{client_port} -> {data}")

            if data == "catalog":
                send_catalog(
                    sender=sender,
                    interface=interface,
                    src_ip=src_ip,
                    src_port=src_port,
                    client_ip=client_ip,
                    client_port=client_port
                )

            elif data.startswith("stream "):
                video_name = data.split(" ", 1)[1].strip()
                if video_name:
                    start_streaming(
                        sender=sender,
                        interface=interface,
                        src_ip=src_ip,
                        src_port=src_port,
                        client_ip=client_ip,
                        client_port=client_port,
                        video_name=video_name,
                    )
                else:
                    send_text(
                        sender=sender,
                        interface=interface,
                        src_ip=src_ip,
                        src_port=src_port,
                        client_ip=client_ip,
                        client_port=client_port,
                        msg="ERRO: nome do video ausente"
                    )
            else:
                print(f"[!] Comando desconhecido: {data}")
                send_text(
                    sender=sender,
                    interface=interface,
                    src_ip=src_ip,
                    src_port=src_port,
                    client_ip=client_ip,
                    client_port=client_port,
                    msg="ERRO: comando desconhecido"
                )

    except KeyboardInterrupt:
        print("\n[!] Desligando servidor...")
    finally:
        sender.close()
        sniffer.close()

if __name__ == "__main__":
    # Parâmetros: interface, ip_do_servidor, buffer, porta_servidor
    start_server("eth0", "10.0.1.2", 65535, 9999)
