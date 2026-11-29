"""Cotas por conta (D71): envios e páginas por dia, e o limite menor para a conta que falha muito.

A conta é a chave opaca que a aplicação manda no cabeçalho Conta, sem nenhum dado pessoal.
Ela só fica na memória deste objeto: nunca vai para registro, disco ou mensagem de erro.

Regras (contrato do simulador e Tarefa 5 do plano do módulo):
- Todo 202 conta como envio, inclusive o recusado. Com 50 envios no dia, o 51º é recusado.
  A porta usa reservar_envio, que confere e conta sob a mesma trava; registrar_envio
  (contar sem conferir) é o da retomada, e envio_permitido só consulta.
- Páginas contam quando a caixa abre: a reserva confere e soma sob a mesma trava, então dois
  laudos da mesma conta ao mesmo tempo nunca passam juntos das 300 páginas do dia.
- O dia é o dia civil em UTC-3 fixo, calculado por quem chama (limites.dia_de).
- Falhas seguidas: toda recusa soma uma, menos limite_diario, que não mexe; documento aberto
  zera. Com falhas_seguidas_para_reduzir ou mais, valem os limites reduzidos, sem olhar o dia,
  até a conta ter um documento aberto. Os valores reduzidos estão em Limites, a confirmar pelo João.

Tudo fica em memória. Ao subir, o comandante refaz as cotas repassando os eventos do diário.
Só biblioteca padrão.
"""
from __future__ import annotations

import threading

from ia.modulo.limites import LIMITES, Limites

_LIMITE_DIARIO = "limite_diario"
# Dias guardados por conta: o de hoje e o de ontem, para o pedido que calculou o dia antes da
# meia-noite e chega depois. Dia mais velho que esses dois não é mais contado, e a cota dele
# falha fechado: conferir devolve falso.
_DIAS_GUARDADOS = 2


