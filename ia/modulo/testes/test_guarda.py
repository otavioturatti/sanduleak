"""Guarda cifrada em envelope: formato, nada em claro no disco, nada sobrescrito, adulteração recusada.

Só bytes sintéticos e chaves sorteadas a cada teste (os.urandom e secrets). Nada aqui é segredo de verdade.
"""
from __future__ import annotations

import ast
import os
import secrets
import shutil
import stat
import threading
from pathlib import Path

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

from ia.modulo import guarda as modulo_guarda  # noqa: E402
from ia.modulo.guarda import (  # noqa: E402
    MARCA_DO_FORMATO,
    TAMANHO_DO_ENVELOPE,
    ChaveNaoConfere,
    Guarda,
    JaExiste,
    NomeInvalido,
    ObjetoCorrompido,
)

ETIQUETA = 16  # etiqueta de autenticação do AES-GCM


def caminho(pasta: Path, nome: str) -> Path:
    """Onde o objeto de nome lógico `nome` fica no disco."""
    return pasta.joinpath("objetos", *nome.split("/"))


def tudo_em_disco(pasta: Path) -> bytes:
    return b"".join(f.read_bytes() for f in sorted(pasta.rglob("*")) if f.is_file())


def conteudo_tmp(pasta: Path) -> list[Path]:
    return list((pasta / ".tmp").iterdir())


# Os dois testes do plano, ao pé da letra.

def test_nada_em_claro_no_disco(tmp_path):
    g, marca = Guarda(tmp_path, os.urandom(32)), b"SDLK-MARCA-" + secrets.token_hex(8).encode()
    g.gravar("originais/a", b"%PDF-1.7\n" + marca); g.gravar("leituras/p/paginas/1.png", b"\x89PNG\r\n\x1a\n" + marca)
    tudo = b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    assert marca not in tudo and b"%PDF-" not in tudo and b"\x89PNG" not in tudo


def test_nao_sobrescreve(tmp_path):
    g = Guarda(tmp_path, os.urandom(32)); g.gravar("eventos/p/000001", b"um")
    with pytest.raises(JaExiste):
        g.gravar("eventos/p/000001", b"dois")
    assert g.ler("eventos/p/000001") == b"um"


# Os demais.

def test_nao_sobrescreve_deixa_o_disco_igual(tmp_path):
    g = Guarda(tmp_path, os.urandom(32)); g.gravar("eventos/p/000001", b"um")
    antes = caminho(tmp_path, "eventos/p/000001").read_bytes()
    with pytest.raises(JaExiste):
        g.gravar("eventos/p/000001", b"dois")
    assert caminho(tmp_path, "eventos/p/000001").read_bytes() == antes
    assert conteudo_tmp(tmp_path) == []


def test_controle_da_chave_nao_fica_em_claro(tmp_path):
    g = Guarda(tmp_path, os.urandom(32)); g.conferir_chave()
    assert g.existe("controle/chave")
    assert modulo_guarda._TEXTO_DE_CONTROLE not in tudo_em_disco(tmp_path)


@pytest.mark.parametrize("tamanho", [0, 1, 4096, 1 << 20])
def test_ida_e_volta(tmp_path, tamanho):
    g = Guarda(tmp_path, os.urandom(32))
    nomes = ["a", "originais/" + secrets.token_hex(16), "leituras/p/paginas/1.png",
             "versoes/20261123T120000Z-caixa.json"]
    dados = {n: os.urandom(tamanho) for n in nomes}
    for nome in nomes:
        assert not g.existe(nome)
        g.gravar(nome, dados[nome])
        assert g.existe(nome)
    for nome in nomes:
        assert g.ler(nome) == dados[nome]
        bruto = caminho(tmp_path, nome).read_bytes()
        assert bruto[:8] == MARCA_DO_FORMATO
        assert len(bruto) == TAMANHO_DO_ENVELOPE + tamanho + ETIQUETA
    assert g.listar("leituras/") == ["leituras/p/paginas/1.png"]


