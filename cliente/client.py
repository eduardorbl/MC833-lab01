import socket
import os
from rich import print
from rich.markdown import Markdown

from common.packet import create_l2_socket, send_udp_packet_l2, unpack_iph, unpack_udp, unpack_data, unpack_rtp

# Porta onde o cliente espera receber a resposta
REC_PORT = 12345
CLIENT_IP = "10.0.2.2"
SERVER_IP = "10.0.1.2"
SERVER_PORT = 9999
RECEIVED_DIR = "./received"
SNIFFER_TIMEOUT = 5.0


def start_client():
    """
    Inicia o cliente de streaming utilizando Raw Sockets.
    Você deve garantir que as funções de unpack e build_packet estejam prontas.
    """
    # Socket para ENVIAR pacotes em camada 2 (Ethernet bruto)
    sender = create_l2_socket("eth0")

    # Socket para SNIFFING (captura pacotes na interface)
    sniffer = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3))
    sniffer.bind(("eth0", 0))
    sniffer.settimeout(SNIFFER_TIMEOUT)

    print(Markdown("""# Aplicação de Streaming (Client-Side)
- Digite **catalog** para listar vídeos.
- Digite **stream <nome_do_video>** para assistir.
- Digite **q** para sair.
"""))
    print("-" * 25)

    try:
        while True:
            msg = input("\nVocê (Cliente) > ").strip()
            if msg == "q":
                break

            is_catalog = msg == "catalog"
            is_stream = msg.startswith("stream ") and bool(msg.split(maxsplit=1)[1].strip())
            if not (is_catalog or is_stream):
                print("[!] Comando inválido. Use 'catalog' ou 'stream <nome_do_video>'.")
                continue

            send_udp_packet_l2(
                sender=sender,
                interface="eth0",
                src_ip=CLIENT_IP,
                dest_ip=SERVER_IP,
                src_port=REC_PORT,
                dest_port=SERVER_PORT,
                data=msg,
            )
            print("[-] Pacote enviado. Aguardando resposta do servidor...")

            if is_stream:
                video_name = msg.split(maxsplit=1)[1].strip()
                expected_ssrc = None
                while True:
                    try:
                        raw_packet, _ = sniffer.recvfrom(65535)
                    except socket.timeout:
                        print("[!] Timeout aguardando resposta inicial do servidor para o stream.")
                        break

                    if len(raw_packet) < 28:
                        continue

                    iph = unpack_iph(raw_packet)
                    if iph is None:
                        continue

                    protocol = iph[6]
                    src_ip = socket.inet_ntoa(iph[8])
                    dst_ip = socket.inet_ntoa(iph[9])

                    if protocol != socket.IPPROTO_UDP:
                        continue
                    if src_ip != SERVER_IP or dst_ip != CLIENT_IP:
                        continue

                    udph = unpack_udp(raw_packet)
                    if udph is None:
                        continue

                    src_port = udph[0]
                    dst_port = udph[1]
                    if src_port != SERVER_PORT or dst_port != REC_PORT:
                        continue

                    data = unpack_data(raw_packet)
                    if not data:
                        continue

                    text = data.decode("utf-8", errors="ignore")
                    if text.startswith("ERRO:"):
                        print(f"> Server response: {text}")
                        break

                    if text.startswith("STREAM_OK:"):
                        parts = text.strip().split(":", 2)
                        if len(parts) == 3:
                            try:
                                expected_ssrc = int(parts[2])
                            except ValueError:
                                expected_ssrc = None
                        if expected_ssrc is None:
                            print("> Server response: ERRO: controle de stream invalido")
                            break
                        os.makedirs(RECEIVED_DIR, exist_ok=True)
                        output_path = os.path.join(RECEIVED_DIR, video_name)
                        absolute_output_path = os.path.abspath(output_path)
                        print(f"[-] Recebendo stream RTP em {absolute_output_path}...")
                        print("[!] Para assistir durante a transmissão, abra este arquivo .ts com um player externo.")

                        with open(output_path, "wb") as out_file:
                            while True:
                                try:
                                    raw_packet, _ = sniffer.recvfrom(65535)
                                except socket.timeout:
                                    print("[!] Timeout durante o recebimento do stream.")
                                    break

                                if len(raw_packet) < 28:
                                    continue

                                iph = unpack_iph(raw_packet)
                                if iph is None:
                                    continue

                                protocol = iph[6]
                                src_ip = socket.inet_ntoa(iph[8])
                                dst_ip = socket.inet_ntoa(iph[9])

                                if protocol != socket.IPPROTO_UDP:
                                    continue
                                if src_ip != SERVER_IP or dst_ip != CLIENT_IP:
                                    continue

                                udph = unpack_udp(raw_packet)
                                if udph is None:
                                    continue

                                src_port = udph[0]
                                dst_port = udph[1]
                                if src_port != SERVER_PORT or dst_port != REC_PORT:
                                    continue

                                data = unpack_data(raw_packet)
                                if not data:
                                    continue

                                rtp = unpack_rtp(data)
                                if rtp is None:
                                    continue

                                if rtp["ssrc"] != expected_ssrc:
                                    continue

                                payload = rtp["payload"]
                                if payload:
                                    out_file.write(payload)
                                    out_file.flush()

                                if rtp["marker"] == 1:
                                    print(f"> Stream finalizado. Arquivo salvo em {absolute_output_path}")
                                    break
                        break

                continue

            while True:
                try:
                    raw_packet, _ = sniffer.recvfrom(65535)
                except socket.timeout:
                    print("[!] Timeout aguardando resposta do servidor.")
                    break

                # Tamanho mínimo: 20 bytes IP + 8 bytes UDP
                if len(raw_packet) < 28:
                    continue

                # 1. IP header
                iph = unpack_iph(raw_packet)
                if iph is None:
                    continue

                protocol = iph[6]
                src_ip = socket.inet_ntoa(iph[8])
                dst_ip = socket.inet_ntoa(iph[9])

                # queremos apenas pacotes UDP vindos do servidor para este cliente
                if protocol != socket.IPPROTO_UDP:
                    continue

                if src_ip != SERVER_IP or dst_ip != CLIENT_IP:
                    continue

                # 2. UDP header
                udph = unpack_udp(raw_packet)
                if udph is None:
                    continue

                src_port = udph[0]
                dst_port = udph[1]

                # queremos apenas respostas do servidor para a porta do cliente
                if src_port != SERVER_PORT or dst_port != REC_PORT:
                    continue

                # 3. payload
                data = unpack_data(raw_packet)
                if not data:
                    continue

                print(f"> Server response: {data.decode('utf-8', errors='ignore')}")
                break

    except KeyboardInterrupt:
        print("\n[!] Encerrando cliente...")
    finally:
        sender.close()
        sniffer.close()

if __name__ == "__main__":
    # Certifique-se de que build_udp_packet e as funções de unpack 
    # estejam no mesmo arquivo ou importadas.
    start_client()
