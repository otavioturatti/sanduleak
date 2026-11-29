"""Abridor: fila, vagas, mapa de recusas, registros e limpeza.

Recebe os bytes de um PDF e devolve os quadros conferidos ou uma `Recusa`. Tudo
ou nada. A ordem de `abrir`:
  0. `pdf` que não é `bytes` nem `bytearray`: `tipo_nao_aceito`, sem máquina virtual;
  1. mais que `entrada_max_bytes`: `grande_demais`, sem máquina virtual;
  2. sem `%PDF-` inteiro nos primeiros 1024 bytes: `tipo_nao_aceito`, sem máquina;
  3. pega uma vaga da fila de vagas livres `[0, ..., simultaneos - 1]`, esperando
     se preciso;
  4. roda o executor com o disco de entrada montado com os limites;
  5. encerramento por prazo: `tempo_esgotado`; morta por memória:
     `memoria_esgotada`; senão, `validar_saida`. Qualquer outra exceção (inclusive
     `OSError` da leitura da saída e `MaquinaNaoMorreu`) vira `Recusa("nao_abriu")`;
  6. com recusa, limpa, devolve a vaga, registra e propaga. Com sucesso, entrega o
     `Aberto` e só limpa e devolve a vaga ao sair do contexto.

A saída só é lida depois de o executor terminar, e o executor só termina com a
máquina virtual morta: o SHA-256 que `validar_saida` calcula vale para o arquivo
que o chamador lê dentro do contexto, porque ninguém mais escreve nele.

A limpeza acontece sempre, e a vaga é devolvida sempre, num `finally` aberto logo
depois de pegá-la, mesmo que a limpeza falhe. `limpar` do executor tenta todos os
passos e sobe a primeira falha; o abridor tenta de novo e, se não fechar, registra
`limpeza_falhou`: a sobra fica para a varredura da partida. Quando `executar`
levanta, o erro (ou outro da cadeia dele) leva a execução no atributo `execucao`, e
o abridor chama `limpar` de novo por ela.

Quarentena: a vaga não volta para as livres, e fica fora de uso até a próxima
partida do serviço (que varre as sobras), quando o processo da máquina virtual pode
continuar vivo com o uid dela: com `MaquinaNaoMorreu` (levantada pelo `executar` ou
pelo `limpar`, ou escondida na cadeia de exceções), ou quando `executar` levantou e
a nova limpeza pela execução do erro também não fecha. Registra
`vaga_em_quarentena`. Com todas as vagas em quarentena, `admitir` dá falso
e `abrir` levanta `SemVaga` (também para quem já esperava): o serviço responde 503
em vez de esperar para sempre.

Admissão (`admitir` e `liberar`) é contada à parte, para o serviço: no máximo as
vagas fora de quarentena mais `espera_max` pedidos entre admitidos e em execução.
`abrir` não depende dela.

Registros: uma linha JSON por pedido (`evento` "abrir"), só com `CAMPOS_DO_REGISTRO`
(identificador do pedido, tamanhos, tempos, contagens, motivo e vaga). Nunca bytes
do documento. Nos casos raros, uma linha a mais antes dela, com `evento`,
`pedido` e `vaga`: `limpeza_falhou` ou `vaga_em_quarentena`.

Teste de saída (`sondar`): o disco de entrada vai no modo 1, com os alvos em JSON
(`{"alvos": [["ip", porta], ...]}`, de 1 a `ALVOS_MAX`), na mesma máquina virtual nova,
pelo mesmo executor, com a mesma vaga, limpeza e quarentena de `abrir`. Volta o
relatório (um objeto JSON) só se a máquina deixou o bloco de estado da situação 3 com
um corpo de até `TETO_DO_RELATORIO` bytes que é JSON válido; qualquer outra coisa é
`Recusa("nao_abriu")`. A forma do relatório é conferida por `publicar.avaliar`. Um
registro por sonda, com `evento` "sonda" e os mesmos campos.
"""

import ipaddress
import json
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from ia.caixa.hospedeiro.envelope import MODO_SONDA, RELATORIO, montar_entrada
from ia.caixa.hospedeiro.executor import Encerramento, ExecutorDeMaquina, MaquinaNaoMorreu
# `_abrir_sem_seguir_link` e `_ler_estado`: a mesma leitura do disco de saída e do bloco
# de estado que `validar_saida` faz, para o relatório da sonda.
from ia.caixa.hospedeiro.saida import _abrir_sem_seguir_link, _ler_estado, validar_saida
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.recusas import Recusa