def test_outra_instancia_com_a_mesma_chave_le(tmp_path):
    chave = os.urandom(32)
    Guarda(tmp_path, chave).gravar("leituras/p/copia-limpa.pdf", b"copia sintetica")
    assert Guarda(tmp_path, chave).ler("leituras/p/copia-limpa.pdf") == b"copia sintetica"


def test_formato_do_envelope(tmp_path):
    """Bytes 0 a 7 a marca; 8 a 19 o nonce da chave; 20 a 67 a chave do objeto cifrada pela mestra;
    68 a 79 o nonce dos dados; depois os dados. Cada parte com o dado associado do próprio nome."""
    assert MARCA_DO_FORMATO == b"SDLKCF01" and TAMANHO_DO_ENVELOPE == 80
    mestra, nome, dados = os.urandom(32), "leituras/p/copia-limpa.pdf", b"conteudo sintetico " + os.urandom(64)
    Guarda(tmp_path, mestra).gravar(nome, dados)
    bruto = caminho(tmp_path, nome).read_bytes()
    assert bruto[:8] == MARCA_DO_FORMATO
    chave_do_objeto = AESGCM(mestra).decrypt(bruto[8:20], bruto[20:68], b"chave:" + nome.encode("ascii"))
    assert len(chave_do_objeto) == 32 and chave_do_objeto != mestra
    assert AESGCM(chave_do_objeto).decrypt(bruto[68:80], bruto[80:], b"dados:" + nome.encode("ascii")) == dados


def test_chave_e_nonce_por_objeto(tmp_path):
    mestra, dados = os.urandom(32), b"mesmo conteudo sintetico"
    g = Guarda(tmp_path, mestra)
    g.gravar("x/um", dados); g.gravar("x/dois", dados)
    a, b = caminho(tmp_path, "x/um").read_bytes(), caminho(tmp_path, "x/dois").read_bytes()
    assert a[8:80] != b[8:80]
    assert a[8:20] != b[8:20] and a[20:68] != b[20:68] and a[68:80] != b[68:80] and a[80:] != b[80:]

    def chave_do_objeto(bruto: bytes, nome: str) -> bytes:
        return AESGCM(mestra).decrypt(bruto[8:20], bruto[20:68], b"chave:" + nome.encode("ascii"))

    # As chaves de dentro também são diferentes, não só os nonces que as embrulham.
    assert chave_do_objeto(a, "x/um") != chave_do_objeto(b, "x/dois")
    # O mesmo nome gravado de novo depois de apagado também ganha chave e nonces novos.
    assert g.apagar("x/um")
    g.gravar("x/um", dados)
    c = caminho(tmp_path, "x/um").read_bytes()
    assert c[8:20] != a[8:20] and c[20:68] != a[20:68] and c[68:80] != a[68:80]
    assert chave_do_objeto(c, "x/um") != chave_do_objeto(a, "x/um")


def test_chave_mestra_errada(tmp_path):
    certa, errada = os.urandom(32), os.urandom(32)
    g = Guarda(tmp_path, certa)
    g.conferir_chave()
    g.gravar("originais/a", b"%PDF-1.7 sintetico")
    g.conferir_chave()  # da segunda vez em diante, decifra e compara
    controle = caminho(tmp_path, "controle/chave").read_bytes()

    outra = Guarda(tmp_path, errada)
    with pytest.raises(ObjetoCorrompido):
        outra.ler("originais/a")
    with pytest.raises(ChaveNaoConfere):
        outra.conferir_chave()
    with pytest.raises(ChaveNaoConfere):  # e continua recusando: a chave errada não regravou o controle
        outra.conferir_chave()
    assert caminho(tmp_path, "controle/chave").read_bytes() == controle
    Guarda(tmp_path, certa).conferir_chave()
    assert Guarda(tmp_path, certa).ler("originais/a") == b"%PDF-1.7 sintetico"


