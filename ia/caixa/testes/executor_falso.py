"""Executor falso para os testes do abridor e do serviço.

Faz o papel de `ExecutorFirecracker` sem máquina virtual: para cada chamada a
`executar`, cria uma pasta própria dentro de `pasta` (a "jaula"), grava nela a
entrada recebida e um disco de saída conforme o comportamento da vez, e devolve
uma execução com `saida`, `encerramento` e `limpar()`, como a de verdade.

Comportamentos (um por chamada, na ordem; quando a lista acaba, o último se repete):
    pronto:N          saída válida com N páginas de 2 x 1 pontos, no dpi da entrada;
    recusa:<motivo>   bloco de estado com a recusa de dentro;
    sem_estado        disco de saída sem bloco de estado; o processo "saiu";
    prazo             saída válida, mas o tempo acabou (encerramento "prazo");
    sem_memoria       saída válida, mas o núcleo matou a máquina por memória;
    lixo              bloco de estado de pronto com um corpo que não é quadro;
    excecao           `executar` falha; como o de verdade, limpa antes de subir, e o
                      erro que sobe leva a execução no atributo `execucao`;
    sem_saida         a execução volta, mas o disco de saída não existe;
    nao_morreu        `executar` levanta `MaquinaNaoMorreu` (o processo não morreu no
                      prazo) depois de tentar a própria limpeza; a exceção leva a
                      execução no atributo `execucao`.

O disco de saída é montado com as funções do próprio programa de dentro
(`bloco_de_estado` e `cabecalho_do_quadro`), e o dpi vem do pedido lido da
entrada recebida (`ler_pedido`), como dentro da máquina virtual.

Para conferir o abridor, guarda as entradas e as vagas recebidas, conta as
chamadas a `executar` e a `limpar` (`limpezas`, inclusive as que não fazem nada
porque a execução já estava limpa), as limpezas que apagaram a pasta (`apagadas`),
a simultaneidade máxima (de `executar` até a limpeza terminar) e as vagas repetidas
entre execuções vivas. Com `bloquear`,
cada `executar` espera o evento antes de gravar a saída. Com
`falhas_na_limpeza=n`, as n primeiras chamadas a `limpar` (somadas entre todas as
execuções) levantam `erro_na_limpeza` sem apagar nada, e a seguinte apaga. Como no
de verdade, uma falha do `limpar` chamado de dentro do `executar` é o que sobe.
"""

import shutil
import threading
from pathlib import Path

from ia.caixa.dentro.dentro import bloco_de_estado, cabecalho_do_quadro, ler_pedido
from ia.caixa.hospedeiro.envelope import PRONTO, RECUSA, TAMANHO_BLOCO_ENTRADA, TAMANHO_BLOCO_ESTADO
from ia.caixa.hospedeiro.executor import Encerramento, MaquinaNaoMorreu
from ia.caixa.recusas import MOTIVOS

SIMPLES = ("sem_estado", "prazo", "sem_memoria", "lixo", "excecao", "sem_saida", "nao_morreu")

# Quanto um `executar` bloqueado espera o evento antes de desistir (teste travado).
_ESPERA_MAX_S = 60.0
_MS_MAQUINA = 1.0


def _conferir_comportamento(comportamento: str) -> None:
    if comportamento in SIMPLES:
        return
    nome, _, valor = comportamento.partition(":")
    if nome == "pronto" and valor.isdigit() and int(valor) >= 1:
        return
    if nome == "recusa" and valor in MOTIVOS:
        return
    raise ValueError(f"comportamento desconhecido do executor falso: {comportamento!r}")


def _quadros(paginas: int, dpi: int) -> bytes:
    return b"".join(cabecalho_do_quadro(2, 1, pagina, paginas, dpi) + bytes(2 * 1 * 3)
                    for pagina in range(1, paginas + 1))


def _pronto(paginas: int, dpi: int) -> bytes:
    corpo = _quadros(paginas, dpi)
    return bloco_de_estado(PRONTO, None, paginas, len(corpo)) + corpo


class ExecucaoFalsa:
    """O que `ExecutorFalso.executar` devolve."""

    def __init__(self, dono: "ExecutorFalso", pasta: Path, vaga: int) -> None:
        self.saida = pasta / "saida.img"
        self.encerramento = None
        self._dono = dono
        self._pasta = pasta
        self._vaga = vaga
        self._limpa = False

    def limpar(self) -> None:
        dono = self._dono
        with dono._trava:
            dono.limpezas += 1
            if self._limpa:
                return
            if dono._falhas_restantes > 0:
                dono._falhas_restantes -= 1
                raise dono._erro_na_limpeza("falha de teste na limpeza do executor falso")
        shutil.rmtree(self._pasta, ignore_errors=False)
        with dono._trava:
            self._limpa = True
            dono.apagadas += 1
            dono.ativas -= 1
            dono._vagas_vivas.remove(self._vaga)


