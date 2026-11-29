"""A simulação: tempo, situações provocadas e cotas (Tarefa 5 do plano do simulador).

Os testes até test_versao_e_catalogo são os da tarefa, sem mudar asserção. Os de
baixo, "além da tarefa", fixam o que a tarefa deixa implícito: a trava de fictícios
que quebra (aviso do coordenador), respostas que são cópias, a situação valendo no
momento do envio, o dia da cota de páginas, o relógio que volta, chamadas ao mesmo
tempo e o corpo que nunca é guardado.
"""
import datetime as dt, hashlib
import pytest
from ia.contrato.esquema import RECUSAS, RECUSAS_ANTES_DA_CAIXA, validar_consulta
from ia.simulador.material import carregar_acervo
from ia.simulador.simulacao import SemMaterial, Simulacao, SituacaoInvalida, dia_da_cota
from ia.simulador.testes.apoio import RelogioFalso, criar_acervo_de_teste

# Só para os testes além da tarefa, no fim do arquivo.
import threading
import types
import uuid
from ia.contrato.esquema import ESTADOS_DOCUMENTO, validar_saude
from ia.simulador.simulacao import ListaDeFicticiosIlegivel
from ia.simulador.testes.apoio import editar, png_falso

SEM_MATERIAL = b"%PDF-1.4 na lista e sem material"

def montar(tmp_path, **kw):
    t = criar_acervo_de_teste(tmp_path); r = RelogioFalso()
    lista = t.lista | {hashlib.sha256(SEM_MATERIAL).hexdigest()}
    return Simulacao(carregar_acervo(t.pasta), relogio=r, na_lista=lista.__contains__, **kw), r, t

def ver(s, p):
    c = s.consultar(p); validar_consulta(c); return c

def estados(c): return [pg["estado"] for pg in c.get("paginas", [])]

def test_fluxo_de_um_laudo_de_duas_paginas(tmp_path):
    s, r, t = montar(tmp_path)
    p = s.enviar("conta-1", t.laudos["dois"])
    assert ver(s, p)["estado"] == "recebido"
    r.avancar(0.11); assert ver(s, p)["estado"] == "abrindo" and s.imagem(p, 1) is None
    r.avancar(0.85); c = ver(s, p)
    assert c["estado"] == "lendo" and estados(c) == ["lendo", "lendo"] and "laboratorio" not in c["documento"]
    assert s.imagem(p, 1).startswith(b"\x89PNG") and s.copia_limpa(p).startswith(b"%PDF-")
    r.avancar(3.0); c = ver(s, p)
    assert estados(c) == ["pronta", "lendo"] and c["paginas"][0]["itens"][0]["valor"] == 13.2
    r.avancar(2.0); c = ver(s, p)
    assert c["estado"] == "pronto" and c["documento"]["data_liberacao"] is None and c["versoes"]["pedido"] == "1"
    assert c["simulado"] == {"rodada": "R-TESTE-1A", "lote": "L-TESTE-01", "documento": "crianca01_laudo02"}

def test_cabecalho_so_em_pronto(tmp_path):  # C1: a única linha a trocar se a decisão for outra
    from ia.simulador.simulacao import cabecalho_visivel
    assert [cabecalho_visivel(e) for e in ("aguardando_leitura", "lendo", "pronto")] == [False, False, True]

def test_velocidade_divide_os_tempos(tmp_path):
    s, r, t = montar(tmp_path, velocidade=10)
    p = s.enviar("c", t.laudos["dois"])
    r.avancar(0.011); assert ver(s, p)["estado"] == "abrindo"
    r.avancar(0.085); assert ver(s, p)["estado"] == "lendo"
    r.avancar(0.3); assert estados(ver(s, p)) == ["pronta", "lendo"]
    r.avancar(0.2); assert ver(s, p)["estado"] == "pronto"

def test_caixa_desligada_segura_em_recebido(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"caixa": "desligada"}); p = s.enviar("c", t.laudos["um"])
    r.avancar(60); assert ver(s, p)["estado"] == "recebido"
    assert s.saude() == {"modulo": True, "caixa": False, "leitura": True, "modelo_carregado": True}
    s.mudar_situacao({"caixa": "ligada"}); assert ver(s, p)["estado"] == "abrindo"
    r.avancar(0.86); assert ver(s, p)["estado"] == "lendo"

