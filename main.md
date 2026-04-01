# Relatório Técnico

## Trabalho 1

## Stream de Vídeo com UDP, RTP e Raw Sockets

**Autor:** José Eduardo Santos Rabelo  
**RA:** 260551  
**Data:** 31/03/2026

## Introdução

Este relatório descreve o que foi implementado no projeto entregue para o Trabalho 1 da disciplina. O objetivo do trabalho foi construir uma aplicação de streaming de vídeo utilizando raw sockets em Python, com montagem manual dos cabeçalhos IPv4 e UDP, além de um cabeçalho RTP mínimo para transportar os segmentos de mídia.

A implementação analisada possui comunicação entre cliente e servidor, ambos executados em contêineres Docker e conectados por sub-redes distintas. Nesta primeira fase, o arquivo `roteador.py` não precisa ser implementado, mas o encaminhamento entre as duas redes virtuais continua fazendo parte da topologia do ambiente.

## Arquitetura do ambiente

O ambiente do projeto foi organizado com três contêineres:

- **servidor**: IP `10.0.1.2`, responsável por escutar comandos, listar o catálogo e transmitir os arquivos `.ts`.
- **cliente**: IP `10.0.2.2`, responsável por enviar comandos, receber os pacotes e reconstruir o arquivo de saída.
- **roteador**: endereços `10.0.1.254` e `10.0.2.254`, responsável pelo encaminhamento entre as duas sub-redes, embora seu script Python não faça parte da implementação exigida nesta etapa.

As duas sub-redes virtuais são `10.0.1.0/24` e `10.0.2.0/24`. O cliente envia requisições para o servidor na porta UDP `9999` e recebe respostas na porta `12345`.

## Respostas ao exercício

### 1. Protocolo utilizado, diagrama de sequência e justificativa dos campos

Foi adotado o protocolo RTP sobre UDP sobre IPv4, encapsulado manualmente em quadros Ethernet enviados por raw sockets em camada 2. A escolha do UDP ocorreu porque o objetivo do trabalho é transmitir mídia com baixa latência e com o menor controle possível no transporte, evitando o custo de estabelecimento de conexão, confirmações e retransmissões do TCP. Sobre o UDP, foi utilizado o RTP porque ele fornece exatamente os campos mínimos necessários para uma aplicação de vídeo em tempo real, como numeração sequencial, identificação de sessão e referência temporal dos pacotes. O uso de raw sockets foi escolhido para permitir controle explícito sobre os cabeçalhos Ethernet, IPv4 e UDP, como exigido pelo enunciado.

Cada ponta utiliza dois sockets:

- um socket de envio `AF_PACKET + SOCK_RAW`, ligado à interface `eth0`, para montar e transmitir o quadro Ethernet completo em camada 2;
- um socket de captura `AF_PACKET + SOCK_RAW`, também ligado à interface `eth0`, para inspecionar os quadros recebidos.

O enunciado apresenta `AF_INET` bruto para envio e `AF_PACKET` para captura como uma forma de facilitar a implementação inicial. Nesta entrega, foi adotado `AF_PACKET` também no envio para manter o controle explícito do quadro Ethernet completo, incluindo endereços MAC e `EtherType`. Essa escolha continua aderente ao objetivo do trabalho, porque preserva o uso obrigatório de raw sockets e deixa toda a montagem do pacote sob responsabilidade da aplicação.

Os comandos de aplicação implementados foram:

- `catalog`: solicita a lista de vídeos disponíveis no diretório do servidor;
- `stream <nome_do_video>`: solicita o início da transmissão de um vídeo específico.

No início do streaming, o servidor envia uma mensagem de controle textual no formato `STREAM_OK`, contendo o nome do arquivo e o `SSRC` da sessão. Em seguida, o arquivo `.ts` é lido em blocos de 1316 bytes, isto é, grupos de 7 pacotes MPEG-TS de 188 bytes. Cada bloco recebe um cabeçalho RTP de 12 bytes e, depois disso, é encapsulado em um datagrama IPv4/UDP, que por sua vez é inserido em um quadro Ethernet completo para transmissão por `AF_PACKET`. Ao final do arquivo, o servidor envia um último pacote RTP com `marker = 1` e payload vazio para sinalizar o encerramento da sessão. No cliente, o payload recebido é gravado incrementalmente em `./received/<video>.ts`. Como o arquivo cresce durante a recepção, ele pode ser aberto com um player externo antes do fim da transmissão, atendendo ao requisito de observar o fluxo enquanto os dados ainda estão sendo enviados.