CAMPOS_DO_REGISTRO = frozenset({
    "evento", "pedido", "bytes_entrada", "resultado", "motivo", "paginas", "bytes_saida",
    "ms_fila", "ms_maquina", "ms_total", "encerramento", "vaga"})

# O poppler aceita a marca nos primeiros 1024 bytes; aqui ela precisa caber inteira.
MARCA_PDF = b"%PDF-"
JANELA_DA_MARCA = 1024

# Teste de saída: alvos por sonda (o mesmo teto do programa de dentro) e o maior
# relatório aceito (o de dentro tem menos de 2 KiB).
ALVOS_MAX = 16
TETO_DO_RELATORIO = 64 * 1024
PEDIDO_DA_SONDA = "sonda"

# Tentativas de `limpar` pelo abridor: com a execução que `executar` devolveu, a
# primeira e mais uma; com a que veio na exceção, uma (o executor já tentou a dele).
_TENTATIVAS_DE_LIMPEZA = 2
_TENTATIVAS_PELA_EXCECAO = 1

_TRAVA_DA_SAIDA = threading.Lock()


class SemVaga(RuntimeError):
    """Todas as vagas estão em quarentena: nenhuma máquina virtual roda até a próxima
    partida. Não é recusa do documento; o serviço responde 503."""


def registrar_em_saida_padrao(evento: dict) -> None:
    """Escreve o evento numa linha JSON na saída padrão e esvazia o buffer."""
    linha = json.dumps(evento, ensure_ascii=False, sort_keys=True) + "\n"
    with _TRAVA_DA_SAIDA:
        sys.stdout.write(linha)
        sys.stdout.flush()


@dataclass(frozen=True)
class Aberto:
    """Documento aberto e conferido: os quadros estão em `[inicio, inicio + tamanho)`
    de `caminho`, que só existe dentro do contexto de `Abridor.abrir`."""
    caminho: Path
    inicio: int
    tamanho: int
    total_paginas: int
    sha256: str


def _ms(inicio: float) -> int:
    return int(round((time.monotonic() - inicio) * 1000.0))


def _registro_novo(pedido: str, bytes_entrada: int) -> dict:
    return {
        "evento": "abrir", "pedido": pedido, "bytes_entrada": bytes_entrada,
        "resultado": "interrompido", "motivo": None, "paginas": None, "bytes_saida": None,
        "ms_fila": None, "ms_maquina": None, "ms_total": None, "encerramento": None,
        "vaga": None}


def _cadeia(erro: BaseException | None) -> Iterator[BaseException]:
    """`erro` e a cadeia dele (`__cause__`, senão `__context__`), sem repetir."""
    vistos = set()
    while erro is not None and id(erro) not in vistos:
        yield erro
        vistos.add(id(erro))
        erro = erro.__cause__ if erro.__cause__ is not None else erro.__context__


def _maquina_nao_morreu(erro: BaseException | None) -> MaquinaNaoMorreu | None:
    """A `MaquinaNaoMorreu` em `erro` ou na cadeia dele."""
    for elo in _cadeia(erro):
        if isinstance(elo, MaquinaNaoMorreu):
            return elo
    return None


def _execucao_da_cadeia(erro: BaseException | None):
    """A execução que algum erro da cadeia leva no atributo `execucao`, ou None."""
    for elo in _cadeia(erro):
        execucao = getattr(elo, "execucao", None)
        if execucao is not None:
            return execucao
    return None


# Teste de saída


def _conferir_alvos(alvos) -> list:
    """Os alvos como lista de (ip, porta): de 1 a `ALVOS_MAX`, IP literal e porta de 1 a
    65535. Levanta `ValueError`."""
    if isinstance(alvos, (str, bytes)) or not isinstance(alvos, (list, tuple)):
        raise ValueError("os alvos da sonda são uma lista de (ip, porta)")
    if not 1 <= len(alvos) <= ALVOS_MAX:
        raise ValueError(f"a sonda leva de 1 a {ALVOS_MAX} alvos")
    conferidos = []
    for alvo in alvos:
        if not isinstance(alvo, (list, tuple)) or len(alvo) != 2:
            raise ValueError("cada alvo da sonda é um par (ip, porta)")
        ip, porta = alvo
        if not isinstance(ip, str) or type(porta) is not int or not 1 <= porta <= 65535:
            raise ValueError("cada alvo da sonda é um IP em texto e uma porta de 1 a 65535")
        ipaddress.ip_address(ip)   # ValueError se não for IP literal
        conferidos.append((ip, porta))
    return conferidos