def test_conferir_chave_com_controle_diferente(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("controle/chave", b"outro texto qualquer")
    with pytest.raises(ChaveNaoConfere):
        g.conferir_chave()


def test_troca_de_nome_detectada(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("a", b"conteudo de a"); g.gravar("b", b"conteudo de b")
    shutil.copyfile(caminho(tmp_path, "a"), caminho(tmp_path, "b"))
    with pytest.raises(ObjetoCorrompido):
        g.ler("b")
    assert g.ler("a") == b"conteudo de a"


def test_original_renomeado_no_disco_nao_sai_como_imagem(tmp_path):
    """O original copiado no disco para o caminho de uma imagem ou da cópia limpa (o que a aplicação busca)
    é recusado: pela guarda, o original nunca sai com o nome de outra coisa."""
    g = Guarda(tmp_path, os.urandom(32))
    original = "originais/" + secrets.token_hex(16)
    g.gravar(original, b"%PDF-1.7 original sintetico")
    for alvo in ("leituras/p/paginas/1.png", "leituras/p/copia-limpa.pdf"):
        g.gravar(alvo, b"material sintetico")
        shutil.copyfile(caminho(tmp_path, original), caminho(tmp_path, alvo))
        with pytest.raises(ObjetoCorrompido):
            g.ler(alvo)


@pytest.mark.parametrize("posicao", [0, 7, 8, 19, 20, 67, 68, 79, 80, -1])
def test_byte_alterado_detectado(tmp_path, posicao):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("leituras/p/resultado/1", b"resultado sintetico " * 8)
    arquivo = caminho(tmp_path, "leituras/p/resultado/1")
    bruto = bytearray(arquivo.read_bytes())
    bruto[posicao] ^= 0x01
    arquivo.write_bytes(bytes(bruto))
    with pytest.raises(ObjetoCorrompido):
        g.ler("leituras/p/resultado/1")


@pytest.mark.parametrize("corte", [0, 7, 8, 79, 80, 95, -1])
def test_arquivo_cortado_detectado(tmp_path, corte):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("a", b"conteudo sintetico " * 8)
    arquivo = caminho(tmp_path, "a")
    arquivo.write_bytes(arquivo.read_bytes()[:corte])
    with pytest.raises(ObjetoCorrompido):
        g.ler("a")


def test_byte_a_mais_detectado(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("a", b"conteudo sintetico")
    arquivo = caminho(tmp_path, "a")
    arquivo.write_bytes(arquivo.read_bytes() + b"\x00")
    with pytest.raises(ObjetoCorrompido):
        g.ler("a")


INVALIDOS = ["../x", "a/../b", "/abs", "a//b", "A", "a b", "", "a/", "a/b/c/d/e",
             "a/.", "a/..", "a/./b", "a\\b", "a/b\n", "1a", "açao", "a/b c"]


@pytest.mark.parametrize("nome", INVALIDOS)
def test_nome_invalido(tmp_path, nome):
    g = Guarda(tmp_path / "dados", os.urandom(32))
    for chamada in (lambda: g.gravar(nome, b"x"), lambda: g.ler(nome), lambda: g.existe(nome),
                    lambda: g.apagar(nome)):
        with pytest.raises(NomeInvalido):
            chamada()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dados"]
    assert [p for p in (tmp_path / "dados" / "objetos").rglob("*")] == []


def test_nome_invalido_e_value_error_e_tipo_errado(tmp_path):
    assert issubclass(NomeInvalido, ValueError)
    g = Guarda(tmp_path, os.urandom(32))
    for nome in (None, b"a", 1):
        with pytest.raises(NomeInvalido):
            g.gravar(nome, b"x")  # type: ignore[arg-type]


@pytest.mark.parametrize("prefixo", ["", "/", "../", "a//", "a/../", "a/./", "A/", "a b", "a/b/c/d/e/"])
def test_prefixo_invalido(tmp_path, prefixo):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("a/b", b"x")
    with pytest.raises(NomeInvalido):
        g.listar(prefixo)
    with pytest.raises(NomeInvalido):
        g.apagar_prefixo(prefixo)
    assert g.ler("a/b") == b"x"


def test_apagar_e_apagar_prefixo(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    nomes = ["leituras/p/paginas/1.png", "leituras/p/paginas/2.png", "leituras/p/copia-limpa.pdf",
             "leituras/p2/copia-limpa.pdf", "originais/x"]
    for nome in nomes:
        g.gravar(nome, b"sintetico " + nome.encode("ascii"))
    chaves = {n: caminho(tmp_path, n).read_bytes()[20:68] for n in nomes}

    assert g.listar("leituras/") == sorted(nomes[:4])
    assert g.listar("leituras/p/") == sorted(nomes[:3])
    assert g.listar("leituras/p") == sorted(nomes[:4])  # prefixo de texto, não de pasta

    assert g.apagar("originais/x") is True
    assert g.apagar("originais/x") is False
    assert not g.existe("originais/x") and g.listar("originais/") == []
    with pytest.raises(FileNotFoundError):
        g.ler("originais/x")

    assert g.apagar_prefixo("leituras/p/") == 3
    assert g.listar("leituras/") == ["leituras/p2/copia-limpa.pdf"]
    assert g.apagar_prefixo("leituras/p/") == 0
    assert g.ler("leituras/p2/copia-limpa.pdf") == b"sintetico leituras/p2/copia-limpa.pdf"

    # A chave de cada objeto apagado não fica em lugar nenhum da pasta: o que foi apagado não volta.
    tudo = tudo_em_disco(tmp_path)
    for nome in nomes[:3] + ["originais/x"]:
        assert chaves[nome] not in tudo
    assert chaves["leituras/p2/copia-limpa.pdf"] in tudo


def test_apagar_destroi_a_chave_antes_de_remover(tmp_path, monkeypatch):
    """Mesmo se a remoção do arquivo falhar, o nome já sumiu e a chave embrulhada já foi destruída."""
    chave = os.urandom(32)
    g = Guarda(tmp_path, chave)
    g.gravar("originais/a", b"%PDF-1.7 sintetico")
    antes = caminho(tmp_path, "originais/a").read_bytes()

    def falha(*_a, **_k):
        raise OSError("falha simulada")

    monkeypatch.setattr(modulo_guarda.os, "unlink", falha)
    monkeypatch.setattr(modulo_guarda.os, "remove", falha)
    with pytest.raises(OSError):
        g.apagar("originais/a")
    monkeypatch.undo()

    assert not g.existe("originais/a") and g.listar("originais/") == []
    with pytest.raises(FileNotFoundError):
        g.ler("originais/a")
    sobras = conteudo_tmp(tmp_path)
    assert len(sobras) == 1 and sobras[0].read_bytes()[:TAMANHO_DO_ENVELOPE] == bytes(TAMANHO_DO_ENVELOPE)
    tudo = tudo_em_disco(tmp_path)
    assert antes[20:68] not in tudo and antes[8:20] not in tudo
    Guarda(tmp_path, chave)  # a próxima partida termina o serviço
    assert conteudo_tmp(tmp_path) == []


class Espiao:
    """Anota, em ordem, renomeações, escritas diretas e remoções, e o conteúdo de cada arquivo na hora de remover."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.chamadas: list[tuple] = []
        self.removidos: dict[str, bytes] = {}
        renomear, escrever, remover = os.rename, os.write, os.unlink

        def rename(origem, destino, *a, **k):
            self.chamadas.append(("rename", Path(origem), Path(destino)))
            return renomear(origem, destino, *a, **k)

        def write(fd, dados):
            self.chamadas.append(("write", bytes(dados)))
            return escrever(fd, dados)

        def unlink(alvo, *a, **k):
            alvo = Path(alvo)
            if alvo.is_file() and not alvo.is_symlink():
                self.removidos[alvo.name] = alvo.read_bytes()
            self.chamadas.append(("unlink", alvo))
            return remover(alvo, *a, **k)

        for nome, funcao in (("rename", rename), ("replace", rename), ("write", write), ("unlink", unlink),
                             ("remove", unlink)):
            monkeypatch.setattr(modulo_guarda.os, nome, funcao)


def test_apagar_renomeia_zera_e_remove_nessa_ordem(tmp_path, monkeypatch):
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("leituras/p/paginas/1.png", b"\x89PNG sintetico")
    espiao = Espiao(monkeypatch)
    assert g.apagar("leituras/p/paginas/1.png") is True
    monkeypatch.undo()

    tipos = [c[0] for c in espiao.chamadas]
    assert tipos[0] == "rename" and tipos[-1] == "unlink" and "write" in tipos[1:-1]
    _, origem, destino = espiao.chamadas[0]
    assert origem == caminho(tmp_path, "leituras/p/paginas/1.png")
    assert destino.parent == tmp_path / ".tmp"  # o nome some de forma atômica, para dentro de .tmp/
    assert espiao.chamadas[-1][1] == destino
    assert espiao.removidos[destino.name][:TAMANHO_DO_ENVELOPE] == bytes(TAMANHO_DO_ENVELOPE)
    assert conteudo_tmp(tmp_path) == [] and not g.existe("leituras/p/paginas/1.png")


def test_sobra_ligada_ao_objeto_vivo_nao_e_zerada(tmp_path):
    """Um nome em .tmp/ que é outro nome de um objeto vivo (hard link) só perde o nome na partida: o objeto
    continua inteiro. Solto em .tmp/ e dentro de uma pasta de .tmp/."""
    chave = os.urandom(32)
    g = Guarda(tmp_path, chave)
    g.gravar("eventos/p/000001", b"um"); g.gravar("eventos/p/000002", b"dois")
    os.link(caminho(tmp_path, "eventos/p/000001"), tmp_path / ".tmp" / "sobra")
    (tmp_path / ".tmp" / "pasta").mkdir()
    os.link(caminho(tmp_path, "eventos/p/000002"), tmp_path / ".tmp" / "pasta" / "sobra")
    nova = Guarda(tmp_path, chave)
    assert conteudo_tmp(tmp_path) == []
    assert nova.ler("eventos/p/000001") == b"um" and nova.ler("eventos/p/000002") == b"dois"
    assert caminho(tmp_path, "eventos/p/000001").stat().st_nlink == 1


def test_queda_entre_link_e_unlink_nao_corrompe(tmp_path, monkeypatch):
    """O processo morre depois de ligar o nome final e antes de tirar o temporário: a partida seguinte
    tira o segundo nome e o objeto gravado continua legível."""
    chave = os.urandom(32)
    g = Guarda(tmp_path, chave)

    class Queda(BaseException):
        pass

    remover = os.unlink

    def unlink(alvo, *a, **k):
        if Path(alvo).parent == tmp_path / ".tmp":
            raise Queda()
        return remover(alvo, *a, **k)

    monkeypatch.setattr(modulo_guarda.os, "unlink", unlink)
    with pytest.raises(Queda):
        g.gravar("eventos/p/000001", b"um")
    monkeypatch.undo()
    sobras = conteudo_tmp(tmp_path)
    assert len(sobras) == 1 and sobras[0].stat().st_nlink == 2

    nova = Guarda(tmp_path, chave)
    assert conteudo_tmp(tmp_path) == []
    assert nova.ler("eventos/p/000001") == b"um"


def test_apagar_nao_zera_arquivo_com_outro_nome(tmp_path):
    """Se o arquivo do objeto tem outro nome (hard link feito por fora), apagar tira só o nome lógico:
    o arquivo de outro nome nunca é zerado. Os vizinhos ficam inteiros."""
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("originais/a", b"%PDF-1.7 sintetico a"); g.gravar("originais/b", b"%PDF-1.7 sintetico b")
    outro_nome = tmp_path / "outro-nome"
    os.link(caminho(tmp_path, "originais/a"), outro_nome)
    antes = outro_nome.read_bytes()
    assert g.apagar("originais/a") is True
    assert outro_nome.read_bytes() == antes
    assert not g.existe("originais/a") and conteudo_tmp(tmp_path) == []
    assert g.ler("originais/b") == b"%PDF-1.7 sintetico b"


def test_gravacao_recusada_zera_o_temporario(tmp_path, monkeypatch):
    """O temporário de uma gravação que não chegou ao nome sai zerado; o de uma que chegou é o próprio
    objeto vivo (outro nome do mesmo arquivo) e sai sem ser tocado."""
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("eventos/p/000001", b"um")
    espiao = Espiao(monkeypatch)
    with pytest.raises(JaExiste):
        g.gravar("eventos/p/000001", b"dois")
    g.gravar("eventos/p/000002", b"tres")
    monkeypatch.undo()
    recusado, aceito = espiao.removidos.values()
    assert recusado[:TAMANHO_DO_ENVELOPE] == bytes(TAMANHO_DO_ENVELOPE)
    assert aceito[:8] == MARCA_DO_FORMATO
    assert g.ler("eventos/p/000001") == b"um" and g.ler("eventos/p/000002") == b"tres"
    assert conteudo_tmp(tmp_path) == []


def test_apagar_concorrente_so_um_apaga(tmp_path):
    g, n = Guarda(tmp_path, os.urandom(32)), 8
    g.gravar("originais/a", b"%PDF-1.7 sintetico")
    barreira, resultados = threading.Barrier(n), [None] * n

    def apagar(i: int) -> None:
        barreira.wait()
        resultados[i] = g.apagar("originais/a")

    linhas = [threading.Thread(target=apagar, args=(i,)) for i in range(n)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()
    assert resultados.count(True) == 1 and resultados.count(False) == n - 1
    assert conteudo_tmp(tmp_path) == []


def test_limpar_tmp_zera_antes_de_apagar(tmp_path, monkeypatch):
    """Sobra de um apagar interrompido (objeto inteiro já em .tmp/) é zerada antes de sair na próxima partida."""
    chave = os.urandom(32)
    Guarda(tmp_path, chave).gravar("originais/a", b"%PDF-1.7 sintetico")
    objeto = caminho(tmp_path, "originais/a")
    os.rename(objeto, tmp_path / ".tmp" / "apagar-interrompido")
    (tmp_path / ".tmp" / "pasta-sobrando").mkdir()
    shutil.copyfile(tmp_path / ".tmp" / "apagar-interrompido", tmp_path / ".tmp" / "pasta-sobrando" / "outro")
    (tmp_path / ".tmp" / "curto").write_bytes(b"SDLKCF01" + b"\x07" * 30)

    espiao = Espiao(monkeypatch)
    Guarda(tmp_path, chave)
    monkeypatch.undo()
    assert conteudo_tmp(tmp_path) == []
    assert espiao.removidos["apagar-interrompido"][:TAMANHO_DO_ENVELOPE] == bytes(TAMANHO_DO_ENVELOPE)
    assert espiao.removidos["outro"][:TAMANHO_DO_ENVELOPE] == bytes(TAMANHO_DO_ENVELOPE)
    assert espiao.removidos["curto"] == bytes(38)  # zerado sem crescer


def test_conferir_chave_sem_controle_com_objetos_recusa(tmp_path):
    """O controle só nasce em guarda vazia: sem ele e com outros objetos, a chave pode não ser a deles."""
    g = Guarda(tmp_path, os.urandom(32))
    g.gravar("originais/a", b"%PDF-1.7 sintetico")
    with pytest.raises(ChaveNaoConfere) as erro:
        g.conferir_chave()
    assert str(erro.value) == "controle_ausente"
    assert not g.existe("controle/chave")
    # Qualquer arquivo em objetos/ conta, mesmo o que não é nome válido.
    outra = tmp_path / "outra"
    Guarda(outra, os.urandom(32))
    (outra / "objetos" / "Estranho").write_bytes(b"x")
    with pytest.raises(ChaveNaoConfere):
        Guarda(outra, os.urandom(32)).conferir_chave()
    # Pasta vazia que sobrou não conta.
    vazia = tmp_path / "vazia"
    Guarda(vazia, os.urandom(32))
    (vazia / "objetos" / "leituras" / "p").mkdir(parents=True)
    Guarda(vazia, os.urandom(32)).conferir_chave()


@pytest.mark.parametrize("prefixo", ["controle/", "controle", "contr", "c", "controle/chave"])
def test_controle_nao_se_apaga(tmp_path, prefixo):
    g = Guarda(tmp_path, os.urandom(32))
    g.conferir_chave()
    with pytest.raises(NomeInvalido):
        g.apagar_prefixo(prefixo)
    with pytest.raises(NomeInvalido):
        g.apagar("controle/chave")
    assert g.existe("controle/chave")
    g.conferir_chave()
    g.gravar("c/x", b"x")
    assert g.apagar_prefixo("c/") == 1  # outro espaço de nomes que só começa com "c" continua apagável


def test_chaves_nunca_em_claro_na_pasta(tmp_path):
    """Nem a chave mestra nem a chave desembrulhada de nenhum objeto, vivo ou apagado, aparece em byte algum."""
    mestra = os.urandom(32)
    g = Guarda(tmp_path, mestra)
    g.conferir_chave()
    nomes = ["originais/" + secrets.token_hex(16), "leituras/p/paginas/1.png", "leituras/p/copia-limpa.pdf",
             "leituras/q/paginas/1.png", "eventos/p/000001", "versoes/20261123T120000Z-caixa.json"]
    for nome in nomes:
        g.gravar(nome, os.urandom(256))
    chaves = {}
    for nome in nomes + ["controle/chave"]:
        bruto = caminho(tmp_path, nome).read_bytes()
        chaves[nome] = AESGCM(mestra).decrypt(bruto[8:20], bruto[20:68], b"chave:" + nome.encode("ascii"))
    g.apagar(nomes[0])
    g.apagar_prefixo("leituras/p/")

    tudo = tudo_em_disco(tmp_path)
    assert mestra not in tudo
    for nome, chave in chaves.items():
        assert chave not in tudo, nome


def test_listar_em_ordem_e_ignora_o_que_nao_e_objeto(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    for i in (3, 1, 10, 2):
        g.gravar(f"eventos/p/{i:06d}", b"evento")
    (tmp_path / "objetos" / "eventos" / "p" / "Estranho com espaco").write_bytes(b"x")
    assert g.listar("eventos/p/") == [f"eventos/p/{i:06d}" for i in (1, 2, 3, 10)]
    assert g.listar("eventos/") == [f"eventos/p/{i:06d}" for i in (1, 2, 3, 10)]
    assert g.listar("eventos/q/") == [] and g.listar("nada/") == []


def test_sobra_de_gravacao_interrompida_some(tmp_path):
    chave = os.urandom(32)
    Guarda(tmp_path, chave).gravar("a", b"x")
    (tmp_path / ".tmp" / "sobra-de-queda").write_bytes(b"pela metade")
    (tmp_path / ".tmp" / "pasta-sobrando").mkdir()
    (tmp_path / ".tmp" / "pasta-sobrando" / "outra").write_bytes(b"pela metade")
    g = Guarda(tmp_path, chave)
    assert conteudo_tmp(tmp_path) == []
    assert g.listar("a") == ["a"] and g.ler("a") == b"x"


def test_gravacao_atomica(tmp_path, monkeypatch):
    g = Guarda(tmp_path, os.urandom(32))

    def falha(*_a, **_k):
        raise OSError("falha simulada")

    monkeypatch.setattr(modulo_guarda.os, "link", falha)
    with pytest.raises(OSError):
        g.gravar("originais/a", b"%PDF-1.7 sintetico")
    monkeypatch.undo()
    assert not caminho(tmp_path, "originais/a").exists() and not g.existe("originais/a")
    assert conteudo_tmp(tmp_path) == []
    assert g.listar("originais/") == []


def test_gravacao_concorrente_um_so_vence(tmp_path):
    g, n = Guarda(tmp_path, os.urandom(32)), 8
    barreira, resultados = threading.Barrier(n), [""] * n

    def gravar(i: int) -> None:
        barreira.wait()
        try:
            g.gravar("eventos/p/000001", b"evento %d" % i)
            resultados[i] = "gravou"
        except JaExiste:
            resultados[i] = "ja_existe"

    linhas = [threading.Thread(target=gravar, args=(i,)) for i in range(n)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()
    assert resultados.count("gravou") == 1 and resultados.count("ja_existe") == n - 1
    assert g.ler("eventos/p/000001") == b"evento %d" % resultados.index("gravou")
    assert conteudo_tmp(tmp_path) == []


def test_permissoes(tmp_path):
    pasta = tmp_path / "dados"
    g = Guarda(pasta, os.urandom(32))
    g.gravar("leituras/p/paginas/1.png", b"x")
    arquivo = caminho(pasta, "leituras/p/paginas/1.png")
    assert arquivo.is_file()
    if os.name == "nt":
        return  # modos 0600 e 0700 são do POSIX; no Windows a pasta herda as permissões do perfil
    pastas = [pasta, pasta / "objetos", pasta / ".tmp", pasta / "objetos" / "leituras",
              pasta / "objetos" / "leituras" / "p", pasta / "objetos" / "leituras" / "p" / "paginas"]
    for p in pastas:
        assert stat.S_IMODE(os.stat(p).st_mode) & 0o077 == 0, p
    assert stat.S_IMODE(os.stat(arquivo).st_mode) & 0o177 == 0


def test_chave_mestra_recusada(tmp_path):
    for curta in (b"", os.urandom(16), os.urandom(24), os.urandom(33)):
        with pytest.raises(ValueError) as erro:
            Guarda(tmp_path, curta)
        if curta:
            assert curta.hex() not in str(erro.value)
    with pytest.raises(TypeError):
        Guarda(tmp_path, "x" * 32)  # type: ignore[arg-type]


def test_sem_caminho_para_fora(tmp_path):
    """A guarda só devolve conteúdo pelo `ler`, ao código do próprio módulo: nenhum método entrega caminho,
    arquivo aberto ou chave, e o arquivo não fala com rede nem com outro processo."""
    publicos = {n for n in dir(Guarda) if not n.startswith("_")}
    assert publicos == {"gravar", "ler", "existe", "apagar", "apagar_prefixo", "listar", "conferir_chave"}

    chave = os.urandom(32)
    g = Guarda(tmp_path, chave)
    assert all(nome.startswith("_") for nome in vars(g))
    assert all(valor != chave for valor in vars(g).values())
    assert chave.hex() not in repr(g)

    fonte = Path(modulo_guarda.__file__).read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    importados = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados.update(a.name.split(".")[0] for a in no.names)
        elif isinstance(no, ast.ImportFrom):
            importados.add((no.module or "").split(".")[0])
    assert importados <= {"__future__", "errno", "os", "re", "secrets", "threading", "pathlib", "cryptography"}
    proibidos = {"system", "popen", "fork", "execv", "execve", "spawnv", "startfile"}
    usados = {no.attr for no in ast.walk(arvore) if isinstance(no, ast.Attribute)}
    assert not (usados & proibidos)
