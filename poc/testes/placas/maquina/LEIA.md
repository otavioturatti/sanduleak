# Roteiros da máquina alugada (duas RTX 5090)

Rodam como root dentro do contêiner `vllm/vllm-openai:v0.34.0`, com o ponto de entrada trocado por `bash`, numa máquina do RunPod acessada por SSH. Seguem o plano `sessao/testes-placas/plano-5090-enxuto.md`, passos 1 a 6. Não usam gcloud, Docker nem nada do Google.

| Roteiro | O que faz |
|---|---|
| `comum.sh` | caminhos, modelo e revisão; lido pelos outros |
| `preparar.sh [placas]` | confere driver (580 ou mais), número de placas, ausência de PDF, SHA-256 dos PNG; baixa os pesos sem token; grava o retrato da máquina em `/dados/saida/maquina/` |
| `subir-vllm.sh <placa> <porta> [prioridade]` | sobe um vLLM preso a uma placa e mede o tempo até `/health` |
| `descer-vllm.sh <porta>` | derruba só aquele servidor |
| `telemetria.sh iniciar\|parar` | placas a cada 500 ms, processador a cada 1 s |
| `rodar.sh [--desde N] [--uma-placa]` | passos 1 a 6 em ordem, depois desce os servidores e empacota |
| `empacotar.sh [nome]` | `/dados/saida` num `.tar.gz` com a lista de SHA-256 |

## 1. O que subir para a máquina

| Destino | Arquivos |
|---|---|
| `/dados/codigo/` | `ler_laudos_v4.py`, `carga.py` e todos os `.sh` desta pasta (inclusive `comum.sh`) |
| `/dados/pacote/` | só os PNG e o `manifesto.json` (conjuntos `d10`, `ponte`, `denso`, `pasta150`) |

```bash
ssh -p <porta> root@<ip> 'mkdir -p /dados/codigo /dados/pacote'
scp -P <porta> <leitor>/ler_laudos_v4.py <carga>/carga.py poc/testes/placas/maquina/*.sh root@<ip>:/dados/codigo/
scp -P <porta> -r <pasta-do-pacote>/* root@<ip>:/dados/pacote/
```

Nada de PDF, chave ou token. Se houver qualquer `.pdf` em `/dados`, o `preparar.sh` para tudo.

## 2. Ordem de execução

Tudo de uma vez, solto do SSH (se a conexão cair, a rodada continua):

```bash
setsid nohup bash /dados/codigo/rodar.sh < /dev/null > /dev/null 2>&1 &
tail -f /dados/saida/rodar.log
```

- Máquina com uma placa: `rodar.sh --uma-placa` (não sobe a 8001, pula o passo 5).
- Recomeçar de um passo: `rodar.sh --desde 4`. Os servidores que faltarem sobem sozinhos.
- Identificadores: padrão `R-<data UTC>-5090-m1`, `-ponte`, `-denso`, `-capacidade`, `-separada`, `-controle`, `-prioridade`. A data é a de UTC: depois das 21 h de Brasília já é o dia seguinte. Melhor dar o prefixo: `PREFIXO=R-20261124-5090 bash rodar.sh`, ou cada um com `RODADA_M1=...` etc.
- Ritmo dos passos 5 e 6: vem da `CAPACIDADE` do passo 4 (`/dados/saida/capacidade.txt`). Para forçar: `RITMO=4 bash rodar.sh --desde 5`.

Por partes, se preferir acompanhar cada uma:

```bash
cd /dados/codigo
bash preparar.sh 2
bash subir-vllm.sh 0 8000 && bash subir-vllm.sh 1 8001
bash telemetria.sh iniciar
# ... leitor e carga à mão ...
bash telemetria.sh parar
bash descer-vllm.sh 8000; bash descer-vllm.sh 8001
bash empacotar.sh
```

Onde olhar durante a rodada: `/dados/saida/passos.csv` (início, fim, falha de cada item), `/dados/saida/reaproveitamento.csv` (tem de ser zero), `/dados/saida/resumo-carga.csv` (`VALIDA` e `RESULTADO` de cada rodada de carga; `VALIDA=nao` é rodada inválida, mesmo com `RESULTADO=passa`), `/dados/saida/vllm-8000.log`.

Os servidores sobem com o cache do processador multimodal ligado, o padrão. A opção `--mm-processor-cache-gb 0` foi tentada em 24/11/2026 e o servidor não subiu: o front-end em Rust (`VLLM_USE_RUST_FRONTEND=1`, o mesmo da L4) ainda não aceita esse argumento. Ficou o front-end igual ao da L4. Nas repetições a mesma imagem volta e o preparo dela pode ser pulado, o que não acontecia na L4 (servidor subindo do zero a cada rodada); o efeito estimado é pequeno, e a rodada de aquecimento serve de comparação. O cache do codificador de imagem também não tem opção documentada para desligar na 0.34.0.

## 3. O que trazer de volta

Dois arquivos em `/dados`: `<PREFIXO>-<hora>.tar.gz` e `<PREFIXO>-<hora>.tar.gz.sha256`. Vão para `poc/testes/rodadas/`.

```bash
scp -P <porta> 'root@<ip>:/dados/R-*-5090-*.tar.gz*' poc/testes/rodadas/
cd poc/testes/rodadas
sha256sum -c <nome>.tar.gz.sha256
mkdir <nome> && tar -xzf <nome>.tar.gz -C <nome> && (cd <nome>/saida && sha256sum -c SHA256SUMS)
```

Só depois das duas conferências baterem, apagar a máquina (passo 7).

Dentro do pacote: `passos.csv`, `rodar.log`, `maquina/` (driver, `pip freeze`, `nvidia-smi -q`, processador, `/dev/shm`, potência, SHA-256 dos pesos, conferência do pacote), `vllm-8000.log` e `vllm-8001.log` (o anterior à subida com prioridade fica com a hora no nome), `subidas.csv`, `telemetria/`, `metricas/` (com `nomes-cache-<porta>.txt`), `reaproveitamento.csv`, `resumo-carga.csv`, `capacidade.txt`, `passos/` (registro de cada item, inclusive as sondas de prioridade) e `rodadas/<identificador>/`.