def _ler_corpo_do_relatorio(caminho: Path, lim: Limites) -> bytes:
    """O corpo do relatório no disco de saída. Levanta `Recusa("nao_abriu")` se o bloco
    de estado não é o da situação 3 (sem páginas) ou o corpo passa do teto."""
    with _abrir_sem_seguir_link(caminho) as arquivo:
        estado = _ler_estado(arquivo, lim)
        if estado.situacao != RELATORIO or estado.total_paginas != 0:
            raise Recusa("nao_abriu")
        if not 1 <= estado.bytes_corpo <= TETO_DO_RELATORIO:
            raise Recusa("nao_abriu")
        corpo = arquivo.read(estado.bytes_corpo)
    if len(corpo) != estado.bytes_corpo:
        raise Recusa("nao_abriu")
    return corpo


def _sem_chave_repetida(pares) -> dict:
    dados = {}
    for chave, valor in pares:
        if chave in dados:
            raise ValueError("chave repetida no relatório")
        dados[chave] = valor
    return dados


def _sem_constante(nome):
    raise ValueError(f"valor não permitido no relatório: {nome}")


def _interpretar_relatorio(corpo: bytes) -> dict:
    """O relatório como objeto JSON (UTF-8 estrito, sem chave repetida, sem NaN)."""
    try:
        relatorio = json.loads(corpo.decode("utf-8"), object_pairs_hook=_sem_chave_repetida,
                               parse_constant=_sem_constante)
    except ValueError as erro:   # inclui UnicodeDecodeError e JSONDecodeError
        raise Recusa("nao_abriu") from erro
    if not isinstance(relatorio, dict):
        raise Recusa("nao_abriu")
    return relatorio


