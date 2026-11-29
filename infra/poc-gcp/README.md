# Prova de conceito no Google Cloud

Infraestrutura da prova de conceito, no projeto `sanduleak-exemplo`. Só dados sintéticos.

A regra de fundo está no cofre, na decisão D82: a prova de conceito usa a conta de faturamento de outra empresa e não pode afetar nada dela.

## Como rodar comandos

Sempre pelo envoltório, nunca pelo `gcloud` direto:

```bash
./gcloud-poc.sh compute instances list
```

Ele usa uma pasta de configuração própria (`C:/.sanduleak-poc/gcloud`), que só contém a conta de serviço `poc-operador`. Essa conta só enxerga este projeto. A configuração padrão do gcloud da máquina não é lida nem alterada. A chave fica em `C:/.sanduleak-poc/`, fora de qualquer repositório.

## Travas de gasto que existem

| Trava | Onde | Situação em 19/11/2026 |
|---|---|---|
| Cota de 4 GPUs no projeto inteiro | Cota `GPUS-ALL-REGIONS-per-project` | Aplicada |
| Orçamento só deste projeto. O combinado era R$ 8.700 contando antes dos créditos; as mensagens do Google informam R$ 8.500, e a contagem antes dos créditos está por conferir no console | Conta de faturamento, criado pelo console | Criado, ligado ao tópico `orcamento-poc` |
| Corte automático | Função `corte-orcamento`, em `us-central1` | No ar, em modo real |
| Parada de todas as máquinas às 4h | Agendador `parada-noturna` | No ar, testado |
| Prazo de vida em toda máquina com GPU | Opção `--max-run-duration` na criação | Convenção: usar sempre |

## O corte automático

O código está em `corte/`. A função recebe os avisos do orçamento e age em dois degraus:

- em 90% do orçamento, para todas as máquinas do projeto;
- em 100%, também desliga o faturamento do projeto.

A conta que roda a função (`poc-corte`) só tem papéis neste projeto.

Testes feitos em 19/11/2026: aviso falso de 50% (não fez nada), de 95% (parou uma máquina de teste de verdade) e de 100% em modo de ensaio (chegou até o ponto de desligar o faturamento, sem desligar). O desligamento real do faturamento ainda não foi testado, porque religar depende de quem administra o faturamento.

Para publicar de novo:

```bash
cd corte
../gcloud-poc.sh functions deploy corte-orcamento --gen2 --runtime=python312 \
  --region=us-central1 --source=. --entry-point=corte --trigger-topic=orcamento-poc \
  --service-account=poc-corte@sanduleak-exemplo.iam.gserviceaccount.com \
  --set-env-vars=ENSAIO=0 --max-instances=1 --memory=256Mi --timeout=120s \
  --no-allow-unauthenticated
```

## Ligar e desligar a máquina com GPU

A máquina é **descartável** e não depende de zona (decisão de 19/11/2026, depois de um dia sem placa L4 na zona onde a máquina morava). Ela nasce da imagem base `poc-base` na zona que tiver placa e é apagada no fim da sessão. Sempre com prazo de vida e sem endereço público. Tudo pelo código:

```bash
cd tofu
./ligar-maquina.sh                        # tenta as três zonas da região, uma vez cada
VOLTAS=20 ESPERA=90 ./ligar-maquina.sh    # insiste por cerca de meia hora
./desligar-maquina.sh                     # apaga a máquina e o disco, e desliga o NAT
MANTER_NAT=1 ./desligar-maquina.sh        # apaga só a máquina
```

Os dois scripts geram o plano, conferem que ele só cria (ou só apaga a máquina e o NAT) e só então aplicam. Falta de placa numa zona não é erro: o script passa para a próxima.

### Várias máquinas ao mesmo tempo

Para testar coisas independentes em paralelo, cada máquina a mais é ligada pelo `maquina.sh`, que usa o código de `tofu-maquina/`. Cada máquina tem o próprio arquivo de estado (em `C:/.sanduleak-poc/estado/maquina-NOME.tfstate`) e, se quiser, a própria fila de tarefas. Ligar ou desligar uma não encosta nas outras.

```bash
FILA=dificil ./maquina.sh ligar gpu-b       # lê tarefas/dificil/, marca em feitas/dificil/, devolve em saidas/dificil/
./maquina.sh listar
./maquina.sh desligar gpu-b
TIPO=a2-highgpu-1g ZONAS="us-central1-a us-central1-b us-central1-c us-central1-f" ./maquina.sh ligar gpu-a100
```

- Uma fila, uma máquina. Duas máquinas na mesma fila poderiam pegar a mesma tarefa.
- O padrão do `maquina.sh` é disco de 250 GB `pd-ssd`. Como a máquina é apagada no fim, o disco só custa enquanto ela existe.
- O teto continua sendo a cota de 4 placas do projeto. Com a cota cheia, o `maquina.sh` para e avisa.
- O NAT é do código principal. Máquina que só usa o que já está na imagem e no depósito não precisa dele.
- A máquina criada pelo código principal (`ligar-maquina.sh`) usa a fila geral. Os dois jeitos convivem; o `maquina.sh` é o que deve ficar.

### Rodadas em série

O `maquina/rodar-rodada-v2.sh` deixa o servidor de pé entre rodadas com a mesma configuração, em vez de subir do zero a cada uma (quase 4 minutos por rodada com os pesos originais). Ele só sobe de novo se a configuração mudar, se a rodada medir partida a frio ou com `REINICIAR=1`. Isso só é honesto com páginas novas para o servidor: a saída de cada rodada mostra a taxa de reaproveitamento que o próprio vLLM informa, e ela tem de ser 0%.