def test_desligar_a_caixa_nao_interrompe_a_abertura(tmp_path):
    s, r, t = montar(tmp_path)
    p = s.enviar("c", t.laudos["um"]); r.avancar(0.5)
    s.mudar_situacao({"caixa": "desligada"}); r.avancar(0.5)
    assert ver(s, p)["estado"] == "lendo"

@pytest.mark.parametrize("leitura, saude_leitura", [("desligada", False), ("carregando", True)])
def test_leitura_fora_para_em_aguardando_leitura(tmp_path, leitura, saude_leitura):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"leitura": leitura}); p = s.enviar("c", t.laudos["dois"])
    r.avancar(100); c = ver(s, p)
    assert c["estado"] == "aguardando_leitura" and estados(c) == ["aguardando", "aguardando"]
    assert s.imagem(p, 2) and s.copia_limpa(p)
    assert s.saude() == {"modulo": True, "caixa": True, "leitura": saude_leitura, "modelo_carregado": False}
    s.mudar_situacao({"leitura": "ligada"}); assert ver(s, p)["estado"] == "lendo"
    r.avancar(5.01); assert ver(s, p)["estado"] == "pronto"

def test_pagina_que_falha(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"paginas_que_falham": [2]}); p = s.enviar("c", t.laudos["dois"])
    r.avancar(6); c = ver(s, p)
    assert c["estado"] == "pronto" and estados(c) == ["pronta", "falhou"] and c["paginas"][1]["itens"] == []
    assert s.imagem(p, 2)

@pytest.mark.parametrize("motivo", RECUSAS)
def test_cada_recusa_provocada(tmp_path, motivo):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"recusa": motivo}); p = s.enviar("c", t.laudos["um"])
    if motivo in RECUSAS_ANTES_DA_CAIXA:
        c = ver(s, p); assert c["versoes"] == {"modulo": "0.1.0"}
    else:
        r.avancar(0.5); assert ver(s, p)["estado"] == "abrindo"
        r.avancar(0.5); c = ver(s, p)
        assert c["versoes"] == {"modulo": "0.1.0", "imagem_da_caixa": "0.1.0", "isolamento": "microvm"}
    assert (c["estado"], c["recusa"]) == ("recusado", motivo) and "documento" not in c
    r.avancar(10); assert s.imagem(p, 1) is None and s.copia_limpa(p) is None

def test_recusas_naturais_vem_antes_da_provocada(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"recusa": "senha_de_abertura"})
    recusa = lambda corpo: ver(s, s.enviar("c", corpo))["recusa"]
    assert recusa(None) == "grande_demais"
    assert recusa(b"") == "tipo_nao_aceito"
    assert recusa(b"GIF89a" + t.laudos["um"]) == "tipo_nao_aceito"
    assert recusa(b"%PDF-1.4 fora da lista") == "fora_da_lista_de_ficticios"

def test_sem_material(tmp_path):
    s, r, t = montar(tmp_path, cota_envios=1)
    for corpo in (SEM_MATERIAL, t.laudos["tres"]):
        with pytest.raises(SemMaterial): s.enviar("c", corpo)
    assert ver(s, s.enviar("c", t.laudos["um"]))["estado"] == "recebido"  # SemMaterial não contou

def test_dia_da_cota_em_utc_menos_3():
    utc = dt.timezone.utc
    assert dia_da_cota(dt.datetime(2026, 11, 24, 2, 59, tzinfo=utc).timestamp()) == dt.date(2026, 11, 23)
    assert dia_da_cota(dt.datetime(2026, 11, 24, 3, 0, tzinfo=utc).timestamp()) == dt.date(2026, 11, 24)

def test_cota_de_envios(tmp_path):
    s, r, t = montar(tmp_path, cota_envios=2)
    ps = [s.enviar("c1", t.laudos["um"]) for _ in range(3)]
    assert [ver(s, p)["estado"] for p in ps] == ["recebido", "recebido", "recusado"]
    assert ver(s, ps[2])["recusa"] == "limite_diario"
    assert ver(s, s.enviar("c2", t.laudos["um"]))["estado"] == "recebido"
    r.avancar(24 * 3600); assert ver(s, s.enviar("c1", t.laudos["um"]))["estado"] == "recebido"

