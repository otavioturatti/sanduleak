"""A consulta, a versão e a saúde no formato do contrato (seções 8.2 a 8.4 do desenho; Tarefa 10 do plano do módulo).

Tudo sai do que o comandante já sabe: o diário de cada envio, o que ele guardou na guarda e o que ele
aprendeu da caixa e da leitura. Nada aqui fala com a rede nem grava nada.

Consulta (`montar_consulta`), lida do diário uma vez só por chamada, para o estado do documento e o das
páginas saírem do mesmo instante:
- `versoes.modulo` sempre. Com recusa vinda da caixa (fora de RECUSAS_ANTES_DA_CAIXA, ou depois de a
  caixa ter atendido), também `imagem_da_caixa` (a versão conhecida, ou `desconhecida`) e `isolamento`.
  A partir de `aguardando_leitura`, `imagem_da_caixa` e `isolamento` do evento `aberto`. Em `lendo` e
  `pronto`, as versões da leitura da última página lida que tem resultado guardado; sem ela, da versão
  conhecida da leitura; sem as duas, `desconhecida`. `servidor_do_modelo` nulo na leitura fica de fora.
- `documento` e `paginas` só a partir de `aguardando_leitura`. O cabeçalho do documento só em `pronto`,
  de `documento.json`, com a data da coleta sem os ajustes.
- Cada página: `numero`, `estado`, `imagem`, `endireitada` (falso antes da leitura) e `itens` (só na
  página `pronta`, cada item com as chaves de 8.3 e o `impresso` no formato do contrato por
  `ia.contrato.impresso.impresso_para_contrato`, R22). `descartados`, `tempos` e o cabeçalho da página
  nunca aparecem. O resultado guardado continua com o `impresso` cru.
- Protocolo fora do formato ou sem diário: None, sem tocar no diário (consultar um protocolo inventado
  não cria trava nem nada, e não vaza memória).
- Página pronta sem resultado legível, ou `pronto` sem `documento.json`: a exceção sobe (o serviço
  responde 500). A consulta nunca inventa uma página vazia. Página que falhou com resultado ausente, que
  não decifra ou ilegível: conta como sem resultado (`endireitada` falso), e a consulta segue válida.

`montar_versao`: os nove textos de /versao, `desconhecida` no que nunca foi visto. `montar_saude`: o que o
comandante sabe, sem perguntar nada a ninguém (quem pergunta é o despachante, a cada saude_intervalo_s);
`modulo` falso enquanto há erro do próprio módulo (R37); leitura falsa força o modelo falso.

Só biblioteca padrão, ia.contrato e o próprio ia.modulo.
"""
from __future__ import annotations

import json

from ia.contrato.esquema import ISOLAMENTO, RECUSAS_ANTES_DA_CAIXA, protocolo_valido
from ia.contrato.impresso import impresso_para_contrato
from ia.modulo import VERSAO
# Nomes da guarda e o estado público vêm do comandante, para a consulta nunca divergir dele.
from ia.modulo.comandante import Comandante, _estado_publico, _nome_do_documento, _nome_do_resultado
from ia.modulo.estado import Documento, _nome_do_evento
from ia.modulo.guarda import ObjetoCorrompido

DESCONHECIDA = "desconhecida"
CHAVES_DO_ITEM = ("ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao",
                  "situacao", "motivos", "ajustes")
_ESTADOS_COM_A_LEITURA = ("lendo", "pronto")


class ResultadoIlegivel(Exception):
    """Um objeto que o comandante guardou não é o JSON esperado. Mensagem de vocabulário fechado."""


# Apoio.

def protocolo_conhecido(c: Comandante, protocolo: object) -> bool:
    """Se o protocolo tem diário. Olha só o primeiro evento na guarda: não abre o diário nem cria trava."""
    return protocolo_valido(protocolo) and c.guarda.existe(_nome_do_evento(protocolo, 1))  # type: ignore[arg-type]


