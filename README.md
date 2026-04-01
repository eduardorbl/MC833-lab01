## Ambiente dos Estudantes

É através desse ambiente ao qual você irá realizar uma bagatela de experimentos e testes durante a disciplina.

Ele é feito em docker com inicialmente com cliente, roteador e servidor.

Os arquivos client.py, server.py e roteador.py nas respectivas pastas são mapeados direto para os containers gerados pelo docker compose e docker file. Dessa forma, mantenha eles sempre com o mesmo nome e arvore de diretórios. Você pode criar novos arquivos e alterar como bem entender o corpo de cada um deses scripts desde que mantenha os nomes iguais.

O primeiro passo é instalar o [docker](https://docs.docker.com/desktop/setup/install/windows-install/). Siga os tutorias disponibilizados no site.

## Como usar

Abre um terminal dentro da pasta student-environment e execute o seguinte comando:

```bash
./lab.sh
```

Faça as alterações nos arquivos `./cliente/client.py`, `./roteador/router.py` e `./servidor/server.py` para enviar as alterações para os volumes/dockers, execute em outro terminal:

```bash
./copy-files.sh
```

Esse comando copia todos os arquivos das pastas `./client`, `./servidor` e `./roteador` para os volumes de cada container.

Depois basta executar os comandos para iniciar cada script.py

```bash
docker exec -it nome_do_container python3 nome_do_script_python.py
```

Se você desejar executar algum comando em algum container você fazer algo semelhante:

```bash
docker exec -it nome_do_container tcpdump -i any udp
```

nesse comando executamos o comando tcpdump para capturar os pacotes que passam pela máquina que são UDP. Isso é util durante o processo de criação do código de vocês.

## Como testar se está funcionando

### 1. Subir o ambiente

Na raiz do projeto:

```bash
./lab.sh
```

Se você alterar arquivos do projeto depois que os containers já estiverem de pé, sincronize com:

```bash
./copy-files.sh
```

### 2. Iniciar o servidor

Em um segundo terminal:

```bash
docker exec -it servidor python3 server.py
```

O esperado é ver uma mensagem parecida com:

```text
[+] Servidor rodando em 10.0.1.2:9999 na interface eth0
```

### 3. Iniciar o cliente

Em um terceiro terminal:

```bash
docker exec -it client python3 client.py
```

O cliente deve mostrar o menu com os comandos `catalog`, `stream <nome_do_video>` e `q`.

### 4. Testar o catálogo

No prompt do cliente, digite:

```text
catalog
```

O esperado é receber uma resposta no formato:

```text
CATALOGO:Video1.ts,Video2.ts,Video3.ts,...
```

No estado atual do projeto, a pasta `./servidor/videos` possui:

- `Video1.ts`
- `Video2.ts`
- `Video3.ts`
- `Video4.ts`
- `Video5.ts`

Se o catálogo aparecer, significa que:

- o cliente conseguiu enviar o comando;
- o servidor conseguiu receber e interpretar o pacote;
- o servidor conseguiu responder;
- o cliente conseguiu filtrar a resposta e exibir o payload recebido.

### 5. Testar o stream

No prompt do cliente, peça um vídeo:

```text
stream Video1.ts
```

O esperado é:

- o cliente receber `STREAM_OK`;
- o cliente começar a salvar o arquivo em `./received/Video1.ts`;
- ao final, aparecer a mensagem de stream concluído.

### 6. Verificar se o arquivo foi salvo

Dentro do container `client`, o arquivo fica em:

```bash
/app/received/Video1.ts
```

Se você estiver usando o ambiente do `lab.sh`, no host ele fica em:

```bash
/tmp/docker_lab_$(whoami)/cliente/received/Video1.ts
```

Para conferir no host:

```bash
ls -lh /tmp/docker_lab_$(whoami)/cliente/received
```

### 7. Verificar a reprodução final

Depois que o stream terminar, abra o arquivo salvo no host com um player:

```bash
mpv /tmp/docker_lab_$(whoami)/cliente/received/Video1.ts
```

ou:

```bash
open -a VLC /tmp/docker_lab_$(whoami)/cliente/received/Video1.ts
```

Se o vídeo final abrir corretamente, o pipeline principal está funcionando.

### 8. Verificar a reprodução durante a transmissão

Enquanto o comando `stream Video1.ts` ainda estiver rodando no cliente, abra em outro terminal:

```bash
mpv /tmp/docker_lab_$(whoami)/cliente/received/Video1.ts
```

ou:

```bash
open -a VLC /tmp/docker_lab_$(whoami)/cliente/received/Video1.ts
```

O objetivo aqui é verificar que o arquivo cresce durante a recepção e pode ser aberto enquanto a transmissão ainda está acontecendo.

## Resumo do que deve funcionar

Se tudo estiver certo, os seguintes pontos devem funcionar:

- `catalog` lista os vídeos do servidor;
- `stream <video>` inicia a transmissão;
- o cliente salva o arquivo recebido em `./received`;
- o vídeo final salvo abre corretamente;
- o arquivo em crescimento pode ser observado com um player externo durante a transmissão.