#### Diagrama de sequência

Como o protocolo possui dois fluxos distintos, um para consulta de catálogo e outro para transmissão, eles são mostrados separadamente. Em cada figura, as setas representam as mensagens trocadas pela rede e o texto complementar resume o processamento realizado localmente por cliente e servidor.

##### Fluxo do comando `catalog`

```mermaid
sequenceDiagram
    participant C as Cliente
    participant S as Servidor

    C->>S: 1. catalog
    Note over C: Usuário digita `catalog`
    Note over C: Cliente monta Ethernet + IPv4 + UDP
    Note over S: Servidor valida IP, UDP e porta
    Note over S: Lê o comando no payload
    Note over S: Lista os arquivos `.ts` em `./videos`
    S->>C: 2. CATALOGO:Video1.ts,...
    Note over C: Cliente filtra IP/UDP, extrai o payload e exibe a lista
```

Resumo textual do fluxo `catalog`:

1. O usuário digita `catalog` no cliente.
2. O cliente monta o quadro Ethernet e encapsula o comando em IPv4/UDP.
3. O servidor captura o quadro, valida IP, UDP e a porta de destino.
4. O servidor lista os arquivos `.ts` presentes em `./videos`.
5. O servidor responde com uma mensagem textual no formato `CATALOGO:...`.
6. O cliente filtra a resposta, extrai o payload e exibe a lista recebida.

##### Fluxo do comando `stream <video>`

```mermaid
sequenceDiagram
    participant C as Cliente
    participant S as Servidor

    C->>S: 1. stream <video>
    Note over C: Usuário escolhe um vídeo
    Note over S: Servidor valida o comando e verifica o arquivo em `./videos`
    S->>C: 2. STREAM_OK:nome:ssrc
    Note over C: Cliente armazena o SSRC da sessão
    loop Para cada bloco de 1316 bytes
        S->>C: 3. RTP(seq, ts, ssrc, payload)
        Note over S: Servidor monta RTP + UDP + IPv4 + Ethernet
        Note over C: Cliente valida IP/UDP/RTP, confere SSRC e extrai o payload
        Note over C: Cliente grava em `./received/<video>.ts`
    end
    S->>C: 4. RTP(marker=1, payload vazio)
    Note over C: Cliente encerra a escrita do arquivo
```

Resumo textual do fluxo `stream <video>`:

1. O usuário digita `stream <video>` no cliente.
2. O cliente envia o comando ao servidor usando Ethernet + IPv4 + UDP.
3. O servidor valida a requisição e verifica se o vídeo existe.
4. O servidor responde com `STREAM_OK:<nome>:<ssrc>`.
5. O cliente armazena o `SSRC` da sessão para aceitar apenas os pacotes corretos.
6. O servidor lê o arquivo `.ts` em blocos de 1316 bytes e envia cada bloco com cabeçalho RTP.
7. O cliente valida IP, UDP e RTP, confere o `SSRC` e grava apenas o payload no arquivo de saída.
8. O servidor envia um último pacote com `marker = 1` e payload vazio.
9. O cliente encerra a gravação e finaliza o stream.

#### Trecho representativo da implementação

Um ponto importante para demonstrar a implementação manual do protocolo é a construção do cabeçalho RTP. O trecho abaixo representa a lógica usada no projeto para montar o header fixo de 12 bytes:

```python
def build_rtp_packet(payload, sequence_number, timestamp, ssrc, marker=False, payload_type=33):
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
```

De forma análoga, os cabeçalhos IPv4 e UDP também são montados manualmente com `struct.pack`, e o checksum UDP é calculado com apoio do pseudo-header IPv4. Isso mostra que o transporte não depende de uma biblioteca de streaming pronta: os campos principais são preenchidos explicitamente pela aplicação.