def test_cota_de_paginas(tmp_path):
    s, r, t = montar(tmp_path, cota_paginas=2)
    p1 = s.enviar("c", t.laudos["dois"]); r.avancar(1); p2 = s.enviar("c", t.laudos["um"])
    r.avancar(0.5); assert ver(s, p2)["estado"] == "abrindo"
    r.avancar(0.5); assert (ver(s, p2)["estado"], ver(s, p2)["recusa"]) == ("recusado", "limite_diario")
    r.avancar(10); assert ver(s, p1)["estado"] == "pronto"

def test_leituras_gravadas_se_alternam(tmp_path):
    s, r, t = montar(tmp_path)
    ps = [s.enviar("c", t.laudos["dois"]) for _ in range(3)]
    r.avancar(10)
    assert [ver(s, p)["simulado"]["rodada"] for p in ps] == ["R-TESTE-1A", "R-TESTE-1B", "R-TESTE-1A"]

@pytest.mark.parametrize("mudanca", [{"caixa": "quebrada"}, {"leitura": "ligado"}, {"recusa": "virus"},
                                     {"paginas_que_falham": [True]}, {"paginas_que_falham": [0]},
                                     {"paginas_que_falham": "2"}, {"outra": 1}])
def test_situacao_invalida_nao_muda_nada(tmp_path, mudanca):
    s, r, t = montar(tmp_path); antes = s.situacao()
    with pytest.raises(SituacaoInvalida): s.mudar_situacao(mudanca)
    assert s.situacao() == antes

def test_situacao_valida(tmp_path):
    s, r, t = montar(tmp_path)
    assert s.mudar_situacao({"recusa": "nao_abriu"}) == {"caixa": "ligada", "leitura": "ligada", "recusa": "nao_abriu", "paginas_que_falham": []}
    assert s.mudar_situacao({"recusa": None})["recusa"] is None

def test_protocolo_desconhecido(tmp_path):
    s, r, t = montar(tmp_path)
    assert s.consultar("0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11") is None and s.imagem("x", 1) is None

def test_versao_e_catalogo(tmp_path):
    from ia.contrato.testes.ajuda import exemplo
    s, r, t = montar(tmp_path)
    assert s.versao() == {**exemplo("versao.json"), "simulador": "0.1.0"} and s.catalogo() == exemplo("catalogo.json")


# Além da tarefa.

def test_lista_estragada_nao_deixa_subir(tmp_path):  # aviso do coordenador: conferir a lista ao subir
    t = criar_acervo_de_teste(tmp_path)

    def estragada(sha):
        raise ValueError("lista de fictícios malformada")

    with pytest.raises(ListaDeFicticiosIlegivel):
        Simulacao(carregar_acervo(t.pasta), relogio=RelogioFalso(), na_lista=estragada)


def test_lista_que_quebra_depois_de_subir_vira_recusa(tmp_path):  # exceção da trava é recusa, nunca passagem
    t = criar_acervo_de_teste(tmp_path)
    quebrada = []

    def na_lista(sha):
        if quebrada:
            raise OSError("lista sumiu")
        return sha in t.lista

    s = Simulacao(carregar_acervo(t.pasta), relogio=RelogioFalso(), na_lista=na_lista)
    quebrada.append(True)
    assert ver(s, s.enviar("c", t.laudos["um"]))["recusa"] == "fora_da_lista_de_ficticios"


def test_trava_so_passa_com_verdadeiro(tmp_path):  # resposta "quase verdadeira" da trava não passa
    t = criar_acervo_de_teste(tmp_path)
    s = Simulacao(carregar_acervo(t.pasta), relogio=RelogioFalso(), na_lista=lambda sha: 1)
    assert ver(s, s.enviar("c", t.laudos["um"]))["recusa"] == "fora_da_lista_de_ficticios"


def test_respostas_sao_copias(tmp_path):  # aviso do coordenador: os dicionários do acervo são compartilhados
    s, r, t = montar(tmp_path)
    p = s.enviar("c", t.laudos["dois"]); r.avancar(10)
    c = ver(s, p)
    c["paginas"][0]["itens"][0]["valor"] = 99
    c["documento"]["data_coleta"]["valor"] = None
    c["versoes"]["pedido"] = "x"
    c["simulado"]["rodada"] = "x"
    c2 = ver(s, p)  # montada de novo a partir do acervo: se a primeira fosse referência, viria o 99
    assert c2["paginas"][0]["itens"][0]["valor"] == 13.2 and c2["documento"]["data_coleta"]["valor"] == "2026-03-14"
    assert c2["versoes"]["pedido"] == "1" and c2["simulado"]["rodada"] == "R-TESTE-1A"
    v = s.versao(); v["modulo"] = "x"; assert s.versao()["modulo"] == "0.1.0"
    k = s.catalogo(); k["exames"].clear(); assert s.catalogo()["exames"]
    sit = s.situacao(); sit["paginas_que_falham"].append(1); assert s.situacao()["paginas_que_falham"] == []
    sit = s.mudar_situacao({}); sit["paginas_que_falham"].append(1); assert s.situacao()["paginas_que_falham"] == []


