#!/usr/bin/env python3
"""RASCUNHO DE TESTE, DESCARTÁVEL (23/11/2026). Não é código do produto.

Mede quanto tempo leva uma caixa nova por documento, do comando de partida até os
pontos de imagem de cada página estarem do lado de fora. O trabalho é sempre o
mesmo: o pdftoppm abre um PDF sintético e devolve cada página em pontos de imagem
crus (PPM), a 150 pontos por polegada, a mesma resolução do leitor das rodadas.

Três arranjos, sempre com um ambiente novo por documento:
  processo   o pdftoppm como processo comum da máquina (linha de base, sem isolamento)
  conteiner  um contêiner Docker novo, sem rede, com sistema de arquivos só de
             leitura e usuário sem privilégio
  microvm    uma máquina virtual leve Firecracker nova, sem dispositivo de rede

O relógio é o monotônico da máquina. Em "processo" e "conteiner" a página conta
como entregue quando o último byte dela chega pelo cano de saída. Em "microvm" a
saída é um disco, e a página conta como entregue quando o último byte dela está
gravado no arquivo desse disco, do lado de fora.

Uso:
  python3 medir_partida.py --base /opt/caixa --lote NOME=PASTA [--lote ...] \
      --passadas 3 --saida resultado.json [--console sem_serial|quieto|falante] [--sonda]
"""
import argparse
import fcntl
import hashlib
import json
import math
import os
import select
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

RESOLUCAO = 150
MARCA_INICIO = b"CAIXA-INICIO\n"
MARCA_FIM = b"CAIXA-FIM "
F_SETPIPE_SZ = 1031
TAMANHO_DA_SAIDA = 256 * 1024 * 1024
LIMITE_S = 120
ARRANJOS = ("processo", "conteiner", "microvm")

LINHA_DO_NUCLEO = {
    "falante": "console=ttyS0 reboot=k panic=-1 pci=off ro init=/sbin/init",
    "quieto": "console=ttyS0 quiet loglevel=0 reboot=k panic=-1 pci=off ro init=/sbin/init "
              "i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd random.trust_cpu=on",
    "sem_serial": "8250.nr_uarts=0 quiet loglevel=0 reboot=k panic=-1 pci=off ro init=/sbin/init "
                  "i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd random.trust_cpu=on",
}


def agora():
    return time.monotonic_ns()


def ms(de, ate):
    return round((ate - de) / 1e6, 3)


class LeitorPPM:
    """Acompanha uma sequência de imagens PPM (P6) e avisa quando cada página termina."""

    def __init__(self):
        self.cabecalho = bytearray()
        self.falta = 0
        self.dimensoes = []

    def alimentar(self, dados):
        """Devolve quantas páginas terminaram dentro deste pedaço."""
        terminadas = 0
        i = 0
        n = len(dados)
        while i < n:
            if self.falta:
                passo = min(self.falta, n - i)
                self.falta -= passo
                i += passo
                if self.falta == 0:
                    terminadas += 1
                continue
            self.cabecalho.append(dados[i])
            i += 1
            if self.cabecalho.count(b"\n") == 3:
                partes = bytes(self.cabecalho).split()
                if len(partes) != 4 or partes[0] != b"P6" or partes[3] != b"255":
                    raise ValueError("cabeçalho inesperado: %r" % bytes(self.cabecalho[:40]))
                largura, altura = int(partes[1]), int(partes[2])
                self.dimensoes.append([largura, altura])
                self.falta = largura * altura * 3
                self.cabecalho = bytearray()
            elif len(self.cabecalho) > 64:
                raise ValueError("cabeçalho inesperado: %r" % bytes(self.cabecalho[:40]))
        return terminadas

    def inteiro(self):
        return self.falta == 0 and not self.cabecalho


