"""Prepara um acesso da demonstração pela API do back, como uma pessoa faria.

Adaptado de backend/docs/roteiro/conferir_ponta_a_ponta.py, do Kristen: o mesmo caminho de entrada (link por
e-mail e código do aparelho por SMS, lidos da caixa de saída), a criação do histórico com as duas provas, a
fila do revisor, o convite à profissional e o envio e a conferência dos laudos do histórico.
Só dado fictício: contatos em @exemplo.invalid.
"""
import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from painel import caixa as caixa_de_saida
from painel.estoque import Acesso

PROVA = b"\x89PNG\r\n\x1a\n\x00\x00\x00\r"  # a mesma "prova" fictícia do roteiro do back: só o início de um PNG
NOME_DA_PROFISSIONAL = "Profissional da demonstração"
NOME_DA_ESCOLA = "Escola da demonstração"
SOBRE_A_CRIANCA = (
    "{nome} entende melhor frases curtas, com uma instrução de cada vez. Barulho alto e mudança de rotina sem "
    "aviso a deixam agitada. O que acalma: um canto mais quieto e o fone abafador que fica na mochila. Ela gosta "
    "de desenhar e costuma contar o dia pelos desenhos.")
AVISO_PARA_A_ESCOLA = (
    "Para a escola: nesta fase, {nome} acompanha melhor a aula quando a sequência do dia é mostrada antes, com "
    "imagens. Se ela ficar agitada, ofereçam o canto quieto antes de insistir na tarefa. O que notarem de "
    "diferente, registrem aqui como observação.")
APARELHO = "painel-da-demonstracao"
FIM_DA_LEITURA = ("aguardando_conferencia", "sem_leitura_automatica", "recusado")


class ErroAoPreparar(Exception):
    pass


def celular_ficticio():
    """Celular no formato do back que não é de ninguém: no Brasil, depois do 9 vem 6, 7, 8 ou 9, e aqui vem 0."""
    return "+553490" + f"{secrets.randbelow(10_000_000):07d}"


class _CookieMesmoSemHttps(http.cookiejar.DefaultCookiePolicy):
    """O painel fala com a API pela rede interna do compose, em http; o cookie de sessão vem com Secure."""

    def return_ok_secure(self, cookie, request):
        return True


class Pessoa:
    def __init__(self, papel, base, origem, email=None, celular=None, esperar=time.sleep, tentativas=6):
        self.papel = papel
        self.base = base.rstrip("/")
        self.origem = origem
        self.email = email or f"{papel}-{secrets.token_hex(4)}@exemplo.invalid"
        self.celular = celular or celular_ficticio()
        self.esperar = esperar
        self.tentativas = tentativas
        self._abridor = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar(policy=_CookieMesmoSemHttps())))

    def chamar(self, metodo, caminho, corpo=None, cru=None, tipo=None):
        dados, cabecalhos = None, {"Origin": self.origem}
        if cru is not None:
            dados, cabecalhos["Content-Type"] = cru, tipo
        elif corpo is not None:
            dados, cabecalhos["Content-Type"] = json.dumps(corpo).encode("utf-8"), "application/json"
        status, carga, tipo_resposta = 0, b"", ""
        for _ in range(self.tentativas):
            pedido = urllib.request.Request(self.base + caminho, data=dados, headers=cabecalhos, method=metodo)
            try:
                with self._abridor.open(pedido, timeout=180) as r:
                    status, carga, tipo_resposta = r.status, r.read(), r.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                status, carga, tipo_resposta = e.code, e.read(), e.headers.get("Content-Type", "")
            if status != 429:
                break
            self.esperar(61)  # limite de entradas por minuto do back
        resposta = json.loads(carga) if carga and "json" in tipo_resposta else carga
        return status, resposta

    def exigir(self, esperado, metodo, caminho, **kwargs):
        status, resposta = self.chamar(metodo, caminho, **kwargs)
        if status not in (esperado if isinstance(esperado, tuple) else (esperado,)):
            raise ErroAoPreparar(f"{self.papel}: {metodo} {caminho.split('?')[0]} devolveu {status}")
        return status, resposta