def test_situacao_vale_no_momento_do_envio(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"recusa": "nao_abriu", "paginas_que_falham": [1]}); p1 = s.enviar("c", t.laudos["dois"])
    s.mudar_situacao({"recusa": None, "paginas_que_falham": []}); p2 = s.enviar("c", t.laudos["dois"])
    s.mudar_situacao({"paginas_que_falham": [1]}); p3 = s.enviar("c", t.laudos["dois"])
    s.mudar_situacao({"recusa": "tempo_esgotado", "paginas_que_falham": [2]})
    r.avancar(10)
    assert ver(s, p1)["recusa"] == "nao_abriu"
    assert ver(s, p2)["estado"] == "pronto" and estados(ver(s, p2)) == ["pronta", "pronta"]
    assert ver(s, p3)["estado"] == "pronto" and estados(ver(s, p3)) == ["falhou", "pronta"]


def test_pagina_gravada_falhou_e_endireitada(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    arquivo = t.pasta / "laudos" / t.sha["dois"] / "leituras.json"
    editar(arquivo, "0.paginas.0.endireitada", True)
    editar(arquivo, "0.paginas.1.estado", "falhou")
    r = RelogioFalso()
    s = Simulacao(carregar_acervo(t.pasta), relogio=r, na_lista=t.lista.__contains__)
    p = s.enviar("c", t.laudos["dois"])
    r.avancar(1); c = ver(s, p)
    assert [pg["endireitada"] for pg in c["paginas"]] == [False, False]  # só a página pronta mostra o gravado
    r.avancar(10); c = ver(s, p)
    assert estados(c) == ["pronta", "falhou"] and [pg["endireitada"] for pg in c["paginas"]] == [True, False]


def test_pagina_que_falha_alem_do_laudo_nao_muda_nada(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"paginas_que_falham": [3, 100]}); p = s.enviar("c", t.laudos["dois"])
    r.avancar(10); assert estados(ver(s, p)) == ["pronta", "pronta"]


@pytest.mark.parametrize("mudanca", [[], None, "caixa", {"caixa": None}, {"caixa": True}, {"leitura": None},
                                     {"recusa": ""}, {"recusa": True}, {"paginas_que_falham": [101]},
                                     {"paginas_que_falham": [1.0]}, {"paginas_que_falham": [None]},
                                     {"paginas_que_falham": None}, {"paginas_que_falham": (1,)},
                                     {"caixa": "desligada", "leitura": "quebrada"}, {"caixa": "desligada", "outra": 1}])
def test_situacao_invalida_mais_casos(tmp_path, mudanca):  # tudo ou nada: nem a chave certa muda
    s, r, t = montar(tmp_path); antes = s.situacao()
    with pytest.raises(SituacaoInvalida): s.mudar_situacao(mudanca)
    assert s.situacao() == antes


def test_situacao_nos_limites(tmp_path):
    s, r, t = montar(tmp_path)
    assert s.mudar_situacao({"paginas_que_falham": [1, 100]})["paginas_que_falham"] == [1, 100]
    assert s.mudar_situacao({}) == s.situacao()
    assert s.mudar_situacao({"caixa": "ligada", "leitura": "carregando", "recusa": "memoria_esgotada"}) == {
        "caixa": "ligada", "leitura": "carregando", "recusa": "memoria_esgotada", "paginas_que_falham": [1, 100]}


@pytest.mark.parametrize("caixa", ["ligada", "desligada"])
@pytest.mark.parametrize("leitura", ["ligada", "desligada", "carregando"])
def test_saude_sempre_dentro_do_contrato(tmp_path, caixa, leitura):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"caixa": caixa, "leitura": leitura}); validar_saude(s.saude())