def rodar_fluxo(comando, pdf):
    """Arranjos em que os pontos de imagem saem por um cano (processo e contêiner)."""
    erros = tempfile.TemporaryFile()
    r = {"ok": False, "erro": None}
    with open(pdf, "rb") as entrada:
        t0 = agora()
        p = subprocess.Popen(comando, stdin=entrada, stdout=subprocess.PIPE, stderr=erros)
    fd = p.stdout.fileno()
    try:
        fcntl.fcntl(fd, F_SETPIPE_SZ, 1 << 20)
    except OSError:
        pass
    soma = hashlib.sha256()
    leitor = LeitorPPM()
    tempos = []
    total = 0
    t = t0
    try:
        while True:
            pronto, _, _ = select.select([fd], [], [], LIMITE_S)
            if not pronto:
                raise TimeoutError("sem saída por %d s" % LIMITE_S)
            dados = os.read(fd, 1 << 20)
            t = agora()
            if not dados:
                break
            total += len(dados)
            soma.update(dados)
            for _ in range(leitor.alimentar(dados)):
                tempos.append(t)
    except Exception as e:  # noqa: BLE001 (rascunho de teste)
        r["erro"] = "%s: %s" % (type(e).__name__, e)
        p.kill()
    t_fluxo = t
    codigo = p.wait()
    t_encerrada = agora()
    erros.seek(0)
    texto_erro = erros.read()[-600:].decode("utf-8", "replace")
    r.update({
        "paginas": len(tempos),
        "dimensoes": leitor.dimensoes,
        "bytes_saida": total,
        "sha256": soma.hexdigest(),
        "ms_paginas": [ms(t0, x) for x in tempos],
        "ms_primeira_pagina": ms(t0, tempos[0]) if tempos else None,
        "ms_ultima_pagina": ms(t0, tempos[-1]) if tempos else None,
        "ms_fim_do_fluxo": ms(t0, t_fluxo),
        "ms_caixa_encerrada": ms(t0, t_encerrada),
        "codigo_de_saida": codigo,
    })
    if r["erro"] is None:
        if codigo != 0:
            r["erro"] = "código de saída %s" % codigo
        elif not tempos or not leitor.inteiro():
            r["erro"] = "fluxo incompleto"
    if r["erro"]:
        r["saida_de_erro"] = texto_erro
    r["ok"] = r["erro"] is None
    return r


def rodar_processo(cfg, pdf):
    return rodar_fluxo([cfg["pdftoppm"], "-r", str(RESOLUCAO), "-"], pdf)