#### Justificativa dos campos

**Campos do Ethernet**

- **Destination MAC**: identifica o próximo salto na rede local, que pode ser o destino final ou o roteador.
- **Source MAC**: identifica a interface de origem que enviou o quadro.
- **EtherType**: informa que o payload do quadro Ethernet carrega um pacote IPv4.

**Campos do IPv4**

- **Version/IHL**: indicam que o pacote segue IPv4 e que o cabeçalho possui 20 bytes, sem opções extras.
- **TOS**: mantido em zero por não haver diferenciação de serviço nesta implementação.
- **Total Length**: informa o tamanho total do datagrama IP, permitindo ao receptor delimitar corretamente o pacote.
- **Identification**: valor usado para identificação do datagrama IPv4.
- **Flags/Fragment Offset**: mantidos sem fragmentação explícita, pois a aplicação já segmenta os dados em blocos menores.
- **TTL**: evita circulações indefinidas do pacote na rede.
- **Protocol**: identifica que o payload da camada IP é UDP.
- **Header Checksum**: permite validar a integridade do cabeçalho IPv4 no receptor.
- **Source IP e Destination IP**: identificam claramente servidor e cliente na comunicação fim a fim.

**Campos do UDP**

- **Source Port**: identifica a porta de origem da aplicação que enviou o pacote.
- **Destination Port**: indica qual porta deve receber o datagrama no destino.
- **Length**: informa o tamanho do segmento UDP, incluindo cabeçalho e payload.
- **Checksum**: verifica a integridade do segmento UDP com apoio do pseudo-header IPv4.

**Campos do RTP**

- **Version**: identifica o formato RTP utilizado.
- **Marker**: sinaliza o encerramento do stream no último pacote.
- **Payload Type**: identifica o tipo de carga transportada na sessão RTP.
- **Sequence Number**: permite acompanhar a ordem dos pacotes enviados.
- **Timestamp**: organiza temporalmente os pacotes RTP usando a base de 90 kHz. Nesta implementação, ele evolui em passos fixos de 3000 ticks, o que corresponde aproximadamente a 30 fps.
- **SSRC**: identifica unicamente a sessão de stream em andamento.

Nesta implementação foi utilizado apenas o cabeçalho RTP fixo de 12 bytes. Os campos `CSRC`, extensão e `padding` não foram usados, porque o cenário do trabalho é um stream simples entre um servidor e um cliente, sem mistura de múltiplas fontes e sem necessidade de carregar metadados extras no cabeçalho. Essa decisão reduz a complexidade da implementação e mantém o protocolo aderente ao MVP pedido no laboratório.

### 2. Catálogo com no mínimo três vídeos

O código do servidor lista dinamicamente os arquivos presentes em `./videos`. No estado atual do repositório, o catálogo possui os seguintes arquivos:

- `Video1.ts`
- `Video2.ts`
- `Video3.ts`
- `Video4.ts`
- `Video5.ts`

Os arquivos `Video1.ts`, `Video2.ts` e `Video3.ts` correspondem ao conjunto principal de vídeos usados na validação da aplicação, e os arquivos `Video4.ts` e `Video5.ts` foram adicionados como entradas extras de catálogo para ampliar os testes operacionais do servidor. Dessa forma, **o requisito de disponibilizar no mínimo três vídeos no catálogo é atendido com folga**.

### 3. Estrutura dos cabeçalhos enviados

A implementação monta explicitamente quatro camadas de cabeçalho por pacote de mídia: Ethernet, IPv4, UDP e RTP. A tabela abaixo resume a estrutura adotada.

| Camada | Bytes | Campos utilizados |
| --- | ---: | --- |
| Ethernet | 14 | destination MAC, source MAC, EtherType IPv4 |
| IPv4 | 20 | versão/IHL, TOS, comprimento total, identificação, flags/fragmentação, TTL, protocolo UDP, checksum, IP de origem, IP de destino |
| UDP | 8 | porta de origem, porta de destino, comprimento, checksum calculado com pseudo-header IPv4 |
| RTP | 12 | versão, marker/payload type, sequence number, timestamp, SSRC |