def test_envio_recusado_tambem_conta_na_cota(tmp_path):  # todo protocolo criado conta como envio
    s, r, t = montar(tmp_path, cota_envios=2)
    s.enviar("c", b""); s.enviar("c", None)
    assert ver(s, s.enviar("c", t.laudos["um"]))["recusa"] == "limite_diario"


def test_cota_de_paginas_por_conta_e_sem_documento_recusado(tmp_path):
    s, r, t = montar(tmp_path, cota_paginas=1)
    s.mudar_situacao({"recusa": "nao_abriu"}); p1 = s.enviar("c", t.laudos["um"])
    s.mudar_situacao({"recusa": None}); r.avancar(1)
    assert ver(s, p1)["recusa"] == "nao_abriu"  # recusado ao abrir: as páginas não contam
    p2 = s.enviar("c", t.laudos["um"]); r.avancar(1); assert ver(s, p2)["estado"] == "lendo"
    p3 = s.enviar("c", t.laudos["um"]); r.avancar(1); assert ver(s, p3)["recusa"] == "limite_diario"
    p4 = s.enviar("outra", t.laudos["um"]); r.avancar(1); assert ver(s, p4)["estado"] == "lendo"


def test_paginas_contam_no_dia_em_que_a_caixa_abre(tmp_path):
    s, r, t = montar(tmp_path, cota_paginas=1)
    p1 = s.enviar("c", t.laudos["um"]); r.avancar(1); assert ver(s, p1)["estado"] == "lendo"
    r.avancar(24 * 3600 - 1 - 0.5)  # 23:59:59,5 do mesmo dia: a caixa abre depois da meia-noite
    p2 = s.enviar("c", t.laudos["um"]); r.avancar(1)
    assert ver(s, p2)["estado"] == "lendo"


def test_recusa_na_hora_fica_parada(tmp_path):
    s, r, t = montar(tmp_path)
    ps = [s.enviar("c", None), s.enviar("c", b""), s.enviar("c", b"%PDF-1.4 fora da lista")]
    r.avancar(100)
    for p in ps:
        c = ver(s, p)
        assert c["estado"] == "recusado" and c["versoes"] == {"modulo": "0.1.0"} and "simulado" not in c


def test_simulado_e_alternancia_contam_recusa_de_laudo_conhecido(tmp_path):
    s, r, t = montar(tmp_path)
    s.mudar_situacao({"recusa": "grande_demais"}); p1 = s.enviar("c", t.laudos["dois"])
    s.mudar_situacao({"recusa": None}); p2 = s.enviar("c", t.laudos["dois"])
    assert ver(s, p1)["simulado"]["rodada"] == "R-TESTE-1A"
    r.avancar(10); assert ver(s, p2)["simulado"]["rodada"] == "R-TESTE-1B"


def test_imagem_so_de_pagina_que_existe(tmp_path):
    s, r, t = montar(tmp_path)
    p = s.enviar("c", t.laudos["dois"]); r.avancar(1)
    assert s.imagem(p, 2) == png_falso("dois", 2)
    assert [s.imagem(p, n) for n in (0, 3, -1, True, "1", 1.0)] == [None] * 6
    assert s.consultar(p.upper()) is None and s.consultar(None) is None and s.copia_limpa(["x"]) is None


def test_relogio_que_volta_nao_faz_o_estado_voltar(tmp_path):  # ajuste do relógio do sistema
    s, r, t = montar(tmp_path)
    p = s.enviar("c", t.laudos["um"]); r.avancar(1); assert ver(s, p)["estado"] == "lendo"
    r.avancar(-1); assert ver(s, p)["estado"] == "lendo"
    r.avancar(5); assert ver(s, p)["estado"] == "pronto"


@pytest.mark.parametrize("kw", [{"velocidade": 0}, {"velocidade": -1}, {"velocidade": float("inf")},
                                {"velocidade": float("nan")}, {"velocidade": True}, {"cota_envios": -1},
                                {"cota_envios": 1.5}, {"cota_paginas": True}])
def test_parametros_invalidos(tmp_path, kw):
    with pytest.raises(ValueError): montar(tmp_path, **kw)