class ExecutorFalso:
    def __init__(self, comportamentos: list, pasta: Path,
                 bloquear: threading.Event | None = None, falhas_na_limpeza: int = 0,
                 erro_na_limpeza: type = PermissionError) -> None:
        if not comportamentos:
            raise ValueError("o executor falso precisa de ao menos um comportamento")
        for comportamento in comportamentos:
            _conferir_comportamento(comportamento)
        self._comportamentos = list(comportamentos)
        self.pasta = Path(pasta)
        self.bloquear = bloquear
        self._falhas_restantes = falhas_na_limpeza
        self._erro_na_limpeza = erro_na_limpeza
        self._trava = threading.Lock()
        self.entradas = []
        self.vagas = []
        self.eventos = []
        self.chamadas = 0
        self.limpezas = 0
        self.apagadas = 0
        self.ativas = 0
        self.simultaneas_max = 0
        self.vagas_repetidas = 0
        self._vagas_vivas = []

    def executar(self, *, entrada: bytes, vaga: int, lim) -> ExecucaoFalsa:
        with self._trava:
            numero = self.chamadas
            self.chamadas += 1
            comportamento = self._comportamentos[min(numero, len(self._comportamentos) - 1)]
            self.entradas.append(bytes(entrada))
            self.vagas.append(vaga)
            self.eventos.append(("inicio", numero))
            if vaga in self._vagas_vivas:
                self.vagas_repetidas += 1
            self._vagas_vivas.append(vaga)
            self.ativas += 1
            self.simultaneas_max = max(self.simultaneas_max, self.ativas)

        pasta = self.pasta / f"maquina-{numero:04d}"
        pasta.mkdir(parents=True)
        execucao = ExecucaoFalsa(self, pasta, vaga)
        try:
            (pasta / "entrada.img").write_bytes(entrada)
            if self.bloquear is not None and not self.bloquear.wait(_ESPERA_MAX_S):
                raise RuntimeError("executor falso bloqueado por tempo demais")
            execucao.encerramento = self._gravar_saida(comportamento, entrada, execucao.saida)
        except BaseException as erro:
            # Como o executor de verdade: em qualquer falha, limpa antes de subir, e o
            # erro que sobe (o da limpeza, se ela falhou) leva a execução, para o
            # chamador tentar de novo.
            try:
                execucao.limpar()
            except Exception as erro_da_limpeza:
                erro_da_limpeza.execucao = execucao
                raise
            erro.execucao = execucao
            raise
        with self._trava:
            self.eventos.append(("fim", numero))
        return execucao

    def _gravar_saida(self, comportamento: str, entrada: bytes, saida: Path) -> Encerramento:
        dpi = ler_pedido(entrada[:TAMANHO_BLOCO_ENTRADA]).dpi
        nome, _, valor = comportamento.partition(":")
        if nome == "excecao":
            raise RuntimeError("falha de teste do executor falso")
        if nome == "nao_morreu":
            raise MaquinaNaoMorreu("processo de teste que não morreu no prazo")
        if nome == "sem_saida":
            return Encerramento("estado", False, _MS_MAQUINA)
        if nome == "pronto":
            saida.write_bytes(_pronto(int(valor), dpi))
            return Encerramento("estado", False, _MS_MAQUINA)
        if nome == "recusa":
            saida.write_bytes(bloco_de_estado(RECUSA, valor, 0, 0))
            return Encerramento("estado", False, _MS_MAQUINA)
        if nome == "sem_estado":
            saida.write_bytes(bytes(TAMANHO_BLOCO_ESTADO))
            return Encerramento("saiu", False, _MS_MAQUINA)
        if nome == "prazo":
            saida.write_bytes(_pronto(1, dpi))
            return Encerramento("prazo", False, _MS_MAQUINA)
        if nome == "sem_memoria":
            saida.write_bytes(_pronto(1, dpi))
            return Encerramento("saiu", True, _MS_MAQUINA)
        if nome == "lixo":
            corpo = bytes((i * 37 + 11) % 256 for i in range(64))
            saida.write_bytes(bloco_de_estado(PRONTO, None, 1, len(corpo)) + corpo)
            return Encerramento("estado", False, _MS_MAQUINA)
        raise ValueError(f"comportamento desconhecido do executor falso: {comportamento!r}")