def _codigo(texto):
    corpo = texto.partition("\n\n")[2]
    achado = caixa_de_saida.CODIGO.search(caixa_de_saida.LINK.sub(" ", corpo))
    if not achado:
        raise ErroAoPreparar("aviso sem código")
    return achado.group(1)


def _fragmento(texto, marcador):
    return texto.split(marcador, 1)[1].split()[0].strip()


def entrar(pessoa, caixa):
    t0 = time.time() - 1
    pessoa.exigir(202, "POST", "/auth/link", corpo={"email": pessoa.email, "celular": pessoa.celular})
    token = _fragmento(caixa_de_saida.ultima_mensagem(caixa, pessoa.email, t0), "#t=")
    t1 = time.time() - 1
    status, _ = pessoa.exigir((202, 204), "POST", "/auth/link/confirm", corpo={"token": token, "deviceId": APARELHO})
    if status == 202:
        codigo = _codigo(caixa_de_saida.ultima_mensagem(caixa, pessoa.celular, t1))
        pessoa.exigir(204, "POST", "/auth/device/confirm",
                      corpo={"token": token, "deviceId": APARELHO, "codigo": codigo})


def _multipart(campos, arquivos):
    fronteira = "fronteira" + secrets.token_hex(8)
    saida = b""
    for chave, valor in campos.items():
        saida += f"--{fronteira}\r\nContent-Disposition: form-data; name=\"{chave}\"\r\n\r\n{valor}\r\n".encode("utf-8")
    for chave, (nome, dados) in arquivos.items():
        saida += (f"--{fronteira}\r\nContent-Disposition: form-data; name=\"{chave}\"; filename=\"{nome}\"\r\n"
                  "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8") + dados + b"\r\n"
    return saida + f"--{fronteira}--\r\n".encode("utf-8"), f"multipart/form-data; boundary={fronteira}"


def _quando(item):
    try:
        return datetime.fromisoformat(item.get("criadoEm") or "")
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _aprovar(revisor, tipo, sujeito=None, nome=None, desde=None, extra=None):
    """Aprova o pedido da fila do time que é deste acesso.

    No back real o pedido de vínculo traz o id do vínculo (não o da criança) e nome vazio; por isso, com
    `desde`, só valem pedidos criados depois desse momento e, sem id nem nome que bata, vale o mais novo.
    O painel prepara um acesso de cada vez."""
    _, pagina = revisor.exigir(200, "GET", f"/review/queue?tipo={tipo}")
    itens = list(pagina["items"])
    while pagina.get("nextCursor"):
        _, pagina = revisor.exigir(200, "GET", f"/review/queue?tipo={tipo}&cursor={pagina['nextCursor']}")
        itens += pagina["items"]
    if desde is not None:
        itens = [i for i in itens if _quando(i) >= desde]
    filtros = [lambda i: sujeito is not None and i.get("subjectId") == sujeito,
               lambda i: nome is not None and i.get("nome") == nome]
    if desde is not None:
        filtros.append(lambda i: True)
    candidatos = []
    for filtro in filtros:
        candidatos = sorted((i for i in itens if filtro(i)), key=_quando)
        if candidatos:
            break
    if not candidatos:
        raise ErroAoPreparar(f"revisor: nenhum pedido de {tipo} para aprovar")
    corpo = {"decisao": "aprovado", "base": "Demonstração com dados fictícios.", **(extra or {})}
    revisor.exigir(204, "POST", f"/review/{candidatos[-1]['itemId']}/decision", corpo=corpo)


def _aceitar_convite(mae, crianca, convidado, tipo, nivel, caixa, nome):
    t0 = time.time() - 1
    mae.exigir(201, "POST", f"/children/{crianca}/invites",
               corpo={"contato": convidado.email, "tipoContato": "email", "tipoUsuario": tipo, "nivel": nivel})
    token = _fragmento(caixa_de_saida.ultima_mensagem(caixa, convidado.email, t0), "#c=")
    t1 = time.time() - 1
    convidado.exigir(202, "POST", f"/invites/{token}/accept", corpo={"contato": convidado.email})
    codigo = _codigo(caixa_de_saida.ultima_mensagem(caixa, convidado.email, t1))
    corpo = {"codigo": codigo, "nome": nome, "email": convidado.email, "celular": convidado.celular,
             "deviceId": APARELHO}
    t2 = time.time() - 1
    status, resposta = convidado.exigir((202, 204), "POST", f"/invites/{token}/accept", corpo=corpo)
    if status == 202:
        outro = _codigo(caixa_de_saida.ultima_mensagem(caixa, convidado.celular, t2))
        convidado.exigir(204, "POST", f"/invites/{token}/accept", corpo={**corpo, "codigoDoOutroContato": outro})