class Abridor:
    def __init__(self, executor: ExecutorDeMaquina, lim: Limites = LIMITES,
                 registrar: Callable[[dict], None] = registrar_em_saida_padrao) -> None:
        if lim.simultaneos < 1 or lim.espera_max < 0:
            raise ValueError("o abridor precisa de ao menos uma vaga e de fila não negativa")
        self._executor = executor
        self._lim = lim
        self._registrar = registrar
        self._condicao = threading.Condition()
        self._livres = deque(range(lim.simultaneos))
        self._quarentena = set()
        self._esperando = 0
        self._admitidos = 0

    # Admissão (do serviço) e contagens

    def admitir(self) -> bool:
        """Reserva lugar para um pedido; falso quando vagas e fila de espera estão
        cheias, ou quando todas as vagas estão em quarentena."""
        with self._condicao:
            possiveis = self._vagas_possiveis()
            if possiveis == 0 or self._admitidos >= possiveis + self._lim.espera_max:
                return False
            self._admitidos += 1
            return True

    def liberar(self) -> None:
        """Devolve o lugar reservado por `admitir`."""
        with self._condicao:
            if self._admitidos <= 0:
                raise RuntimeError("liberar sem admitir")
            self._admitidos -= 1

    def em_uso(self) -> int:
        """Vagas ocupadas por pedidos (máquinas virtuais vivas ou ainda sendo limpas)."""
        with self._condicao:
            return self._lim.simultaneos - len(self._livres) - len(self._quarentena)

    def na_fila(self) -> int:
        """Pedidos esperando vaga dentro de `abrir`."""
        with self._condicao:
            return self._esperando

    def em_quarentena(self) -> int:
        """Vagas fora de uso até a próxima partida, por máquina que não morreu."""
        with self._condicao:
            return len(self._quarentena)

    @property
    def limites(self) -> Limites:
        """Os limites deste abridor (o serviço tira deles o teto de entrada). Só leitura."""
        return self._lim

    # Vagas

    def _vagas_possiveis(self) -> int:
        return self._lim.simultaneos - len(self._quarentena)

    def _pegar_vaga(self) -> int:
        with self._condicao:
            self._esperando += 1
            try:
                while not self._livres:
                    if self._vagas_possiveis() == 0:
                        raise SemVaga("todas as vagas estão em quarentena")
                    self._condicao.wait()
                return self._livres.popleft()
            finally:
                self._esperando -= 1

    def _devolver_vaga(self, vaga: int, quarentena: bool) -> None:
        with self._condicao:
            if quarentena:
                self._quarentena.add(vaga)
                # Quem espera precisa saber se ainda pode vir alguma vaga.
                self._condicao.notify_all()
            else:
                self._livres.append(vaga)
                self._condicao.notify()

    # Abrir

    @contextmanager
    def abrir(self, pdf: bytes, pedido: str) -> Iterator[Aberto]:
        """Abre o PDF numa máquina virtual nova. Levanta `Recusa` (ou `SemVaga`); com
        sucesso, entrega o `Aberto`, e a limpeza e a vaga só voltam ao sair do contexto."""
        inicio = time.monotonic()
        if not isinstance(pdf, (bytes, bytearray)):
            # Nem dá para medir: recusa antes de tudo, sem vaga e sem máquina.
            self._recusar_sem_maquina(_registro_novo(pedido, None), "tipo_nao_aceito", inicio)
        registro = _registro_novo(pedido, len(pdf))
        if len(pdf) > self._lim.entrada_max_bytes:
            self._recusar_sem_maquina(registro, "grande_demais", inicio)
        if pdf.find(MARCA_PDF, 0, JANELA_DA_MARCA) < 0:
            self._recusar_sem_maquina(registro, "tipo_nao_aceito", inicio)

        execucao = None
        execucao_da_excecao = None
        quarentena = False
        vaga = self._pegar_vaga_registrando(registro, inicio)
        # O `try` vem logo depois da vaga: nenhuma linha entre os dois pode perdê-la.
        try:
            try:
                registro["vaga"] = vaga
                registro["ms_fila"] = _ms(inicio)
                # A entrada vai direto ao executor: nenhuma cópia do PDF fica aqui.
                execucao = self._executor.executar(
                    entrada=montar_entrada(pdf, self._lim), vaga=vaga, lim=self._lim)
                aberto = self._conferir(execucao, registro)
            except Recusa as recusa:
                registro["resultado"] = "recusa"
                registro["motivo"] = recusa.motivo
                raise
            except Exception as erro:
                registro["resultado"] = "recusa"
                registro["motivo"] = "nao_abriu"
                quarentena = _maquina_nao_morreu(erro) is not None
                execucao_da_excecao = _execucao_da_cadeia(erro)
                raise Recusa("nao_abriu") from erro
            registro["paginas"] = aberto.total_paginas
            registro["bytes_saida"] = aberto.tamanho
            yield aberto
            registro["resultado"] = "aberto"
        finally:
            try:
                if execucao is not None:
                    # `executar` voltou: o processo já foi esperado morto. Só a
                    # `MaquinaNaoMorreu` põe a vaga em quarentena.
                    _, presa = self._limpar(execucao, pedido, vaga, _TENTATIVAS_DE_LIMPEZA)
                    quarentena = quarentena or presa
                elif execucao_da_excecao is not None:
                    # `executar` levantou: se a limpeza por ela não fecha, o processo pode
                    # estar vivo com o uid da vaga.
                    fechou, presa = self._limpar(execucao_da_excecao, pedido, vaga,
                                                 _TENTATIVAS_PELA_EXCECAO)
                    quarentena = quarentena or presa or not fechou
                # Sem execução nenhuma, `executar` levantou e já limpou o que criou.
            finally:
                self._devolver_vaga(vaga, quarentena=quarentena)
                if quarentena:
                    self._registrar_sem_falhar(
                        {"evento": "vaga_em_quarentena", "pedido": pedido, "vaga": vaga})
                registro["ms_total"] = _ms(inicio)
                self._registrar_sem_falhar(registro)

    # Teste de saída

    def sondar(self, alvos: list[tuple[str, int]]) -> dict:
        """Roda o teste de saída numa máquina virtual nova e devolve o relatório.

        Entrada no modo 1 com os alvos; mesma máquina virtual, mesmo executor, mesma vaga
        e mesma limpeza (sempre) de `abrir`. Levanta `ValueError` com alvos fora do
        combinado (sem máquina virtual), `Recusa("nao_abriu")` se não vier a situação 3
        com JSON válido, e `SemVaga` com todas as vagas em quarentena.
        """
        alvos = _conferir_alvos(alvos)
        conteudo = json.dumps({"alvos": [[ip, porta] for ip, porta in alvos]}).encode("ascii")
        inicio = time.monotonic()
        registro = _registro_novo(PEDIDO_DA_SONDA, len(conteudo))
        registro["evento"] = "sonda"
        execucao = None
        execucao_da_excecao = None
        quarentena = False
        vaga = self._pegar_vaga_registrando(registro, inicio)
        # Como em `abrir`: o `try` vem logo depois da vaga.
        try:
            try:
                registro["vaga"] = vaga
                registro["ms_fila"] = _ms(inicio)
                execucao = self._executor.executar(
                    entrada=montar_entrada(conteudo, self._lim, MODO_SONDA), vaga=vaga,
                    lim=self._lim)
                relatorio = self._ler_relatorio(execucao, registro)
            except Recusa as recusa:
                registro["resultado"] = "recusa"
                registro["motivo"] = recusa.motivo
                raise
            except Exception as erro:
                registro["resultado"] = "recusa"
                registro["motivo"] = "nao_abriu"
                quarentena = _maquina_nao_morreu(erro) is not None
                execucao_da_excecao = _execucao_da_cadeia(erro)
                raise Recusa("nao_abriu") from erro
            registro["resultado"] = "relatorio"
            return relatorio
        finally:
            try:
                if execucao is not None:
                    _, presa = self._limpar(execucao, PEDIDO_DA_SONDA, vaga, _TENTATIVAS_DE_LIMPEZA)
                    quarentena = quarentena or presa
                elif execucao_da_excecao is not None:
                    fechou, presa = self._limpar(execucao_da_excecao, PEDIDO_DA_SONDA, vaga,
                                                 _TENTATIVAS_PELA_EXCECAO)
                    quarentena = quarentena or presa or not fechou
            finally:
                self._devolver_vaga(vaga, quarentena=quarentena)
                if quarentena:
                    self._registrar_sem_falhar(
                        {"evento": "vaga_em_quarentena", "pedido": PEDIDO_DA_SONDA, "vaga": vaga})
                registro["ms_total"] = _ms(inicio)
                self._registrar_sem_falhar(registro)

    def _ler_relatorio(self, execucao, registro: dict) -> dict:
        """Chamado só depois de `executar` voltar, com a máquina morta. Fora da situação 3
        com um corpo JSON válido, tudo é `nao_abriu` (inclusive prazo e memória)."""
        encerramento = execucao.encerramento
        if not isinstance(encerramento, Encerramento):
            raise Recusa("nao_abriu")
        registro["encerramento"] = encerramento.como
        registro["ms_maquina"] = int(round(encerramento.ms_maquina))
        if encerramento.como == "prazo" or encerramento.sem_memoria:
            raise Recusa("nao_abriu")
        corpo = _ler_corpo_do_relatorio(Path(execucao.saida), self._lim)
        registro["bytes_saida"] = len(corpo)
        return _interpretar_relatorio(corpo)

    def _pegar_vaga_registrando(self, registro: dict, inicio: float) -> int:
        try:
            return self._pegar_vaga()
        except SemVaga:
            registro["resultado"] = "sem_vaga"
            registro["ms_fila"] = registro["ms_total"] = _ms(inicio)
            self._registrar_sem_falhar(registro)
            raise

    def _conferir(self, execucao, registro: dict) -> Aberto:
        """Mapa de recusas. Chamado só depois de `executar` voltar, com a máquina morta."""
        encerramento = execucao.encerramento
        if not isinstance(encerramento, Encerramento):
            raise Recusa("nao_abriu")
        registro["encerramento"] = encerramento.como
        registro["ms_maquina"] = int(round(encerramento.ms_maquina))
        if encerramento.como == "prazo":
            raise Recusa("tempo_esgotado")
        if encerramento.sem_memoria:
            raise Recusa("memoria_esgotada")
        valido = validar_saida(execucao.saida, self._lim)
        return Aberto(Path(execucao.saida), valido.inicio, valido.tamanho,
                      valido.total_paginas, valido.sha256)

    def _limpar(self, execucao, pedido: str, vaga: int, tentativas: int) -> tuple:
        """Chama `execucao.limpar()` até `tentativas` vezes, até uma passar. Nunca levanta
        `Exception`: se todas falham, registra `limpeza_falhou`. Devolve `(fechou,
        nao_morreu)`: se alguma chamada terminou sem erro, e se alguma falha foi
        `MaquinaNaoMorreu`."""
        nao_morreu = False
        for _ in range(tentativas):
            try:
                execucao.limpar()
                return True, nao_morreu
            except Exception as erro:
                if _maquina_nao_morreu(erro) is not None:
                    nao_morreu = True
        self._registrar_sem_falhar({"evento": "limpeza_falhou", "pedido": pedido, "vaga": vaga})
        return False, nao_morreu

    def _recusar_sem_maquina(self, registro: dict, motivo: str, inicio: float) -> None:
        registro["resultado"] = "recusa"
        registro["motivo"] = motivo
        registro["ms_total"] = _ms(inicio)
        self._registrar_sem_falhar(registro)
        raise Recusa(motivo)

    def _registrar_sem_falhar(self, evento: dict) -> None:
        # Um registro que falha (saída padrão fechada) não muda a resposta do pedido.
        try:
            self._registrar(evento)
        except Exception:
            pass