def rodar_conteiner(cfg, pdf):
    comando = ["docker", "run", "--rm", "-i", "--runtime", "runc", "--network", "none", "--read-only",
               "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "caixa-pdf:1", "/bin/pdftoppm", "-r", str(RESOLUCAO), "-"]
    return rodar_fluxo(comando, pdf)


def rodar_microvm(cfg, pdf, console):
    """Uma máquina virtual leve nova por documento, sem rede: o PDF entra num disco só de
    leitura e os pontos de imagem saem em outro disco."""
    r = {"ok": False, "erro": None, "console": console}
    t0 = agora()
    pasta = tempfile.mkdtemp(prefix="caixa-", dir="/dev/shm")
    p = None
    fd = None
    try:
        with open(pdf, "rb") as f:
            conteudo = f.read()
        entrada = os.path.join(pasta, "entrada.bin")
        with open(entrada, "wb") as f:
            f.write(conteudo)
            f.write(b"\0" * ((-len(conteudo)) % 512))
        saida = os.path.join(pasta, "saida.bin")
        with open(saida, "wb") as f:
            f.truncate(TAMANHO_DA_SAIDA)
        conf = {
            "boot-source": {
                "kernel_image_path": cfg["nucleo"],
                "boot_args": "%s pdf_len=%d" % (LINHA_DO_NUCLEO[console], len(conteudo)),
            },
            "drives": [
                {"drive_id": "raiz", "path_on_host": cfg["raiz_ext4"], "is_root_device": True, "is_read_only": True},
                {"drive_id": "entrada", "path_on_host": entrada, "is_root_device": False, "is_read_only": True},
                {"drive_id": "saida", "path_on_host": saida, "is_root_device": False, "is_read_only": False},
            ],
            "machine-config": {"vcpu_count": 1, "mem_size_mib": 256},
        }
        caminho_conf = os.path.join(pasta, "conf.json")
        with open(caminho_conf, "w") as f:
            json.dump(conf, f)
        registro = open(os.path.join(pasta, "console.log"), "wb")
        p = subprocess.Popen([cfg["firecracker"], "--no-api", "--config-file", caminho_conf],
                             stdin=subprocess.DEVNULL, stdout=registro, stderr=registro)
        t_comando = agora()
        fd = os.open(saida, os.O_RDONLY)
        prazo = t0 + LIMITE_S * 1_000_000_000

        def conferir_vida():
            if p.poll() is not None:
                raise RuntimeError("o Firecracker encerrou antes da hora (código %s)" % p.returncode)
            if agora() > prazo:
                raise TimeoutError("passou de %d s" % LIMITE_S)

        while os.pread(fd, len(MARCA_INICIO), 0) != MARCA_INICIO:
            conferir_vida()
            time.sleep(0.0002)
        t_de_pe = agora()

        pos = len(MARCA_INICIO)
        tempos, dimensoes, regras = [], [], []
        situacao = None
        while True:
            cab = os.pread(fd, 64, pos)
            if cab.startswith(MARCA_FIM) and b"\n" in cab:
                t_fim = agora()
                situacao = cab[len(MARCA_FIM):cab.index(b"\n")].decode("ascii", "replace")
                break
            if cab.startswith(b"P6\n") and cab.count(b"\n") >= 3:
                corte = -1
                for _ in range(3):
                    corte = cab.index(b"\n", corte + 1)
                partes = cab[:corte + 1].split()
                largura, altura = int(partes[1]), int(partes[2])
                fim_da_pagina = pos + corte + 1 + largura * altura * 3
                while True:
                    seguinte = os.pread(fd, len(MARCA_FIM), fim_da_pagina)
                    if seguinte.startswith(b"P6\n") or seguinte == MARCA_FIM:
                        regras.append("marca_seguinte")
                        break
                    if (os.pread(fd, 1, fim_da_pagina - 1) != b"\0"
                            and os.lseek(fd, pos, os.SEEK_HOLE) >= fim_da_pagina):
                        regras.append("ultimo_byte")
                        break
                    conferir_vida()
                    time.sleep(0.0002)
                tempos.append(agora())
                dimensoes.append([largura, altura])
                pos = fim_da_pagina
                continue
            conferir_vida()
            time.sleep(0.0002)

        p.kill()
        p.wait()
        t_morta = agora()
        soma = hashlib.sha256()
        resto = pos - len(MARCA_INICIO)
        onde = len(MARCA_INICIO)
        while resto:
            pedaco = os.pread(fd, min(resto, 1 << 20), onde)
            if not pedaco:
                break
            soma.update(pedaco)
            onde += len(pedaco)
            resto -= len(pedaco)
        r.update({
            "paginas": len(tempos),
            "dimensoes": dimensoes,
            "bytes_saida": pos - len(MARCA_INICIO),
            "sha256": soma.hexdigest(),
            "ms_comando_dado": ms(t0, t_comando),
            "ms_caixa_de_pe": ms(t0, t_de_pe),
            "ms_paginas": [ms(t0, x) for x in tempos],
            "ms_primeira_pagina": ms(t0, tempos[0]) if tempos else None,
            "ms_ultima_pagina": ms(t0, tempos[-1]) if tempos else None,
            "ms_fim_do_fluxo": ms(t0, t_fim),
            "ms_caixa_encerrada": ms(t0, t_morta),
            "regra_de_pagina_pronta": regras,
            "codigo_de_saida": situacao,
        })
        if situacao != "0":
            r["erro"] = "pdftoppm dentro da caixa saiu com %s" % situacao
        elif not tempos:
            r["erro"] = "nenhuma página"
    except Exception as e:  # noqa: BLE001 (rascunho de teste)
        r["erro"] = "%s: %s" % (type(e).__name__, e)
    finally:
        if p is not None and p.poll() is None:
            p.kill()
            p.wait()
        if fd is not None:
            os.close(fd)
        if r["erro"] or console == "falante":
            try:
                with open(os.path.join(pasta, "console.log"), "rb") as f:
                    r["console_final"] = f.read()[-3000:].decode("utf-8", "replace")
            except OSError:
                pass
        shutil.rmtree(pasta, ignore_errors=True)
        r["ms_caixa_destruida"] = ms(t0, agora())
    r["ok"] = r["erro"] is None
    return r


def medir(arranjo, cfg, pdf, console):
    if arranjo == "processo":
        return rodar_processo(cfg, pdf)
    if arranjo == "conteiner":
        return rodar_conteiner(cfg, pdf)
    return rodar_microvm(cfg, pdf, console)


def saida_de(comando):
    try:
        return subprocess.run(comando, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return "erro: %s" % e


def metadado(caminho):
    return saida_de(["curl", "-sf", "-H", "Metadata-Flavor: Google",
                     "http://metadata.google.internal/computeMetadata/v1/instance/" + caminho])


def ambiente(cfg):
    modelo = ""
    try:
        with open("/proc/cpuinfo") as f:
            for linha in f:
                if linha.startswith("model name"):
                    modelo = linha.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    versao_poppler = subprocess.run([cfg["pdftoppm"], "-v"], capture_output=True, text=True).stderr.splitlines()
    return {
        "tipo_de_maquina": metadado("machine-type").split("/")[-1],
        "zona": metadado("zone").split("/")[-1],
        "processador": modelo,
        "processadores": os.cpu_count(),
        "nucleo_da_maquina": os.uname().release,
        "sistema": saida_de(["sh", "-c", ". /etc/os-release; echo $PRETTY_NAME"]),
        "docker": saida_de(["docker", "version", "--format", "{{.Server.Version}}"]),
        "firecracker": saida_de([cfg["firecracker"], "--version"]).splitlines()[:1],
        "nucleo_da_caixa": os.path.basename(cfg["nucleo"]),
        "bytes_nucleo_da_caixa": os.path.getsize(cfg["nucleo"]),
        "bytes_raiz_ext4": os.path.getsize(cfg["raiz_ext4"]),
        "bytes_imagem_de_conteiner": saida_de(["docker", "image", "inspect", "caixa-pdf:1", "--format", "{{.Size}}"]),
        "poppler": versao_poppler[:1],
        "python": sys.version.split()[0],
        "resolucao": RESOLUCAO,
        "memoria_da_microvm_mib": 256,
        "processadores_da_microvm": 1,
        "virtualizacao": "aninhada (KVM dentro de uma máquina virtual do Google)",
    }


def percentil_95(valores):
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(0.95 * len(ordenados)) - 1)]