def _tudo_que_guarda(raiz) -> list:
    """Todo texto e todo bytes alcançável a partir de `raiz`: atributos, slots, coleções e o dono de método ligado."""
    achados, vistos, pilha = [], set(), [raiz]
    while pilha:
        obj = pilha.pop()
        if id(obj) in vistos or isinstance(obj, (types.ModuleType, type)):
            continue
        vistos.add(id(obj))
        if isinstance(obj, (bytes, bytearray, memoryview, str)):
            achados.append(bytes(obj) if isinstance(obj, memoryview) else obj)
            continue
        if isinstance(obj, dict):
            pilha.extend(obj.keys()); pilha.extend(obj.values())
        elif isinstance(obj, (list, tuple, set, frozenset)):
            pilha.extend(obj)
        if isinstance(obj, (types.MethodType, types.BuiltinMethodType)):
            pilha.append(obj.__self__)
        if hasattr(obj, "__dict__"):
            pilha.extend(vars(obj).values())
        for classe in type(obj).__mro__:
            slots = getattr(classe, "__slots__", ())
            for nome in ((slots,) if isinstance(slots, str) else slots):
                if hasattr(obj, nome):
                    pilha.append(getattr(obj, nome))
    return achados


def _guarda(s, trecho: bytes) -> bool:
    texto = trecho.decode("latin-1")
    return any((texto in x) if isinstance(x, str) else (trecho in x) for x in _tudo_que_guarda(s))


def test_nao_guarda_o_corpo(tmp_path):  # regra 3: só o SHA-256; nem a mesma referência, nem cópia, nem pedaço
    s, r, t = montar(tmp_path)
    marca = uuid.uuid4().hex.encode()
    corpos = {b"laudo de teste dois": t.laudos["dois"],      # aceito
              marca + b"-tipo": b"GIF89a " + marca + b"-tipo",  # tipo_nao_aceito
              marca + b"-fora": b"%PDF-1.4 " + marca + b"-fora"}  # fora da lista
    assert not any(_guarda(s, trecho) for trecho in corpos)
    ps = [s.enviar("conta-de-controle", corpo) for corpo in corpos.values()]
    s.mudar_situacao({"recusa": "nao_abriu"}); ps.append(s.enviar("conta-de-controle", t.laudos["dois"]))
    with pytest.raises(SemMaterial): s.enviar("conta-de-controle", SEM_MATERIAL)
    r.avancar(10); [ver(s, p) for p in ps]
    assert _guarda(s, b"conta-de-controle")  # controle: o percurso chega aos envios
    for trecho in [*corpos, b"na lista e sem material"]:
        assert not _guarda(s, trecho), trecho


def test_sha_do_envio_e_calculado_fora_da_trava(tmp_path, monkeypatch):  # envio de 50 MiB não segura as consultas
    import ia.simulador.simulacao as simulacao
    s, r, t = montar(tmp_path)
    p0 = s.enviar("c", t.laudos["um"])
    presas = []

    def sha256_que_consulta(dados):  # no meio do cálculo, outra linha de execução consulta
        linha = threading.Thread(target=s.consultar, args=(p0,), daemon=True)
        linha.start(); linha.join(timeout=5)
        presas.append(linha.is_alive())
        return hashlib.sha256(dados)

    monkeypatch.setattr(simulacao, "hashlib", types.SimpleNamespace(sha256=sha256_que_consulta))
    p = s.enviar("c", t.laudos["dois"])
    assert presas == [False] and ver(s, p)["estado"] == "recebido"


def test_chamadas_ao_mesmo_tempo(tmp_path):  # relógio de verdade, acelerado
    t = criar_acervo_de_teste(tmp_path)
    s = Simulacao(carregar_acervo(t.pasta), velocidade=1000, na_lista=t.lista.__contains__)
    ordem = {e: i for i, e in enumerate(ESTADOS_DOCUMENTO)}
    erros = []

    def trabalho(n):
        try:
            p = s.enviar(f"c{n}", t.laudos["dois" if n % 2 else "um"])
            vistos = []
            for i in range(150):
                c = s.consultar(p); validar_consulta(c); vistos.append(ordem[c["estado"]])
                s.imagem(p, 1); validar_saude(s.saude())
                if i % 50 == 0:
                    s.mudar_situacao({"paginas_que_falham": [n % 3 + 1]})
            assert vistos == sorted(vistos), "estado voltou"
        except Exception as erro:  # o teste só junta; a asserção é no fim
            erros.append(erro)

    linhas = [threading.Thread(target=trabalho, args=(n,)) for n in range(8)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()
    assert erros == []