def _json_guardado(c: Comandante, nome: str, *, obrigatorio: bool) -> dict | None:
    """O objeto JSON que o comandante guardou em `nome`. Ausente, que não decifra ou que não é o JSON
    esperado: None, ou a exceção, se `obrigatorio` (página pronta e documento em `pronto`)."""
    try:
        dados = c.guarda.ler(nome)
    except (FileNotFoundError, ObjetoCorrompido):
        if obrigatorio:
            raise
        return None
    objeto: object = None
    try:
        objeto = json.loads(dados.decode("ascii"))  # o comandante guarda em JSON ASCII
    except ValueError:  # UnicodeDecodeError e JSONDecodeError
        objeto = None
    if not isinstance(objeto, dict):
        if obrigatorio:
            raise ResultadoIlegivel("resultado_ilegivel")
        return None
    return objeto


def _texto(valor: object) -> str | None:
    return valor if isinstance(valor, str) and valor else None


def _versao_em_texto(valor: object) -> str | None:
    """Texto não vazio como veio (página lida), ou o `versao` de um objeto (/versao da leitura)."""
    if isinstance(valor, dict):
        return _texto(valor.get("versao"))
    return _texto(valor)


def _servidor_do_modelo(valor: object) -> str | None:
    """"programa versão" do /versao da leitura, ou o texto da página lida; None se veio nulo ou torto."""
    if isinstance(valor, dict):
        programa, versao = _texto(valor.get("programa")), _texto(valor.get("versao"))
        return f"{programa} {versao}" if programa is not None and versao is not None else None
    return _texto(valor)


def _versoes_da_leitura(c: Comandante, fonte: object) -> dict:
    """As versões da leitura, na ordem do contrato, a partir de uma página lida ou da versão conhecida.

    Sem fonte, todas `desconhecida`. Com fonte, cada uma que falte é `desconhecida`, menos o servidor do
    modelo, que fica de fora quando a leitura não o informou. O catálogo, se a fonte não traz, vem da versão
    do último catálogo conhecido.
    """
    versoes: dict[str, str] = {}
    if not isinstance(fonte, dict):
        fonte = None
    for chave in ("leitura", "modelo"):
        versoes[chave] = (_versao_em_texto(fonte.get(chave)) if fonte else None) or DESCONHECIDA
    if fonte is None:
        versoes["servidor_do_modelo"] = DESCONHECIDA
    else:
        servidor = _servidor_do_modelo(fonte.get("servidor_do_modelo"))
        if servidor is not None:
            versoes["servidor_do_modelo"] = servidor
    for chave in ("pedido", "regras", "catalogo"):
        versoes[chave] = (_versao_em_texto(fonte.get(chave)) if fonte else None) or DESCONHECIDA
    if versoes["catalogo"] == DESCONHECIDA:
        catalogo = c.catalogo_conhecido
        versoes["catalogo"] = (_texto(catalogo.get("versao")) if isinstance(catalogo, dict) else None) or DESCONHECIDA
    return versoes


def _item(item: dict) -> dict:
    """Um item da página lida com as chaves de 8.3; o `impresso` no formato do contrato (R22)."""
    saida = {chave: item.get(chave) for chave in CHAVES_DO_ITEM}
    saida["impresso"] = impresso_para_contrato(item.get("impresso"))
    saida["motivos"] = list(item.get("motivos") or [])
    saida["ajustes"] = list(item.get("ajustes") or [])
    return saida


def _estado_da_pagina(doc: Documento, n: int) -> str:
    return doc.lidas.get(n) or ("lendo" if n in doc.enviadas else "aguardando")


# O contrato.