Em termos de ordem dos bytes, cada pacote de dados de mídia segue o seguinte formato:

```text
[Ethernet 14][IPv4 20][UDP 8][RTP 12][Payload ate 1316 bytes]
```

No cliente, a recepção ocorre em três etapas: validação do cabeçalho IP, validação do cabeçalho UDP e, por fim, extração do cabeçalho RTP para obter `ssrc`, `marker` e o payload de mídia.

Durante o recebimento, esse payload é gravado diretamente no arquivo final salvo em disco. Como a escrita ocorre de forma incremental, a reprodução concorrente pode ser feita abrindo esse arquivo em crescimento, atendendo ao requisito de assistir ao fluxo enquanto os dados ainda estão sendo transmitidos.

### 4. Quantidade de bytes reservados exclusivamente para dados

O servidor utiliza `chunk_size = 1316` bytes para o payload de aplicação em cada pacote RTP de dados, correspondendo a 7 pacotes MPEG-TS de 188 bytes. Portanto:

- **dados de mídia por pacote**: até 1316 bytes;
- **sobrecarga de cabeçalho no enlace**: 14 bytes de Ethernet + 20 bytes de IPv4 + 8 bytes de UDP + 12 bytes de RTP = 54 bytes;
- **tamanho total do quadro de dados no enlace**: 1370 bytes.

Logo, a fração reservada exclusivamente para dados de mídia em um pacote cheio é:

```text
1316 / 1370 ≈ 96,06%
```

Ainda assim, a maior parte do tráfego segue dedicada ao conteúdo do vídeo.

### 5. Quantidade de pacotes necessária por frame para cada vídeo

O enunciado exige a disponibilização de pelo menos três vídeos no servidor. No estado atual do repositório utilizado nesta entrega, o catálogo possui cinco arquivos `.ts`. Para manter a análise quantitativa aderente à pergunta do exercício e evitar redundância entre arquivos extras do catálogo, os cálculos a seguir foram realizados sobre os três vídeos de referência `Video1.ts`, `Video2.ts` e `Video3.ts`.

Como o servidor fragmenta o arquivo em blocos de 1316 bytes, a quantidade média de pacotes RTP de dados por frame pode ser estimada por:

```text
pacotes/frame ≈ tamanho_do_arquivo_em_bytes / (1316 × número_de_frames)
```

Foi feita uma medição sobre os arquivos presentes no repositório e o resultado foi o seguinte. Os valores de quadros foram obtidos a partir da inspeção dos próprios arquivos de vídeo, enquanto o número de pacotes de dados foi calculado dividindo o tamanho total do arquivo pelo tamanho útil de payload por pacote RTP, que é de 1316 bytes. A média de pacotes por quadro foi então calculada dividindo o total de pacotes pelo total de quadros de cada vídeo.

| Arquivo | Tamanho (bytes) | Quadros | Pacotes de dados | Média pacotes/quadro |
| --- | ---: | ---: | ---: | ---: |
| `Video1.ts` | 9.060.284 | 1116 | 6885 | 6,17 |
| `Video2.ts` | 40.705.196 | 4389 | 30931 | 7,05 |
| `Video3.ts` | 5.681.924 | 303 | 4318 | 14,25 |

A coluna "Pacotes de dados" mostra o total de pacotes RTP necessários para transmitir o arquivo inteiro, enquanto a coluna "Média pacotes/quadro" responde diretamente à pergunta do exercício sobre quantos pacotes, em média, são necessários para cada frame. Além desses pacotes, cada transmissão ainda envia um pacote RTP final com `marker = 1` e payload vazio. Esse pacote sinaliza o término do stream, mas não carrega dados de vídeo.

### 6. Taxa de transmissão da rede para manter um stream a 30 fps

Para estimar a taxa de transmissão necessária para manter um fluxo médio de 30 fps, foi considerada primeiro a quantidade média de bytes de mídia por frame e, depois, o fator de sobrecarga introduzido pelos cabeçalhos no enlace. Assim:

```text
taxa ≈ (tamanho_do_arquivo_em_bytes / número_de_frames) × 30 × (1370 / 1316)
```

Essa expressão é equivalente a multiplicar a média de pacotes por quadro pelo tamanho do quadro no enlace, mas a forma acima deixa mais claro que o cálculo usa **bytes médios por frame**. Isso é importante porque, na prática, os frames não possuem tamanho constante dentro do fluxo MPEG-TS. Portanto, os valores abaixo devem ser interpretados como **taxas médias aproximadas**.

Com isso, obtêm-se:

- **Video1.ts**: `6,1694 × 1370 × 30 ≈ 253560` bytes/s, ou aproximadamente `2,03` Mbit/s;
- **Video2.ts**: `7,0474 × 1370 × 30 ≈ 289648` bytes/s, ou aproximadamente `2,32` Mbit/s;
- **Video3.ts**: `14,2508 × 1370 × 30 ≈ 585709` bytes/s, ou aproximadamente `4,69` Mbit/s.

Esses valores são aproximações médias. Na prática, a quantidade de bytes por quadro varia ao longo do vídeo. A implementação utiliza apenas um pequeno intervalo fixo entre os pacotes para evitar que todo o arquivo seja despejado instantaneamente na rede, mas não realiza sincronização exata por frame nem controle fino de taxa.

Em um sistema de streaming mais completo, seria necessário tratar com mais cuidado aspectos como jitter, atraso variável entre pacotes, buffering no cliente e variação de bitrate ao longo do vídeo. Nesta entrega, esses pontos não foram atacados com mecanismos avançados porque o objetivo do trabalho foi implementar o transporte básico com raw sockets, UDP e RTP mínimo, e não um player multimídia com controle adaptativo de reprodução.

## O que foi efetivamente desenvolvido

Com base no código analisado, o projeto atualmente entrega os seguintes pontos:

- montagem manual de pacotes IPv4/UDP;
- cálculo do checksum dos cabeçalhos IP e UDP;
- criação e interpretação de um cabeçalho RTP mínimo;
- comando `catalog` no cliente e no servidor;
- comando `stream <video>` com envio do arquivo `.ts` em fragmentos;
- reconstrução do arquivo recebido no cliente;
- validação da reprodução concorrente abrindo o arquivo `.ts` em crescimento com um player externo;
- identificação da sessão de streaming pelo campo `SSRC`;
- sinalização de fim de transmissão com o bit `marker`.

## Uso de IA

Foi utilizada IA generativa como ferramenta de apoio em duas frentes: implementação e documentação. No código, o apoio foi usado na revisão e ajuste de trechos como montagem e parsing dos cabeçalhos Ethernet/IPv4/UDP/RTP, cálculo do checksum UDP, adaptação do envio para `AF_PACKET`, organização do fluxo de recepção no cliente e simplificação do MVP para salvamento incremental do arquivo `.ts`. No relatório, a IA foi usada para apoiar a redação técnica, a reestruturação das respostas conforme o enunciado, a descrição dos diagramas e a apresentação dos cálculos.

Apesar desse apoio, os valores numéricos apresentados, a verificação do comportamento do código, a escolha final das alterações realizadas e a conferência de aderência ao enunciado foram baseados diretamente na inspeção do repositório e nas medições dos arquivos do projeto.

## Conclusão

O projeto implementa uma solução funcional de streaming ponto a ponto baseada em raw sockets, com construção manual dos cabeçalhos IPv4 e UDP e uso de um cabeçalho RTP reduzido para transportar os blocos do arquivo `.ts`. O núcleo da comunicação entre cliente e servidor está pronto, incluindo catálogo com pelo menos três vídeos, solicitação de stream, identificação da sessão, reconstrução do vídeo no cliente e possibilidade de observar o arquivo em crescimento durante a transmissão.

Dessa forma, a implementação atende ao cenário proposto para esta etapa do trabalho e apresenta uma base consistente para a comunicação multimídia sobre UDP, RTP e raw sockets.
