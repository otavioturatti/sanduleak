"""Testes do conjunto de conformidade (Tarefa 7).

Ficam no simulador porque precisam de um servidor de pé; ia/contrato não importa nada de
ia/simulador. Os primeiros são os da tarefa, ao pé da letra; os de depois cobrem as escolhas
da implementação (R28, o servidor fora do ar, unidade que começa com barra, a linha de comando).
"""
import json, re
import pytest
from ia.contrato.conformidade import principal, rodar_conformidade
from ia.simulador.testes.apoio import iniciar_procurador, servidor_de_teste

def pasta_de_laudos(tmp_path, sv):
    pasta = tmp_path / "enviar"; pasta.mkdir()
    for nome in ("um", "dois"): (pasta / f"{nome}.pdf").write_bytes(sv.acervo.laudos[nome])
    return pasta

def rodar(sv, url, pasta):
    return rodar_conformidade(url, sv.codigo, pasta, intervalo_s=0.01, tempo_limite_s=30)

def test_simulador_e_conforme(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:  # relógio de verdade
        assert rodar(sv, sv.url, pasta_de_laudos(tmp_path, sv)) == []
        assert not any(c.startswith("/_simulador") for _, c in sv.caminhos)

def test_pasta_sem_pdf(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        (tmp_path / "vazia").mkdir()
        assert any(f.startswith("laudos:") for f in rodar(sv, sv.url, tmp_path / "vazia"))

def test_servidor_fora_do_ar(tmp_path):
    falhas = rodar_conformidade("http://127.0.0.1:9", "x" * 64, tmp_path, intervalo_s=0.01, tempo_limite_s=1)
    assert any(f.startswith("saude:") for f in falhas)

def estragos(sv):
    return {
        "aceita_sem_codigo": (lambda m, c, cab: {**cab, "Authorization": f"Bearer {sv.codigo}"}, None, "acesso:"),
        "devolve_o_original": (None, lambda m, c, st, cab, corpo: (200, {"Content-Type": "application/pdf"}, sv.acervo.laudos["um"])
                               if c.endswith("/original") else (st, cab, corpo), "original:"),
        "estado_inventado": (None, lambda m, c, st, cab, corpo: (st, cab, corpo.replace(b'"lendo"', b'"processando"'))
                             if re.fullmatch(r"/leituras/[0-9a-f-]{36}", c) else (st, cab, corpo), "laudo "),
        "imagem_que_nao_e_png": (None, lambda m, c, st, cab, corpo: (st, cab, b"GIF89a") if c.endswith(".png") else (st, cab, corpo), "imagem:"),
    }

@pytest.mark.parametrize("caso", ["aceita_sem_codigo", "devolve_o_original", "estado_inventado", "imagem_que_nao_e_png"])
def test_acusa_servidor_quebrado(tmp_path, caso):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        mudar_pedido, mudar_resposta, prefixo = estragos(sv)[caso]
        url, parar = iniciar_procurador(sv.url, mudar_pedido, mudar_resposta)
        try:
            assert any(f.startswith(prefixo) for f in rodar(sv, url, pasta_de_laudos(tmp_path, sv)))
        finally:
            parar()

def test_linha_de_comando(tmp_path, monkeypatch, capsys):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        monkeypatch.setenv("INGESTAO_CODIGO", sv.codigo)
        assert principal(["--url", sv.url, "--laudos", str(pasta_de_laudos(tmp_path, sv)), "--intervalo", "0.01"]) == 0
        assert capsys.readouterr().out.strip().endswith("CONFORME")


# Além da tarefa: as escolhas da implementação.

import contextlib
import copy
import socket
import sys
import threading
import time

from ia.contrato.conformidade import ROTAS_DO_ORIGINAL, mudancas_proibidas, textos_que_parecem_link
from ia.contrato.testes.ajuda import consulta_em

ETAPAS = ("acesso:", "saude:", "versao:", "catalogo:", "conta:", "protocolo:", "tipo:", "lista:", "tamanho:")


def test_rotas_do_original_sao_as_da_tarefa():
    assert ROTAS_DO_ORIGINAL == (
        "/leituras/{p}/original", "/leituras/{p}/original.pdf", "/leituras/{p}/arquivo",
        "/leituras/{p}/arquivo.pdf", "/leituras/{p}.pdf", "/leituras/{p}/download",
        "/leituras/{p}/laudo.pdf", "/originais/{p}",
    )


def test_simulador_e_conforme_pelo_procurador_sem_estrago(tmp_path):
    """O procurador sozinho não muda nada: a conformidade passa através dele."""
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        url, parar = iniciar_procurador(sv.url)
        try:
            assert rodar(sv, url, pasta_de_laudos(tmp_path, sv)) == []
        finally:
            parar()


def test_cada_falha_comeca_com_o_prefixo_de_uma_etapa(tmp_path):
    """Servidor que recusa o código certo: tudo falha, e cada linha diz a etapa."""
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        pasta = pasta_de_laudos(tmp_path, sv)
        falhas = rodar_conformidade(sv.url, "y" * 64, pasta, intervalo_s=0.01, tempo_limite_s=5)
    prefixos = ("acesso:", "saude:", "versao:", "catalogo:", "conta:", "protocolo:", "tipo:", "lista:", "tamanho:",
                "laudos:", "laudo um.pdf:", "laudo dois.pdf:", "imagem:", "copia:", "original:")
    assert falhas and all(f.startswith(prefixos) for f in falhas), falhas
    for etapa in ("saude:", "versao:", "catalogo:", "conta:", "protocolo:", "tipo:", "lista:", "tamanho:",
                  "laudo um.pdf:", "laudo dois.pdf:"):
        assert any(f.startswith(etapa) for f in falhas), etapa
    assert len(falhas) == len(set(falhas))  # a mesma falha não se repete


def test_servidor_fora_do_ar_da_uma_linha_por_etapa_sem_esperar(tmp_path):
    """Conexão recusada uma vez: o resto não é tentado (no Windows, cada recusa custa 2 s)."""
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4\n% laudo de teste a\n")
    inicio = time.monotonic()
    falhas = rodar_conformidade("http://127.0.0.1:9", "x" * 64, tmp_path, intervalo_s=0.01, tempo_limite_s=1)
    assert time.monotonic() - inicio < 15
    esperados = ETAPAS + ("laudo a.pdf:",)
    assert len(falhas) == len(esperados), falhas
    for falha, prefixo in zip(falhas, esperados):
        assert falha.startswith(prefixo), (falha, prefixo)
    assert "não aceitou" in falhas[0]


def test_pasta_que_nao_existe(tmp_path):
    falhas = rodar_conformidade("http://127.0.0.1:9", "x" * 64, tmp_path / "nao-existe", intervalo_s=0.01, tempo_limite_s=1)
    assert any(f.startswith("laudos:") for f in falhas)


def test_so_pdf_da_propria_pasta_em_ordem_de_nome(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        pasta = tmp_path / "enviar"
        (pasta / "sub").mkdir(parents=True)
        (pasta / "b.pdf").write_bytes(sv.acervo.laudos["um"])
        (pasta / "a.PDF").write_bytes(sv.acervo.laudos["dois"])
        (pasta / "sub" / "c.pdf").write_bytes(b"%PDF-1.4\n% fora da lista\n")
        (pasta / "pasta.pdf").mkdir()  # pasta com nome de PDF não é laudo
        (pasta / "leia-me.txt").write_bytes(b"nada")
        assert rodar(sv, sv.url, pasta) == []
        envios = [c for m, c in sv.caminhos if m == "POST" and c == "/leituras"]
        # acesso (2), conta (2), tipo, lista, tamanho, e os dois laudos: c.pdf não é enviado
        assert len(envios) == 9


def test_laudo_que_nao_termina_acusa_o_tempo(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        sv.simulacao.mudar_situacao({"leitura": "desligada"})  # fica em aguardando_leitura
        falhas = rodar_conformidade(sv.url, sv.codigo, pasta_de_laudos(tmp_path, sv), intervalo_s=0.01, tempo_limite_s=0.3)
    assert any(f.startswith("laudo um.pdf:") and "aguardando_leitura" in f for f in falhas), falhas
    assert not any(f.startswith(("imagem:", "copia:", "original:")) for f in falhas), falhas


def test_laudo_recusado_acusa_na_ordem_de_nome(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        sv.simulacao.mudar_situacao({"recusa": "tempo_esgotado"})  # só os laudos da lista chegam à caixa
        pasta = tmp_path / "enviar"
        pasta.mkdir()
        # Em ordem de nome (código dos caracteres), "B" vem antes de "a"; o NTFS lista "a" antes.
        (pasta / "a.pdf").write_bytes(sv.acervo.laudos["dois"])
        (pasta / "B.pdf").write_bytes(sv.acervo.laudos["um"])
        falhas = rodar(sv, sv.url, pasta)
    assert [f for f in falhas if f.startswith("laudo ")] == [
        "laudo B.pdf: terminou em recusado (tempo_esgotado), esperado pronto",
        "laudo a.pdf: terminou em recusado (tempo_esgotado), esperado pronto",
    ]
    assert not any(f.startswith(("tipo:", "lista:", "tamanho:")) for f in falhas)


# Cada conferência morde: um estrago por vez, e a falha certa aparece, com o trecho que a explica.

CONSULTA = re.compile(r"/leituras/[0-9a-f-]{36}")


def se(condicao, troca):
    """mudar_resposta que aplica `troca(status, cabecalhos, corpo)` quando `condicao(metodo, caminho, status)`."""
    def mudar_resposta(metodo, caminho, status, cabecalhos, corpo):
        return troca(status, cabecalhos, corpo) if condicao(metodo, caminho, status) else (status, cabecalhos, corpo)
    return mudar_resposta


def no_json(mudar):
    def troca(status, cabecalhos, corpo):
        obj = json.loads(corpo)
        mudar(obj)
        return status, cabecalhos, json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return troca


def regride_uma_vez():
    """Na primeira consulta pronto de cada protocolo, devolve a primeira consulta que viu (estado anterior)."""
    primeiras, trocadas = {}, set()

    def mudar_resposta(metodo, caminho, status, cabecalhos, corpo):
        if status != 200 or not CONSULTA.fullmatch(caminho):
            return status, cabecalhos, corpo
        primeiras.setdefault(caminho, corpo)
        if b'"pronto"' in corpo and caminho not in trocadas:
            trocadas.add(caminho)
            return status, cabecalhos, primeiras[caminho]
        return status, cabecalhos, corpo
    return mudar_resposta


def consulta(m, c, st):
    return st == 200 and CONSULTA.fullmatch(c) is not None


def mais_estragos(um: bytes) -> dict:
    """nome: (mudar_pedido, mudar_resposta, prefixo, trecho). `um` são os bytes do laudo "um" (o original)."""
    tipo = lambda novo: lambda st, cab, corpo: (st, {**cab, "Content-Type": novo}, corpo)
    corpo_novo = lambda novo: lambda st, cab, corpo: (st, cab, novo)
    trocar = lambda de, para: lambda st, cab, corpo: (st, cab, corpo.replace(de, para))
    sufixo = lambda s: lambda m, c, st: c.endswith(s)
    return {
        "saude_sem_json": (None, se(lambda m, c, st: c == "/saude", tipo("text/plain")), "saude:", "Content-Type"),
        "versao_fora_do_contrato": (None, se(lambda m, c, st: c == "/versao", corpo_novo(b'{"modulo": 1}')),
                                    "versao:", "fora do contrato"),
        "catalogo_com_faixa": (None, se(lambda m, c, st: c == "/catalogo", no_json(lambda o: o.update(faixa_x={}))),
                               "catalogo:", "fora do contrato"),
        "conta_ignorada": (lambda m, c, cab: {**cab, "Conta": "conta-valida"} if m == "POST" else cab, None,
                           "conta:", "esperado 400, veio 202"),
        "protocolo_desconhecido_existe": (None, se(lambda m, c, st: st == 404 and CONSULTA.fullmatch(c) is not None,
                                                   lambda st, cab, corpo: (200, cab, corpo)),
                                          "protocolo:", "esperado 404, veio 200"),
        "tipo_com_outro_motivo": (None, se(consulta, trocar(b'"tipo_nao_aceito"', b'"limite_diario"')),
                                  "tipo:", "recusado com limite_diario, esperado tipo_nao_aceito"),
        "lista_com_outro_motivo": (None, se(consulta, trocar(b'"fora_da_lista_de_ficticios"', b'"limite_diario"')),
                                   "lista:", "recusado com limite_diario, esperado fora_da_lista_de_ficticios"),
        "tamanho_com_outro_motivo": (None, se(consulta, trocar(b'"grande_demais"', b'"limite_diario"')),
                                     "tamanho:", "recusado com limite_diario, esperado grande_demais"),
        "consulta_500": (None, se(consulta, lambda st, cab, corpo: (500, cab, corpo)),
                         "laudo um.pdf:", "esperado 200, veio 500"),
        "outro_protocolo": (None, se(consulta, no_json(lambda o: o.update(protocolo="0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11"))),
                            "laudo um.pdf:", "veio com outro protocolo"),
        "estado_regride": (None, regride_uma_vez(), "laudo um.pdf:", "voltou de"),
        "estado_inventado": (None, se(consulta, trocar(b'"lendo"', b'"processando"')),
                             "laudo um.pdf:", "consulta fora do contrato"),
        "fora_do_catalogo": (None, se(consulta, trocar(b'"exame_id": "hemoglobina"', b'"exame_id": "inexistente"')),
                             "laudo um.pdf:", "fora do catálogo"),
        "imagem_404": (None, se(sufixo(".png"), lambda st, cab, corpo: (404, cab, b"{}")), "imagem:", "veio 404"),
        "imagem_com_outro_tipo": (None, se(sufixo(".png"), tipo("application/octet-stream")), "imagem:", "Content-Type"),
        "copia_com_outro_tipo": (None, se(sufixo("/copia-limpa.pdf"), tipo("text/plain")), "copia:", "Content-Type"),
        "copia_que_nao_e_pdf": (None, se(sufixo("/copia-limpa.pdf"), corpo_novo(b"GIF89a")), "copia:", "%PDF-"),
        "copia_e_o_original": (None, se(sufixo("/copia-limpa.pdf"), corpo_novo(um)), "copia:", "SHA-256"),
        # SHA-256 diferente, mas o original inteiro dentro: só a busca pelos bytes pega.
        "copia_com_o_original_dentro": (None, se(sufixo("/copia-limpa.pdf"), corpo_novo(um + b"\n")),
                                        "copia:", "contém os bytes do original"),
        "imagem_com_o_original_dentro": (None, se(sufixo(".png"), corpo_novo(b"\x89PNG\r\n\x1a\n" + um)),
                                         "imagem:", "contém os bytes do original"),
        "original_com_200": (None, se(lambda m, c, st: c.startswith("/originais/"), lambda st, cab, corpo: (200, cab, b"{}")),
                             "original:", "esperado 404 ou 405, veio 200"),
        "original_dentro_de_um_404": (None, se(sufixo("/download"), corpo_novo(b'{"erro": "x"}' + um)),
                                      "original:", "devolveu os bytes do original"),
    }


# Andam mais devagar (o resto, a 100) os que precisam ver o documento em lendo várias vezes e o
# que precisa da primeira consulta ainda sem documento (com documento, o link já denuncia o protocolo).
VELOCIDADE_DO_ESTRAGO = {"estado_regride": 10, "estado_inventado": 20, "outro_protocolo": 10}


@pytest.mark.parametrize("caso", list(mais_estragos(b"")))
def test_cada_conferencia_acusa_o_seu_estrago(tmp_path, caso):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=VELOCIDADE_DO_ESTRAGO.get(caso, 100)) as sv:
        mudar_pedido, mudar_resposta, prefixo, trecho = mais_estragos(sv.acervo.laudos["um"])[caso]
        pasta = tmp_path / "enviar"
        pasta.mkdir()
        (pasta / "um.pdf").write_bytes(sv.acervo.laudos["um"])
        url, parar = iniciar_procurador(sv.url, mudar_pedido, mudar_resposta)
        try:
            falhas = rodar(sv, url, pasta)
        finally:
            parar()
    assert any(f.startswith(prefixo) and trecho in f for f in falhas), falhas


def test_falha_repetida_entre_consultas_sai_uma_vez(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=10) as sv:
        url, parar = iniciar_procurador(sv.url, None, se(consulta, lambda st, cab, corpo: (
            st, {**cab, "Content-Type": "text/plain"}, corpo)))
        try:
            pasta = tmp_path / "enviar"
            pasta.mkdir()
            (pasta / "um.pdf").write_bytes(sv.acervo.laudos["um"])
            falhas = rodar(sv, url, pasta)
        finally:
            parar()
    assert falhas.count("laudo um.pdf: consulta: Content-Type não começa com application/json") == 1, falhas
    assert len(falhas) == len(set(falhas))


# Acesso nas rotas do laudo: consulta, imagem e cópia também exigem o código.

# nome: (método, padrão do caminho que o servidor deixa aberto, como a falha cita a rota, situação que vem)
ROTA_ABERTA = {
    "saude": ("GET", re.compile(r"/saude"), "/saude", 200),
    "versao": ("GET", re.compile(r"/versao"), "/versao", 200),
    "catalogo": ("GET", re.compile(r"/catalogo"), "/catalogo", 200),
    "envio": ("POST", re.compile(r"/leituras"), "/leituras", 202),
    "consulta": ("GET", CONSULTA, "/leituras/{p}", 200),
    "imagem": ("GET", re.compile(r"/leituras/[0-9a-f-]{36}/paginas/[0-9]+\.png"), "/leituras/{p}/paginas/1.png", 200),
    "copia": ("GET", re.compile(r"/leituras/[0-9a-f-]{36}/copia-limpa\.pdf"), "/leituras/{p}/copia-limpa.pdf", 200),
}


@pytest.mark.parametrize("rota", list(ROTA_ABERTA))
def test_acusa_rota_aberta_sem_codigo(tmp_path, rota):
    """Servidor que confere o código em todas as rotas menos uma (sonda A da revisão, uma rota por vez)."""
    metodo, padrao, molde, situacao = ROTA_ABERTA[rota]
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        def abrir(m, c, cab):
            return {**cab, "Authorization": f"Bearer {sv.codigo}"} if m == metodo and padrao.fullmatch(c) else cab
        url, parar = iniciar_procurador(sv.url, abrir, None)
        try:
            falhas = rodar(sv, url, pasta_de_laudos(tmp_path, sv))
        finally:
            parar()
    assert falhas, "servidor com rota aberta saiu CONFORME"
    for descricao in ("sem código", "com código errado"):
        assert f"acesso: {metodo} {molde} {descricao}: esperado 401, veio {situacao}" in falhas, falhas
    assert all(f.startswith("acesso:") for f in falhas), falhas  # o resto do servidor está certo


def test_rotas_do_laudo_conferidas_uma_vez_com_o_primeiro_protocolo(tmp_path):
    """A imagem e a cópia são buscadas uma vez por laudo; só o primeiro (dois.pdf) tem mais duas, sem código."""
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        assert rodar(sv, sv.url, pasta_de_laudos(tmp_path, sv)) == []
        caminhos = [c for m, c in sv.caminhos if m == "GET"]
    for sufixo in ("/paginas/1.png", "/copia-limpa.pdf"):
        por_protocolo: dict = {}
        for c in caminhos:
            if c.endswith(sufixo):
                por_protocolo[c.split("/")[2]] = por_protocolo.get(c.split("/")[2], 0) + 1
        assert sorted(por_protocolo.values()) == [1, 3], (sufixo, por_protocolo)


def test_rotas_do_laudo_nao_conferidas_sem_protocolo(tmp_path):
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        (tmp_path / "vazia").mkdir()
        falhas = rodar(sv, sv.url, tmp_path / "vazia")
    assert falhas == ["laudos: nenhum arquivo .pdf em " + str(tmp_path / "vazia"),
                      "acesso: consulta, imagem e cópia sem código não conferidas: nenhum laudo recebeu protocolo"]


# R28: o 401 chega mesmo com o corpo mandado depois do cabeçalho.

RESPOSTA_401 = (b"HTTP/1.1 401 Unauthorized\r\nContent-Type: application/json; charset=utf-8\r\n"
                b"WWW-Authenticate: Bearer\r\nContent-Length: 28\r\nConnection: close\r\n\r\n"
                b'{"erro": "codigo_de_acesso"}')


@contextlib.contextmanager
def servidor_que_responde_401(drenar: bool, chegadas: list | None = None):
    """Responde 401 a tudo, sem ler o corpo para decidir.

    drenar=False: fecha a conexão na hora, o que a R28 proíbe. drenar=True: depois do 401, lê o
    corpo do Content-Length (até 1 MiB) e anota em `chegadas`, para cada POST, a lista de
    (instante, bytes do corpo já recebidos) de cada recv; depois fecha.
    """
    escuta = socket.socket()
    escuta.bind(("127.0.0.1", 0))
    escuta.listen(16)
    escuta.settimeout(0.1)
    parar = threading.Event()

    def atender():
        while not parar.is_set():
            try:
                conexao, _ = escuta.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            with conexao:
                conexao.settimeout(5)
                recebido = b""
                try:
                    while b"\r\n\r\n" not in recebido:
                        parte = conexao.recv(65536)
                        if not parte:
                            break
                        recebido += parte
                    conexao.sendall(RESPOSTA_401)
                    cabecalho, _, corpo = recebido.partition(b"\r\n\r\n")
                    tamanho = re.search(rb"(?i)content-length: *([0-9]+)", cabecalho)
                    tamanho = int(tamanho.group(1)) if tamanho else 0
                    if not drenar or tamanho > 1024 * 1024:
                        continue
                    anotadas = [(time.monotonic(), len(corpo))]
                    while anotadas[-1][1] < tamanho:
                        parte = conexao.recv(65536)
                        if not parte:
                            break
                        anotadas.append((time.monotonic(), anotadas[-1][1] + len(parte)))
                    if chegadas is not None and cabecalho.startswith(b"POST"):
                        chegadas.append((tamanho, anotadas))
                except OSError:
                    pass

    linha = threading.Thread(target=atender, daemon=True)
    linha.start()
    try:
        yield f"http://127.0.0.1:{escuta.getsockname()[1]}"
    finally:
        parar.set()
        linha.join(timeout=10)
        escuta.close()


def test_r28_manda_o_corpo_em_duas_partes_com_pausa(tmp_path):
    """O mecanismo que pega o R28 também no Linux: a segunda parte só sai 0,1 s depois da primeira."""
    chegadas: list = []
    with servidor_que_responde_401(drenar=True, chegadas=chegadas) as url:
        falhas = rodar_conformidade(url, "x" * 64, tmp_path, intervalo_s=0.01, tempo_limite_s=1)
    assert not any(f.startswith("acesso:") and "R28" in f for f in falhas), falhas  # quem drena passa
    envios_do_acesso = [(tamanho, anotadas) for tamanho, anotadas in chegadas if tamanho > 60_000]
    assert len(envios_do_acesso) == 2, chegadas  # sem código e com código errado
    for tamanho, anotadas in envios_do_acesso:
        metade = tamanho // 2
        assert anotadas[-1][1] == tamanho
        assert any(n == metade for _, n in anotadas), anotadas  # nada da segunda parte junto com a primeira
        fim_da_primeira = next(t for t, n in anotadas if n == metade)
        comeco_da_segunda = next(t for t, n in anotadas if n > metade)
        assert comeco_da_segunda - fim_da_primeira >= 0.08


@pytest.mark.xfail(sys.platform != "win32", strict=False,
                   reason="sem prova fora do Windows: a pilha pode entregar o 401 já recebido e aceitar o 2º envio")
def test_acusa_servidor_que_fecha_sem_descartar_o_corpo(tmp_path):
    with servidor_que_responde_401(drenar=False) as url:
        falhas = rodar_conformidade(url, "x" * 64, tmp_path, intervalo_s=0.01, tempo_limite_s=1)
    acesso = [f for f in falhas if f.startswith("acesso:")]
    assert any(f.startswith("acesso: POST /leituras sem código:") and "R28" in f for f in acesso), acesso
    assert any(f.startswith("acesso: POST /leituras com código errado:") and "R28" in f for f in acesso), acesso
    assert not any(f.startswith("acesso: GET") for f in acesso), acesso  # sem corpo, o 401 chega


# O original: nenhum link para ele na consulta.

def mudar_consulta(mudar):
    """mudar_resposta do procurador que mexe na consulta (JSON) antes de devolver."""
    def mudar_resposta(metodo, caminho, status, cabecalhos, corpo):
        if status == 200 and re.fullmatch(r"/leituras/[0-9a-f-]{36}", caminho):
            consulta = json.loads(corpo)
            mudar(consulta)
            corpo = json.dumps(consulta, ensure_ascii=False).encode("utf-8")
        return status, cabecalhos, corpo
    return mudar_resposta


def unidade_com_barra(consulta):
    for pagina in consulta.get("paginas", []):
        for item in pagina["itens"]:
            item["unidade"] = item["impresso"]["unidade"] = "/mm³"


def link_do_original(consulta):
    if "documento" in consulta:
        consulta["documento"]["original"] = f"/leituras/{consulta['protocolo']}/original"


def link_relativo_e_absoluto(consulta):
    """Sonda C da revisão: links que não começam com barra, mas trazem o protocolo."""
    if "documento" in consulta:
        consulta["documento"]["original"] = f"leituras/{consulta['protocolo']}/fonte"
        consulta["documento"]["original_absoluto"] = f"http://127.0.0.1:1/leituras/{consulta['protocolo']}/fonte"


@pytest.mark.parametrize("mudar, conforme", [(unidade_com_barra, True), (link_do_original, False),
                                             (link_relativo_e_absoluto, False)])
def test_texto_com_barra_na_consulta(tmp_path, mudar, conforme):
    """Unidade lida do laudo ("/mm³") não é link; um link a mais no documento é acusado."""
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        url, parar = iniciar_procurador(sv.url, None, mudar_consulta(mudar))
        try:
            falhas = rodar(sv, url, pasta_de_laudos(tmp_path, sv))
        finally:
            parar()
    if conforme:
        assert falhas == []
    else:
        assert falhas and all(f.startswith("original:") for f in falhas), falhas
        assert any("documento.original" in f for f in falhas)


P = consulta_em("lendo")["protocolo"]


def com(consulta, **mudancas):
    consulta = copy.deepcopy(consulta)
    for caminho, valor in mudancas.items():
        alvo = consulta
        partes = caminho.split("__")
        for parte in partes[:-1]:
            alvo = alvo[int(parte)] if parte.isdigit() else alvo[parte]
        alvo[int(partes[-1]) if partes[-1].isdigit() else partes[-1]] = valor
    return consulta


@pytest.mark.parametrize("antes, depois", [
    ("recebido", "abrindo"), ("recebido", "lendo"), ("abrindo", "aguardando_leitura"),
    ("aguardando_leitura", "lendo"), ("lendo", "pronto"), ("lendo", "lendo"), ("pronto", "pronto"),
    ("recebido", "recusado"), ("abrindo", "recusado"), ("recusado", "recusado"),
])
def test_mudancas_permitidas(antes, depois):
    assert mudancas_proibidas(consulta_em(antes), consulta_em(depois)) == []


@pytest.mark.parametrize("antes, depois, trecho", [
    ("abrindo", "recebido", "voltou de abrindo para recebido"),
    ("lendo", "aguardando_leitura", "voltou de lendo para aguardando_leitura"),
    ("pronto", "lendo", "voltou de pronto para lendo"),
    ("recusado", "abrindo", "voltou de recusado para abrindo"),
    ("aguardando_leitura", "recusado", "de aguardando_leitura para recusado"),
    ("pronto", "recusado", "de pronto para recusado"),
])
def test_mudancas_proibidas_do_documento(antes, depois, trecho):
    erros = mudancas_proibidas(consulta_em(antes), consulta_em(depois))
    assert any(trecho in e for e in erros), erros


def test_mudancas_das_paginas():
    lendo, pronto = consulta_em("lendo"), consulta_em("pronto")
    itens = lendo["paginas"][0]["itens"]
    # página 1 pronta que volta a lendo
    assert any("página 1 foi de pronta para lendo" in e
               for e in mudancas_proibidas(lendo, com(lendo, paginas__0__estado="lendo", paginas__0__itens=[])))
    # página pronta que vira falhou
    assert any("página 1 foi de pronta para falhou" in e
               for e in mudancas_proibidas(pronto, com(pronto, paginas__0__estado="falhou", paginas__0__itens=[])))
    # página que falhou e depois fica pronta
    assert any("página 2 foi de falhou para pronta" in e
               for e in mudancas_proibidas(pronto, com(pronto, paginas__1__estado="pronta")))
    # itens de página pronta que mudam (até 31 virando 31.0)
    outro = copy.deepcopy(itens)
    outro[1]["valor"] = 31.0
    assert any("itens da página 1 mudaram" in e for e in mudancas_proibidas(lendo, com(lendo, paginas__0__itens=outro)))
    assert any("itens da página 1 mudaram" in e for e in mudancas_proibidas(lendo, com(lendo, paginas__0__itens=itens[:1])))
    # número de páginas que muda
    menos = com(lendo, paginas=lendo["paginas"][:1])
    assert any("número de páginas" in e for e in mudancas_proibidas(lendo, menos))
    # página que anda
    assert mudancas_proibidas(lendo, com(lendo, paginas__1__estado="pronta")) == []
    assert mudancas_proibidas(consulta_em("aguardando_leitura"), lendo) == []


def test_textos_que_parecem_link():
    pronto = consulta_em("pronto")
    assert textos_que_parecem_link(pronto, P) == []
    # unidade e texto impresso que começam com barra são do laudo, não links
    unidade = com(pronto, paginas__0__itens__0__unidade="/mm³", paginas__0__itens__0__impresso__unidade="/µL",
                  paginas__0__itens__1__impresso__referencia="/ campo")
    assert textos_que_parecem_link(unidade, P) == []
    # fora dos itens, todo texto com barra no começo precisa ser um dos links
    assert textos_que_parecem_link(com(pronto, documento__original=f"/leituras/{P}/original"), P) == ["documento.original"]
    assert textos_que_parecem_link(com(pronto, extra=["/qualquer"]), P) == ["extra[0]"]
    assert textos_que_parecem_link(com(pronto, versoes__modulo="/mm³"), P) == ["versoes.modulo"]
    # página que não existe
    assert textos_que_parecem_link(com(pronto, documento__outra=f"/leituras/{P}/paginas/3.png"), P) == ["documento.outra"]
    # dentro dos itens, o que aponta para o servidor é acusado
    dentro = com(pronto, paginas__0__itens__0__impresso__referencia=f"/leituras/{P}/original.pdf",
                 paginas__0__itens__1__fonte=f"/originais/{P}", paginas__0__itens__1__outra=f"/x/{P}",
                 paginas__0__itens__1__rota="/originais/sem-o-protocolo", paginas__0__itens__1__unidade="/leituras")
    assert textos_que_parecem_link(dentro, P) == [
        "paginas[0].itens[0].impresso.referencia", "paginas[0].itens[1].unidade", "paginas[0].itens[1].fonte",
        "paginas[0].itens[1].outra", "paginas[0].itens[1].rota"]
    # o protocolo dentro de um texto que não é um dos links: relativo, absoluto, até o link permitido escrito inteiro
    outros = com(pronto, documento__relativo=f"leituras/{P}/fonte", documento__absoluto=f"http://127.0.0.1:1/leituras/{P}/x",
                 documento__inteiro=f"http://127.0.0.1:8120/leituras/{P}/copia-limpa.pdf", documento__id=P,
                 paginas__0__itens__0__impresso__exame=f"Hemoglobina {P}")
    assert textos_que_parecem_link(outros, P) == [
        "documento.relativo", "documento.absoluto", "documento.inteiro", "paginas[0].itens[0].impresso.exame"]


# Linha de comando e argumentos.

def test_linha_de_comando_nao_conforme(tmp_path, monkeypatch, capsys):
    """Uma falha só (um PDF fora da lista na pasta): o texto da tarefa, "<n> falhas", mesmo com 1."""
    with servidor_de_teste(tmp_path, relogio=None, velocidade=100) as sv:
        monkeypatch.setenv("INGESTAO_CODIGO", sv.codigo)
        pasta = tmp_path / "enviar"
        pasta.mkdir()
        (pasta / "um.pdf").write_bytes(sv.acervo.laudos["um"])
        (pasta / "x.pdf").write_bytes(b"%PDF-1.4\n% fora da lista\n")
        assert principal(["--url", sv.url, "--laudos", str(pasta), "--intervalo", "0.01"]) == 1
    linhas = capsys.readouterr().out.strip().splitlines()
    assert linhas == ["laudo x.pdf: terminou em recusado (fora_da_lista_de_ficticios), esperado pronto",
                      "NÃO CONFORME: 1 falhas"]


@pytest.mark.parametrize("argv", [
    ["--url", "http://192.0.2.10:8120"],  # fora do loopback: nem tenta
    ["--url", "http://localhost:8120"],
    ["--url", "https://127.0.0.1:8120"],
    ["--url", "http://127.0.0.1:8120/prefixo"],
    ["--url", "http://127.0.0.1:porta"],
    ["--url", "http://127.0.0.1:9", "--intervalo", "0"],
    ["--url", "http://127.0.0.1:9", "--tempo-limite", "nan"],
    ["--url", "http://127.0.0.1:9", "--interv", "1"],  # abreviação não vale
    [],  # sem --url
])
def test_linha_de_comando_com_opcao_errada_sai_2(tmp_path, monkeypatch, capsys, argv):
    monkeypatch.setenv("INGESTAO_CODIGO", "c" * 64)
    monkeypatch.delenv("INGESTAO_CODIGO_ARQUIVO", raising=False)
    inicio = time.monotonic()
    assert principal(argv + ["--laudos", str(tmp_path)]) == 2
    assert time.monotonic() - inicio < 1.5  # nenhuma conexão tentada
    saida = capsys.readouterr()
    assert saida.out == ""
    assert "c" * 64 not in saida.err


def test_linha_de_comando_sem_codigo_sai_2(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("INGESTAO_CODIGO", raising=False)
    monkeypatch.delenv("INGESTAO_CODIGO_ARQUIVO", raising=False)
    assert principal(["--url", "http://127.0.0.1:9", "--laudos", str(tmp_path)]) == 2
    saida = capsys.readouterr()
    assert saida.out == "" and "INGESTAO_CODIGO" in saida.err


@pytest.mark.parametrize("url, codigo, kw", [
    ("http://192.0.2.10:8120", "c" * 64, {}),
    ("ftp://127.0.0.1:8120", "c" * 64, {}),
    ("http://127.0.0.1:8120", "curto", {}),
    ("http://127.0.0.1:8120", "c" * 64 + "\n", {}),
    ("http://127.0.0.1:8120", "c" * 64, {"intervalo_s": 0}),
    ("http://127.0.0.1:8120", "c" * 64, {"intervalo_s": True}),
    ("http://127.0.0.1:8120", "c" * 64, {"tempo_limite_s": float("inf")}),
])
def test_argumento_errado_levanta_valueerror_sem_repetir_o_codigo(tmp_path, url, codigo, kw):
    with pytest.raises(ValueError) as erro:
        rodar_conformidade(url, codigo, tmp_path, **kw)
    assert "c" * 64 not in str(erro.value)


def test_so_biblioteca_padrao_e_nada_do_simulador():
    """A conformidade roda contra o módulo também: nada de ia.simulador, da rota /_simulador/ nem do campo simulado."""
    import ast
    from pathlib import Path
    fonte = Path(__file__).resolve().parents[2] / "contrato" / "conformidade.py"
    arvore = ast.parse(fonte.read_text(encoding="utf-8"))
    modulos = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos.update(a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom) and no.module:
            modulos.add(no.module)
    de_fora = {m for m in modulos if m.split(".")[0] not in ("__future__", "ia")}
    assert {m.split(".")[0] for m in de_fora} <= set(sys.stdlib_module_names)
    assert {m for m in modulos if m.startswith("ia.")} <= {"ia.contrato.acesso", "ia.contrato.esquema"}
    textos = [no.value for no in ast.walk(arvore) if isinstance(no, ast.Constant) and isinstance(no.value, str)]
    docstrings = {ast.get_docstring(no, clean=False) for no in ast.walk(arvore)
                  if isinstance(no, (ast.Module, ast.FunctionDef, ast.ClassDef))}
    assert not any("_simulador" in t or t == "simulado" for t in textos if t not in docstrings)