def resumir(medidas):
    """Mediana, percentil 95 e pior caso por lote, arranjo e passada (sem o aquecimento)."""
    grupos = {}
    for m in medidas:
        if m["aquecimento"] or not m["ok"]:
            continue
        grupos.setdefault((m["lote"], m["arranjo"], m["passada"]), []).append(m)
    linhas = []
    for (lote, arranjo, passada), itens in sorted(grupos.items()):
        linha = {"lote": lote, "arranjo": arranjo, "passada": passada, "documentos": len(itens)}
        for campo in ("ms_caixa_de_pe", "ms_primeira_pagina", "ms_ultima_pagina", "ms_caixa_encerrada"):
            valores = [m[campo] for m in itens if m.get(campo) is not None]
            if valores:
                linha[campo] = {"mediana": round(statistics.median(valores), 1),
                                "p95": round(percentil_95(valores), 1),
                                "pior": round(max(valores), 1)}
        linhas.append(linha)
    return linhas


def conferir_iguais(medidas):
    """Os pontos de imagem de cada documento têm de ser idênticos em todos os arranjos e passadas."""
    por_documento = {}
    for m in medidas:
        if m["ok"]:
            por_documento.setdefault((m["lote"], m["documento"]), set()).add(m["sha256"])
    diferentes = sorted("%s/%s" % k for k, v in por_documento.items() if len(v) > 1)
    return {"documentos": len(por_documento), "com_saida_identica": len(por_documento) - len(diferentes),
            "com_saida_diferente": diferentes}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--base", default="/opt/caixa")
    a.add_argument("--lote", action="append", required=True, help="NOME=PASTA")
    a.add_argument("--passadas", type=int, default=3)
    a.add_argument("--saida", required=True)
    a.add_argument("--console", default="sem_serial", choices=sorted(LINHA_DO_NUCLEO))
    a.add_argument("--sonda", action="store_true", help="um documento por lote, tudo falado, para conferir que funciona")
    a.add_argument("--sem-microvm", action="store_true")
    arg = a.parse_args()

    cfg = {
        "pdftoppm": shutil.which("pdftoppm"),
        "firecracker": os.path.join(arg.base, "firecracker"),
        "nucleo": os.path.join(arg.base, "artefatos", "vmlinux-6.1.188"),
        "raiz_ext4": os.path.join(arg.base, "raiz.ext4"),
    }
    lotes = []
    for item in arg.lote:
        nome, pasta = item.split("=", 1)
        pdfs = sorted(x for x in os.listdir(pasta) if x.endswith(".pdf"))
        lotes.append((nome, pasta, pdfs))
    arranjos = [x for x in ARRANJOS if not (arg.sem_microvm and x == "microvm")]

    if arg.sonda:
        falhas = 0
        registro = []
        for nome, pasta, pdfs in lotes:
            pdf = os.path.join(pasta, pdfs[0])
            casos = [("processo", None), ("conteiner", None)]
            if "microvm" in arranjos:
                casos += [("microvm", "falante"), ("microvm", "quieto"), ("microvm", "sem_serial"),
                          ("microvm", "sem_serial"), ("microvm", "quieto")]
            for arranjo, console in casos:
                r = medir(arranjo, cfg, pdf, console)
                r.update({"lote": nome, "documento": pdfs[0], "arranjo": arranjo})
                registro.append(r)
                falhas += 0 if r["ok"] else 1
                print("SONDA %s %s %s%s: ok=%s páginas=%s de_pe=%s primeira=%s última=%s encerrada=%s sha=%s erro=%s" % (
                    nome, pdfs[0], arranjo, "/" + console if console else "", r["ok"], r.get("paginas"),
                    r.get("ms_caixa_de_pe"), r.get("ms_primeira_pagina"), r.get("ms_ultima_pagina"),
                    r.get("ms_caixa_encerrada"), (r.get("sha256") or "")[:12], r.get("erro")))
                if r.get("saida_de_erro"):
                    print("  saída de erro:", r["saida_de_erro"])
                if r.get("console_final") and (not r["ok"] or console == "falante"):
                    print("  ---- console da caixa (final) ----")
                    print(r["console_final"])
                    print("  ---- fim do console ----")
        with open(arg.saida, "w", encoding="utf-8") as f:
            json.dump({"ambiente": ambiente(cfg), "sonda": registro}, f, ensure_ascii=False, indent=1)
        print("SONDA: %d falha(s)" % falhas)
        return 1 if falhas else 0

    medidas = []

    def registrar(nome, doc, arranjo, passada, ordem, aquecimento, r):
        r.update({"lote": nome, "documento": doc, "arranjo": arranjo, "passada": passada,
                  "ordem_no_documento": ordem, "aquecimento": aquecimento})
        medidas.append(r)

    def gravar(parcial):
        with open(arg.saida, "w", encoding="utf-8") as f:
            json.dump({
                "teste": "partida da caixa nova por documento",
                "rascunho": True,
                "parcial": parcial,
                "inicio_utc": inicio,
                "fim_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "console_da_microvm": arg.console,
                "passadas": arg.passadas,
                "lotes": {nome: len(pdfs) for nome, _, pdfs in lotes},
                "ambiente": amb,
                "resumo": resumir(medidas),
                "pontos_de_imagem": conferir_iguais(medidas),
                "falhas": [{k: m.get(k) for k in ("lote", "documento", "arranjo", "passada", "erro")}
                           for m in medidas if not m["ok"]],
                "medidas": medidas,
            }, f, ensure_ascii=False, indent=1)

    inicio = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    amb = ambiente(cfg)
    # Aquecimento: o primeiro documento de cada lote, uma vez por arranjo, fora das contas.
    for nome, pasta, pdfs in lotes:
        for ordem, arranjo in enumerate(arranjos):
            registrar(nome, pdfs[0], arranjo, 0, ordem, True, medir(arranjo, cfg, os.path.join(pasta, pdfs[0]), arg.console))
    for passada in range(1, arg.passadas + 1):
        for nome, pasta, pdfs in lotes:
            for i, doc in enumerate(pdfs):
                giro = (i + passada) % len(arranjos)
                for ordem, arranjo in enumerate(arranjos[giro:] + arranjos[:giro]):
                    registrar(nome, doc, arranjo, passada, ordem, False,
                              medir(arranjo, cfg, os.path.join(pasta, doc), arg.console))
            print("passada %d, lote %s: feito (%d medidas até aqui)" % (passada, nome, len(medidas)), flush=True)
        gravar(parcial=passada < arg.passadas)
    gravar(parcial=False)

    for linha in resumir(medidas):
        def trio(campo):
            v = linha.get(campo)
            return "%7.1f %7.1f %7.1f" % (v["mediana"], v["p95"], v["pior"]) if v else "      -       -       -"
        print("RESUMO %-14s %-9s passada %d  n=%2d | de pé %s | 1a página %s | última %s" % (
            linha["lote"], linha["arranjo"], linha["passada"], linha["documentos"],
            trio("ms_caixa_de_pe"), trio("ms_primeira_pagina"), trio("ms_ultima_pagina")))
    print("PONTOS DE IMAGEM:", json.dumps(conferir_iguais(medidas), ensure_ascii=False))
    falhas = [m for m in medidas if not m["ok"]]
    print("FALHAS: %d" % len(falhas))
    for m in falhas[:10]:
        print("  ", m["lote"], m["documento"], m["arranjo"], m["passada"], m["erro"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