class Cotas:
    """Contagem de envios, páginas e falhas seguidas por conta, segura entre linhas de execução."""

    def __init__(self, lim: Limites = LIMITES):
        self.lim = lim
        self._trava = threading.Lock()
        # conta -> dia -> [envios, paginas]. Só os dias mais recentes ficam (ver _uso_do_dia).
        self._uso: dict[str, dict[str, list[int]]] = {}
        # conta -> falhas seguidas. Conta sem falha não tem entrada.
        self._falhas: dict[str, int] = {}

    # Tudo o que começa com _ e não é __init__ é chamado com a trava já tomada.

    def _limites(self, conta: str) -> tuple[int, int]:
        if self._falhas.get(conta, 0) >= self.lim.falhas_seguidas_para_reduzir:
            return self.lim.envios_por_dia_reduzido, self.lim.paginas_por_dia_reduzido
        return self.lim.envios_por_dia, self.lim.paginas_por_dia

    def _usado(self, conta: str, dia: str) -> tuple[int, int]:
        envios, paginas = self._uso.get(conta, {}).get(dia, (0, 0))
        return envios, paginas

    def _velho_demais(self, conta: str, dia: str) -> bool:
        """Dia fora da memória e mais velho que todos os _DIAS_GUARDADOS guardados da conta.

        Não há mais como saber quanto a conta usou nele; quem confere a cota falha fechado.
        Conta sem histórico (ou com menos dias guardados) não tem dia velho demais.
        """
        dias = self._uso.get(conta, {})
        return dia not in dias and len(dias) >= _DIAS_GUARDADOS and dia < min(dias)

    def _uso_do_dia(self, conta: str, dia: str) -> list[int] | None:
        """O contador [envios, paginas] da conta no dia, criado se faltar; None se o dia é velho demais.

        Ao criar um dia, ficam na memória só os _DIAS_GUARDADOS mais recentes da conta (o
        formato AAAA-MM-DD ordena como texto). O dia de hoje é sempre o mais recente, então
        a contagem dele nunca se perde; a de ontem também não, e o pedido atrasado da
        meia-noite cai no contador certo. Um dia mais velho que esses não é criado.
        """
        if self._velho_demais(conta, dia):
            return None
        dias = self._uso.setdefault(conta, {})
        contador = dias.get(dia)
        if contador is None:
            contador = dias[dia] = [0, 0]
            for antigo in sorted(dias)[:-_DIAS_GUARDADOS]:  # nunca o recém-criado: ele não é o mais velho
                del dias[antigo]
        return contador

    def envio_permitido(self, conta: str, dia: str) -> bool:
        """Se a conta ainda pode enviar no dia: os envios já contados estão abaixo do limite dela.

        Falso para dia velho demais (falha fechado).
        """
        with self._trava:
            if self._velho_demais(conta, dia):
                return False
            envios, _ = self._usado(conta, dia)
            return envios < self._limites(conta)[0]

    def registrar_envio(self, conta: str, dia: str) -> None:
        """Conta um envio sem conferir. É o que a retomada usa ao repassar os eventos do diário.

        Dia velho demais não é guardado: não muda nenhuma cota que ainda possa ser consultada.
        """
        with self._trava:
            contador = self._uso_do_dia(conta, dia)
            if contador is not None:
                contador[0] += 1

    def reservar_envio(self, conta: str, dia: str) -> bool:
        """Confere e conta o envio de uma vez, sob a trava: é o que a porta usa.

        Devolve se o envio estava permitido (os já contados, antes deste, abaixo do limite
        da conta). Conta sempre, mesmo quando devolve falso: todo 202 conta como envio,
        inclusive o recusado por limite_diario, e assim a contagem ao vivo é igual à que a
        retomada refaz com registrar_envio. Dois envios ao mesmo tempo nunca passam juntos
        do limite do dia. Dia velho demais: falso, sem contar (falha fechado).
        """
        with self._trava:
            contador = self._uso_do_dia(conta, dia)
            if contador is None:
                return False
            permitido = contador[0] < self._limites(conta)[0]
            contador[0] += 1
            return permitido

    def devolver_envio(self, conta: str, dia: str) -> None:
        """Desfaz um reservar_envio cujo pedido não virou protocolo (corpo incompleto: 400, nenhum 202).

        Nunca desce abaixo de zero. Não mexe nas falhas seguidas.
        """
        with self._trava:
            contador = self._uso.get(conta, {}).get(dia)
            if contador is not None and contador[0] > 0:
                contador[0] -= 1

    def reservar_paginas(self, conta: str, dia: str, n: int) -> bool:
        """Confere e soma n páginas sob a trava. Falso, sem somar nada, se o usado mais n passa do limite.

        Falso também para dia velho demais (falha fechado). n que não é inteiro positivo
        levanta ValueError: devolver páginas à cota não existe.
        """
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise ValueError("número de páginas inválido")
        with self._trava:
            if self._velho_demais(conta, dia):
                return False
            _, paginas = self._usado(conta, dia)
            if paginas + n > self._limites(conta)[1]:
                return False
            self._uso_do_dia(conta, dia)[1] += n
            return True

    def registrar_desfecho(self, conta: str, recusa: str | None) -> None:
        """None (documento aberto) zera as falhas; limite_diario não mexe; qualquer outra recusa soma uma."""
        with self._trava:
            if recusa is None:
                self._falhas.pop(conta, None)
            elif recusa != _LIMITE_DIARIO:
                self._falhas[conta] = self._falhas.get(conta, 0) + 1

    def falhas_seguidas(self, conta: str) -> int:
        """Quantas recusas seguidas (fora limite_diario) desde o último documento aberto."""
        with self._trava:
            return self._falhas.get(conta, 0)

    def limites_de(self, conta: str) -> tuple[int, int]:
        """(envios, páginas) por dia da conta: os normais, ou os reduzidos depois de muitas falhas seguidas."""
        with self._trava:
            return self._limites(conta)