def _enviar_e_conferir(profissional, crianca, pdf, data_coleta, esperar):
    _, enviado = profissional.exigir(202, "POST", f"/children/{crianca}/documents", cru=pdf, tipo="application/pdf")
    documento = enviado["documentId"]
    estado = None
    for _ in range(90):
        estado = profissional.exigir(200, "GET", f"/documents/{documento}")[1]["status"]
        if estado in FIM_DA_LEITURA:
            break
        esperar(2)
    if estado != "aguardando_conferencia":
        raise ErroAoPreparar(f"laudo do histórico não ficou para conferência: {estado}")
    _, leituras = profissional.exigir(200, "GET", f"/documents/{documento}/readings")
    for pagina in leituras["paginas"]:
        for item in pagina["itens"]:
            if item["situacao"] != "confirmar":
                continue
            decisao = ({"decisao": "corrigido", "valorCorrigido": item["valor"]}
                       if item.get("exameId") and item.get("valor") is not None else {"decisao": "nao_e_exame"})
            profissional.exigir(204, "POST", f"/readings/{item['readingId']}/decision", corpo=decisao)
        if pagina["estado"] == "pronta":
            profissional.exigir(201, "POST", f"/documents/{documento}/pages/{pagina['numero']}/confirm",
                                corpo={"dataColeta": data_coleta})


def preparar(base, origem, caixa, revisor, roteiro, para_enviar, prova=PROVA, esperar=time.sleep):
    """Cria a mãe, a criança aprovada, a profissional com selo, o histórico com os laudos já conferidos e a
    escola, com o cartão da criança e um aviso da profissional."""
    mae = Pessoa("mae", base, origem, esperar=esperar)
    entrar(mae, caixa)
    corpo, tipo = _multipart({"nome": roteiro["crianca"], "dataNascimento": roteiro["nascimento"]},
                             {"certidao": ("certidao.png", prova), "documentoResponsavel": ("documento.png", prova)})
    antes_da_crianca = datetime.now(timezone.utc) - timedelta(seconds=5)
    _, criado = mae.exigir(201, "POST", "/children", cru=corpo, tipo=tipo)
    crianca = criado["childId"]
    _aprovar(revisor, "vinculo", sujeito=crianca, desde=antes_da_crianca)
    profissional = Pessoa("profissional", base, origem, esperar=esperar)
    antes_do_convite = datetime.now(timezone.utc) - timedelta(seconds=5)
    _aceitar_convite(mae, crianca, profissional, "profissional", "tudo", caixa, NOME_DA_PROFISSIONAL)
    _aprovar(revisor, "selo", nome=NOME_DA_PROFISSIONAL, desde=antes_do_convite,
             extra={"conselho": "CRM", "numero": "000000", "uf": "MG"})
    for rel in roteiro["historico"]:
        _enviar_e_conferir(profissional, crianca, (Path(para_enviar) / rel).read_bytes(), roteiro["datas"][rel], esperar)
    # a escola: a mãe escreve o cartão e convida; a profissional manda o aviso depois, com a escola já dentro
    nome = roteiro["crianca"].split()[0]
    mae.exigir(201, "POST", f"/children/{crianca}/about", corpo={"conteudo": SOBRE_A_CRIANCA.format(nome=nome)})
    escola = Pessoa("escola", base, origem, esperar=esperar)
    _aceitar_convite(mae, crianca, escola, "escola", "essencial", caixa, NOME_DA_ESCOLA)
    profissional.exigir(201, "POST", f"/children/{crianca}/alerts",
                        corpo={"texto": AVISO_PARA_A_ESCOLA.format(nome=nome), "destinatarios": "todos"})
    return Acesso(mae_email=mae.email, mae_celular=mae.celular, prof_email=profissional.email,
                  prof_celular=profissional.celular, crianca_id=crianca, criado_em=time.time(),
                  escola_email=escola.email, escola_celular=escola.celular)
