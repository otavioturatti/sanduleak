"""Entrada direta da demonstração: abre a sessão de uma conta do acesso que o painel acabou de reservar.

Segurança: isto existe só na pilha da demonstração (o painel), só com dado fictício e só para contas que o
painel criou e reservou no mesmo pedido; nada que vem do navegador escolhe a conta. O back não tem atalho de
entrada, nem aqui nem em produção: o painel faz as mesmas três chamadas que o app faz (pedir o link, abrir o
link, enviar o código) e lê o link e o código da caixa de saída, o simulador de e-mail e SMS que só existe
na demonstração. O cookie da sessão é repassado ao navegador como o back mandou, sem mexer em atributo.
"""
import http.client
import json
import secrets
import time
import urllib.error
import urllib.request

from painel import caixa as caixa_de_saida

# papel no endereço: (campo do e-mail no acesso, campo do celular, como a tela chama a conta)
PAPEIS = {
    "mae": ("mae_email", "mae_celular", "mãe"),
    "profissional": ("prof_email", "prof_celular", "profissional"),
    "escola": ("escola_email", "escola_celular", "escola"),
}


class FalhaNaEntrada(Exception):
    """O texto é o que a pessoa lê na página de erro: português, sem contato, token nem código."""


def contatos(acesso, papel):
    campo_email, campo_celular, nome = PAPEIS[papel]
    email, celular = getattr(acesso, campo_email), getattr(acesso, campo_celular)
    if not email or not celular:
        raise FalhaNaEntrada(f"Este acesso foi preparado sem a conta da {nome}.")
    return email, celular


def _pedir(api, origem, caminho, corpo, prazo_s):
    """POST em JSON com a origem do app, como o navegador manda. Devolve o status e os Set-Cookie crus."""
    pedido = urllib.request.Request(api.rstrip("/") + caminho, data=json.dumps(corpo).encode("utf-8"), method="POST",
                                    headers={"Origin": origem, "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener().open(pedido, timeout=prazo_s) as resposta:
            return resposta.status, resposta.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as erro:
        erro.close()
        return erro.code, []
    except (OSError, ValueError, http.client.HTTPException) as erro:
        raise FalhaNaEntrada("O app não respondeu ao painel.") from erro


def _exigir(esperados, etapa, status):
    if status == 429:
        raise FalhaNaEntrada("O app recebeu muitos pedidos de entrada neste minuto. Tente de novo em um minuto.")
    if status not in esperados:
        raise FalhaNaEntrada(f"O app respondeu {status} ao {etapa}.")


def _aviso(caixa, contato, desde, prazo_s, o_que):
    try:
        return caixa_de_saida.ultima_mensagem(caixa, contato, desde, prazo_s=prazo_s)
    except TimeoutError as erro:
        raise FalhaNaEntrada(f"{o_que} não chegou a tempo.") from erro


def cookies_para_repassar(cabecalhos, origem):
    """Os Set-Cookie do back, iguais. Recusa o que valeria para mais endereços ou com menos proteção."""
    if not cabecalhos:
        raise FalhaNaEntrada("O app não devolveu a sessão.")
    for cabecalho in cabecalhos:
        atributos = [parte.strip().lower() for parte in cabecalho.split(";")[1:]]
        fraco = ("httponly" not in atributos or "path=/" not in atributos
                 or any(a.startswith("domain") for a in atributos)
                 or (origem.lower().startswith("https://") and "secure" not in atributos)
                 or "\r" in cabecalho or "\n" in cabecalho)
        if fraco:
            raise FalhaNaEntrada("O app devolveu uma sessão que o painel não repassa.")
    return list(cabecalhos)


def entrar(api, origem, caixa, acesso, papel, prazo_s=15.0):
    """Entra na conta `papel` de `acesso` e devolve os Set-Cookie da sessão, como o back mandou."""
    email, celular = contatos(acesso, papel)
    aparelho = "entrada-direta-" + secrets.token_hex(12)  # navegador novo a cada entrada: o back pede o código
    desde = time.time() - 1
    status, _ = _pedir(api, origem, "/auth/link", {"email": email, "celular": celular}, prazo_s)
    _exigir((202,), "pedir o link de entrada", status)
    aviso = _aviso(caixa, email, desde, prazo_s, "O link de entrada")
    if "#t=" not in aviso:
        raise FalhaNaEntrada("O aviso do link de entrada veio sem o link.")
    token = aviso.split("#t=", 1)[1].split()[0].strip()
    desde = time.time() - 1
    status, cookies = _pedir(api, origem, "/auth/link/confirm", {"token": token, "deviceId": aparelho}, prazo_s)
    _exigir((202, 204), "abrir o link de entrada", status)
    if status == 202:
        aviso = _aviso(caixa, celular, desde, prazo_s, "O código do aparelho")
        achado = caixa_de_saida.CODIGO.search(caixa_de_saida.LINK.sub(" ", aviso.partition("\n\n")[2]))
        if not achado:
            raise FalhaNaEntrada("O aviso do código veio sem o código.")
        status, cookies = _pedir(api, origem, "/auth/device/confirm",
                                 {"token": token, "deviceId": aparelho, "codigo": achado.group(1)}, prazo_s)
        _exigir((204,), "enviar o código", status)
    return cookies_para_repassar(cookies, origem)