def montar_consulta(c: Comandante, protocolo: str) -> dict | None:
    """GET /leituras/{protocolo}: os campos por estado do contrato; None para protocolo desconhecido."""
    if not protocolo_conhecido(c, protocolo):
        return None
    doc = c.documento(protocolo)
    if doc is None:
        return None
    estado = _estado_publico(doc)
    versoes: dict[str, str] = {"modulo": VERSAO}
    resposta: dict = {"protocolo": protocolo, "estado": estado}
    if estado == "recusado":
        resposta["recusa"] = doc.recusa
        if doc.recusa not in RECUSAS_ANTES_DA_CAIXA or doc.abrindo:
            versoes["imagem_da_caixa"] = c.versao_caixa_conhecida or DESCONHECIDA
            versoes["isolamento"] = ISOLAMENTO
        resposta["versoes"] = versoes
        return resposta
    if doc.paginas is None:  # recebido e abrindo
        resposta["versoes"] = versoes
        return resposta

    versoes["imagem_da_caixa"] = doc.versao_caixa or DESCONHECIDA
    versoes["isolamento"] = doc.isolamento or ISOLAMENTO
    # O resultado de cada página lida. Pronta tem de ter resultado; falhou pode não ter (falha do módulo).
    resultados = {n: _json_guardado(c, _nome_do_resultado(protocolo, n), obrigatorio=estado_lido == "pronta")
                  for n, estado_lido in doc.lidas.items()}
    if estado in _ESTADOS_COM_A_LEITURA:
        fonte = None
        for n in reversed(list(doc.lidas)):  # na ordem dos eventos: a última página lida primeiro
            resultado = resultados.get(n)
            if resultado is not None and isinstance(resultado.get("versoes"), dict):
                fonte = resultado["versoes"]
                break
        versoes.update(_versoes_da_leitura(c, fonte if fonte is not None else c.versao_leitura_conhecida))
    resposta["versoes"] = versoes

    documento: dict = {"paginas": doc.paginas, "copia_limpa": f"/leituras/{protocolo}/copia-limpa.pdf"}
    if estado == "pronto":
        conferido = _json_guardado(c, _nome_do_documento(protocolo), obrigatorio=True)
        assert conferido is not None
        data_coleta = conferido["data_coleta"]
        documento["laboratorio"] = conferido["laboratorio"]
        documento["paciente"] = conferido["paciente"]
        documento["data_coleta"] = {"valor": data_coleta["valor"], "situacao": data_coleta["situacao"],
                                    "motivos": list(data_coleta["motivos"])}
        documento["data_liberacao"] = conferido["data_liberacao"]
    resposta["documento"] = documento

    paginas = []
    for n in range(1, doc.paginas + 1):
        estado_da_pagina = _estado_da_pagina(doc, n)
        resultado = resultados.get(n)
        endireitada = resultado.get("endireitada") if resultado is not None else False
        itens = resultado.get("itens") if resultado is not None and estado_da_pagina == "pronta" else []
        if estado_da_pagina == "pronta" and not isinstance(itens, list):
            raise ResultadoIlegivel("resultado_ilegivel")
        paginas.append({"numero": n, "estado": estado_da_pagina, "imagem": f"/leituras/{protocolo}/paginas/{n}.png",
                        "endireitada": endireitada is True, "itens": [_item(i) for i in itens]})
    resposta["paginas"] = paginas
    return resposta


def montar_versao(c: Comandante) -> dict:
    """GET /versao: os nove textos do contrato, `desconhecida` no que nunca foi visto."""
    leitura = _versoes_da_leitura(c, c.versao_leitura_conhecida)
    versao = {"modulo": VERSAO, "leitura": leitura["leitura"],
              "imagem_da_caixa": c.versao_caixa_conhecida or DESCONHECIDA, "isolamento": ISOLAMENTO,
              "modelo": leitura["modelo"]}
    if "servidor_do_modelo" in leitura:
        versao["servidor_do_modelo"] = leitura["servidor_do_modelo"]
    versao.update({chave: leitura[chave] for chave in ("pedido", "regras", "catalogo")})
    return versao


def montar_saude(c: Comandante) -> dict:
    """GET /saude: o que o comandante sabe agora. Leitura falsa força o modelo falso; R37 no `modulo`."""
    leitura = c.leitura_disponivel is True
    return {"modulo": c.erro_do_modulo is None, "caixa": c.caixa_disponivel is True, "leitura": leitura,
            "modelo_carregado": leitura and c.modelo_carregado is True}