Nada de valor fica no disco da máquina. Fica tudo no depósito `sanduleak-exemplo-poc`:

| Pasta | O que guarda |
|---|---|
| `tarefas/` | Scripts que a máquina executa, um por vez |
| `feitas/` | Uma marca por tarefa já executada. Para repetir uma tarefa, apague a marca dela |
| `saidas/` | Saída de cada tarefa |
| `rodadas/` | Registro completo de cada rodada de teste |
| `codigo/`, `entrada/` | Leitor, script da rodada e laudos sintéticos do lote |
| `artefatos/` | Contêiner do vLLM e pesos dos modelos, baixados uma vez. `LEIA.txt` diz a versão de cada um |

A imagem base (`tofu/imagem.tf`) tem o sistema, o Docker, o `nvidia-container-toolkit`, o Ollama e os modelos `qwen3.5:9b` e `qwen3.5:4b`. Com a máquina parada em vez de apagada, a placa volta para o estoque do Google e o disco continua cobrando: por isso o fim da sessão é apagar.

## Infraestrutura por código

A pasta `tofu/` descreve em OpenTofu tudo o que está acima, mais quatro regras de firewall fixas da `rede-poc`, duas regras condicionais do teste do módulo de ingestão (`telas-para-caixa-8090` e `telas-para-leitura-8100`, que só existem com a variável `teste_modulo_ligado` ligada, junto com os dois segredos do teste em `segredos.tf`), a API de segredos (`secretmanager`) e um depósito só para o pacote da função (`sanduleak-exemplo-poc-fontes`). **O código foi aplicado em 19/11/2026**, adotando o que existia: 20 recursos importados, 20 criados, 6 ajustados e nenhum apagado. Depois disso o plano não mostra diferença entre o código e a nuvem. As peças do teste do módulo e a API de segredos foram escritas em 23/11/2026 e ainda não foram aplicadas.

### Como rodar

Sempre pelo envoltório. Ele usa só a chave da `poc-operador`, confere que a chave é deste projeto, apaga as variáveis de ambiente que poderiam trocar a identidade e guarda o estado fora do repositório, em `C:/.sanduleak-poc/estado/poc-gcp.tfstate`.

```bash
cd tofu
./tofu-poc.sh init
./tofu-poc.sh validate
./tofu-poc.sh plan                                   # NAT e máquina com GPU desligados (padrão)
./tofu-poc.sh plan -var-file=preparo-ligado.tfvars   # sessão de preparo: NAT e máquina ligados
./ligar-maquina.sh                                   # o jeito normal de ligar: escolhe a zona
```

- O código recusa qualquer projeto que não seja `sanduleak-exemplo`, e o plano falha se a identidade autenticada não for a `poc-operador`.
- A máquina com GPU é opcional (`maquina_gpu_ligada`) e sempre nasce com prazo de vida (10 a 480 minutos, padrão 105) e ação STOP.
- O NAT da `sub-preparo` só existe com `nat_preparo_ligado = true`, porque cobra por hora.
- A função de corte, o agendador, a conta `poc-corte` e o depósito de arquivos têm `deletion_policy = "PREVENT"`: o OpenTofu se recusa a apagá-los.
- `rede.tf`, `firewall.tf`, `maquinas.tf`, `contas.tf` e `deposito.tf` são a parte portátil; `trava-cota.tf`, `trava-corte.tf` e `trava-agendador.tf` são as travas de gasto do Google.

### Passos manuais de partida (fora do código)

Feitos no console por quem administra o faturamento, porque a `poc-operador` não tem permissão para eles:

1. criar o projeto `sanduleak-exemplo`;
2. ligar o projeto à conta de faturamento;
3. criar o orçamento (só deste projeto, contando antes dos créditos) e o tópico `orcamento-poc` ligado a ele;
4. criar a conta `poc-operador`, dona só deste projeto, e a chave dela em `C:/.sanduleak-poc/`;
5. apagar a rede `default`, que o Google cria sozinho com acesso remoto aberto para a internet (as quatro regras de firewall dela e depois a rede).

### Roteiro para trocar o manual pelo código (executado em 19/11/2026, pelo caminho de importar)

Caminho recomendado: **importar**. O arquivo `tofu/importacao.tf.exemplo` já traz os blocos de importação, conferidos com `validate`.

1. Rodar com `preparo-ligado.tfvars` se a máquina e o NAT existirem na hora; sem isso, o plano propõe apagá-los. Se não existirem, tirar os dois blocos deles do exemplo.
2. Renomear o exemplo para `importacao.tf` e rodar o `plan`. Ler o plano inteiro: ele deve mostrar importações, a criação só do que é novo (4 regras de firewall, depósito de fontes e pacote da função) e alterações pequenas no lugar. Nenhuma remoção e nenhuma recriação.
3. Alterações esperadas: a função é publicada de novo (o pacote passa a vir do depósito de fontes e some o rótulo `deployment-tool`) e a preferência de cota recebe a justificativa.
4. Aplicar, conferir que a função voltou a `ACTIVE`, repetir o aviso falso de 50% (não deve fazer nada) e apagar `importacao.tf`.

Caminho alternativo: **apagar à mão e aplicar**. Não recomendado: durante a janela o projeto fica sem corte automático e sem parada noturna, o depósito perde os arquivos, e a preferência de cota não pode ser apagada pela API (teria de ser importada de qualquer jeito).

## No fim

Guardar os resultados e apagar o projeto inteiro. A chave e as cobranças somem junto.
