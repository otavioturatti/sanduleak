"""Sobe o painel da demonstração e mantém o estoque de acessos prontos.

Uso (dentro do contêiner, a partir da pasta que contém o pacote painel):
    python -m painel --caixa /caixa-de-saida --estoque /dados/estoque.json --acervo /acervo --alvo 40

Do ambiente: ORIGEM (o endereço público do app, o mesmo App__Origem do back), REVISOR_EMAIL e
REVISOR_CELULAR (a conta de revisor criada pelo passo único "revisor" do compose).
"""
import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

from painel import semear, servidor
from painel.estoque import Estoque


def ler_opcoes(argv, ambiente):
    analisador = argparse.ArgumentParser(description="Painel da demonstração do Sanduleak.")
    analisador.add_argument("--endereco", default="0.0.0.0")
    analisador.add_argument("--porta", type=int, default=8200)
    analisador.add_argument("--caixa", type=Path, required=True)
    analisador.add_argument("--estoque", type=Path, required=True)
    analisador.add_argument("--acervo", type=Path, required=True)
    analisador.add_argument("--alvo", type=int, default=40)
    analisador.add_argument("--api", default="http://api:8080/api/v1")
    analisador.add_argument("--reservas-por-hora", type=int, default=10)
    opcoes = analisador.parse_args(argv)
    opcoes.origem = ambiente["ORIGEM"].rstrip("/")
    opcoes.app = opcoes.origem + "/"
    opcoes.revisor_email = ambiente["REVISOR_EMAIL"]
    opcoes.revisor_celular = ambiente["REVISOR_CELULAR"]
    return opcoes


def encher(estoque, alvo, preparar_um, esperar=time.sleep, rodadas=None):
    """Prepara acessos até `alvo` livres. Falha não para o painel: espera 30 s e tenta de novo."""
    feitas = 0
    while rodadas is None or feitas < rodadas:
        feitas += 1
        if estoque.livres() >= alvo:
            if rodadas is not None:
                return
            esperar(10)
            continue
        try:
            estoque.guardar(preparar_um())
            print(f"acesso pronto; livres: {estoque.livres()}", flush=True)
        except Exception as erro:  # o motivo vai ao registro, sem contato nem token
            print(f"falha ao preparar um acesso: {type(erro).__name__}: {erro}", flush=True)
            esperar(30)


def principal(argv=None, ambiente=None):
    opcoes = ler_opcoes(sys.argv[1:] if argv is None else argv, os.environ if ambiente is None else ambiente)
    estoque = Estoque(opcoes.estoque)
    roteiro = json.loads((opcoes.acervo / "roteiro.json").read_text(encoding="utf-8"))
    revisor = semear.Pessoa("revisor", opcoes.api, opcoes.origem, email=opcoes.revisor_email,
                            celular=opcoes.revisor_celular)
    pronto = {"revisor": False}

    def preparar_um():
        if not pronto["revisor"]:
            semear.entrar(revisor, opcoes.caixa)
            pronto["revisor"] = True
        try:
            return semear.preparar(opcoes.api, opcoes.origem, opcoes.caixa, revisor, roteiro,
                                   opcoes.acervo / "para-enviar")
        except semear.ErroAoPreparar:
            pronto["revisor"] = False  # a sessão do revisor pode ter vencido: entra de novo na próxima
            raise

    threading.Thread(target=encher, args=(estoque, opcoes.alvo, preparar_um), daemon=True).start()
    srv = servidor.criar((opcoes.endereco, opcoes.porta), estoque=estoque, caixa=opcoes.caixa,
                         acervo=opcoes.acervo, endereco_do_app=opcoes.app,
                         reservas_por_hora=opcoes.reservas_por_hora, api=opcoes.api, origem=opcoes.origem)
    print(f"painel em {opcoes.endereco}:{opcoes.porta}; alvo de {opcoes.alvo} acessos", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    principal()
