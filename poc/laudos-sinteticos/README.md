# Gerador de laudos sintéticos (primeira fatia)

Gera laudos de exames laboratoriais fictícios, em PDF, a partir de uma verdade criada antes do laudo. Serve para medir modelos de IA que leem laudos em português do Brasil e extraem linhas (exame, valor, unidade, faixa de referência, data, laboratório), sem conferência manual. A dificuldade provocada de propósito: cada laboratório chama o mesmo exame de um jeito e usa unidades diferentes.

**Aviso.** Tudo é fictício: crianças, médicos, laboratórios, endereços, CNPJ (00.000.000/0000-00) e registros profissionais (UF "ZZ", que não existe). Os valores clínicos, faixas de referência, tendências por perfil, métodos e materiais são plausíveis, mas **não foram validados por médico nem por laboratório**. Não usar para nenhuma decisão clínica. Os laudos não trazem interpretação (nada de "alterado", "normal" ou comentário); a faixa de referência aparece como o laboratório imprimiria. Todo laudo traz no rodapé de cada página: "Documento fictício, gerado para teste de software".

## Como rodar

```
cd poc/laudos-sinteticos
python gerar_fichas.py --saida lote_amostra --perfis a,c --coletas 6 --semente 2026 --limpar
python gerar_laudos.py --saida lote_amostra --previas
python conferir.py --saida lote_amostra
```

Requisitos, todos já presentes na máquina de desenvolvimento (nada foi instalado): Python 3.14, Jinja2, Playwright para Python e PyMuPDF, mais o Google Chrome. O Playwright usa o Chrome do sistema (`channel="chrome"`) e não baixa navegador. Tudo roda offline; o renderizador bloqueia qualquer pedido de rede.

Opções úteis: `--perfis a,b,c,d` (uma criança por perfil), `--laboratorios quelvara,lumeral` (ordem de alternância), `--html` (guarda o HTML intermediário). A mesma semente gera exatamente os mesmos JSON; os PDFs só mudam na data de criação embutida. Os PDFs ficam fora do git pelo `.gitignore` do repositório: quem clonar regenera com os três comandos.

## Arquivos

| Arquivo | Função |
|---|---|
| `catalogo_exames.json` | 36 exames: id canônico, nome canônico, unidade canônica, unidades alternativas com fator, sinônimos, material, métodos, faixa plausível e típica para criança, referências por idade ou sexo. Também os quatro perfis e suas tendências. |
| `laboratorios/*.json` | Um arquivo por laboratório fictício: como chama cada exame, em que unidade imprime, estilo da faixa de referência, ordem das seções, prazos de liberação e qual modelo visual usa. |
| `modelos/<modelo>/` | `laudo.html.j2` (corpo) e `rodape.html.j2` (rodapé de toda página). Hoje: `tabela_classica` e `blocos_por_exame`. |
| `gerar_fichas.py` | Cria a verdade: uma ficha por criança (`fichas/`) e um arquivo de verdade por laudo (`verdade/`). |
| `gerar_laudos.py` | Transforma cada verdade em PDF (`laudos/`) e, com `--previas`, gera PNG do primeiro laudo de cada laboratório (`previas/`). |
| `conferir.py` | Prova a coerência do lote e grava `conferencia.json`. Sai com código 1 se algo falhar. |
| `nucleo/` | Código comum: catálogo e conversões, formatação brasileira, renderização. |
| `variacoes/` | Etapas de variação. `base.py` traz o contrato; `imagem.py`, `escaneado.py` e `foto_celular.py` implementam as quatro condições de imagem. As demais variações continuam só previstas. |
| `gerar_variacoes.py` | Gera os lotes difíceis a partir de um lote limpo, sem tocar nele. |
| `conferir_variacoes.py` | Confere os lotes difíceis sem depender de texto no PDF e grava `conferencia.json` em cada condição. |
| `lote_amostra/` | Lote pronto: 2 crianças (perfis a e c), 6 coletas cada, 12 PDFs e 12 verdades. |
| `lotes_dificeis/` | Os mesmos 12 laudos de `lote_amostra/` em quatro condições de imagem, uma subpasta por condição. |

## Formato da verdade (`verdade/<id>.json`)

`documento` traz paciente, laboratório, médico solicitante, datas impressas e `etapas` (vazio no laudo limpo). Cada item de `itens` traz: `exame_id` (canônico), `nome_impresso`, `valor_impresso` (texto exato, por exemplo `"5.210"` ou `"4,62"`), `valor_numerico_impresso`, `unidade_impressa`, `valor_canonico` e `unidade_canonica`, `faixa_referencia_impressa` (linhas separadas por `\n`), `data_coleta` (nula quando o laudo não imprime a data), `laboratorio`, além de material, método e liberação.

`valor_canonico` é o valor impresso convertido pela tabela do catálogo (`canônico = valor x fator + deslocamento`). Para comparar a leitura de um modelo, casar por `exame_id` e data e aceitar uma tolerância relativa pequena (por exemplo 1%), porque conversões arredondam.

## O que o `conferir.py` verifica

Verdade contra catálogo (nome é sinônimo cadastrado, unidade aceita, conversão certa) e contra a ficha (valor dentro do arredondamento da unidade impressa). No PDF, para cada item na ordem: o nome impresso e, até o nome do item seguinte, o valor, a unidade e a faixa. Em toda página: frase de documento fictício e nome do paciente. No lote: nenhum travessão ou meia-risca (inclusive no código), nenhuma palavra de interpretação, nenhum nome de rede real de laboratório, plano ou hospital, nenhum exame impresso sem verdade, nenhuma palavra fora da página ou sobreposta.

## Laboratórios fictícios

- **Laboratório Quelvara de Análises Clínicas**: tabela clássica em seções, nomes em maiúsculas ("GLICOSE - SORO", "GAMA GT"), unidades em ASCII (`uUI/mL`, `/mm3`, `ug/dL`, `UI/L`), milhar com ponto, referência só da faixa do paciente ("70 a 99 mg/dL").
- **Lumeral Medicina Diagnóstica**: um bloco por exame, hemograma e perfil lipídico em blocos agrupados, nomes descritivos ("Glicemia de jejum", "AST (TGO)"), unidades internacionais (`x10³/µL`, `pmol/L` no T4 livre, `µUI/mL` na prolactina, `µmol/L` no zinco), referência com todas as faixas por idade ou sexo, sem unidade.

Para chegar a cinco laboratórios, basta um JSON novo em `laboratorios/`; se quiser outra cara, uma pasta nova em `modelos/`. Nenhum script muda, e o `conferir.py` recusa nome ou unidade que não esteja no catálogo.

## Perfis

- **a**: antipsicótico iniciado após a primeira coleta; controle metabólico, prolactina, fígado, hemograma; tireoide e função renal em coletas alternadas.
- **b**: epilepsia; ácido valproico desde o início, carbamazepina a partir da 3ª coleta, amônia, fígado, hemograma, sódio.
- **c**: seletividade alimentar; ferritina, ferro, vitamina D, B12, folato, zinco, cálcio e hemograma, com melhora após suplementação.
- **d**: bagunçado; laboratório sorteado a cada coleta, intervalos irregulares, pedidos parciais e laudos sem data de coleta.

## Variações de imagem: lotes difíceis

Os mesmos 12 laudos de `lote_amostra/`, com o mesmo conteúdo, em quatro condições de imagem. Serve para descobrir onde a leitura quebra mudando uma coisa só entre rodadas comparadas: a imagem.

```
cd poc/laudos-sinteticos
python gerar_variacoes.py --origem lote_amostra --saida lotes_dificeis --condicoes todas --semente 2026 --previas --registro-origem ../testes/lotes/L-20261119-01.json
python conferir_variacoes.py --origem lote_amostra --saida lotes_dificeis --registro-origem ../testes/lotes/L-20261119-01.json
```

Requisitos extras, já presentes: OpenCV, numpy e Pillow. `--condicoes` aceita lista (`escaneado_forte,foto_forte`); `--limpar` refaz uma condição já gerada. Sem `--registro-origem` a origem não é comparada com o lote registrado, mas os SHA-256 da origem continuam conferidos antes e depois. As quatro condições levam cerca de 2 minutos.

Cada condição vira `lotes_dificeis/<condição>/` no formato de `lote_amostra/` (`laudos/`, `verdade/`, `fichas/`, `lote.json`, `previas/`):

- **PDF só de imagem**: uma imagem JPEG por página, mesmo número de páginas e mesmo nome de arquivo da origem, sem camada de texto e sem fontes.
- **Verdade**: a da origem, item por item. Muda `documento.etapas`, que recebe a etapa com todos os parâmetros usados naquele documento (por documento e por página), a semente e o SHA-256 do PDF de origem; e `documento.origem`, que o contrato de `variacoes/base.py` marca como `"variacao"`.
- **Determinismo**: a semente de cada documento é `"<semente>:<documento>:<condição>"`. A mesma semente e o mesmo PDF de origem dão os mesmos parâmetros e, na mesma máquina, os mesmos bytes de PDF. O ruído de cada pixel, a textura da mesa, a forma irregular das manchas e a posição dos pontos de sujeira vêm de `semente_ruido`, que fica anotada.
- **Embrulho da foto**: a foto vira PDF porque o leitor (`poc/testes/maquina/ler_laudos.py`) só aceita PDF e rasteriza com pdftoppm. A página tem a proporção da foto (3:4) e a altura da A4. Lida a 150 dpi, cada página de foto dá cerca de 1317 x 1756 px; a do escaneado, 1242 x 1756 px. Por isso a foto leve (2000 a 2400 px) chega ao modelo reduzida pelo leitor, e a diferença de resolução entre foto leve e forte é menor no que o modelo vê do que nos arquivos.
- **Origem intocada**: `lote_amostra/` só é lido. O comando recusa saída igual à origem, dentro dela ou acima dela, e falha se algum SHA-256 da origem mudar durante a geração.

| Condição | O que simula | Faixas sorteadas |
|---|---|---|
| `escaneado_leve` | escâner bom | 300 dpi, tons de cinza; inclinação de 0,2 a 1,0 grau (sinal sorteado); deslocamento até 1,5 mm; desfoque 0,35 a 0,6 px; branco do papel 0,93 a 0,97 e preto da tinta 0,05 a 0,12; luz desigual até 3%; ruído 1,5 a 3 (escala de 255); JPEG 80 a 90 |
| `escaneado_forte` | escâner ruim ou cópia de cópia | 150 dpi, tons de cinza; tom sorteado entre baixo contraste (branco 0,78 a 0,86, preto 0,30 a 0,40) e quase preto e branco (limiar 0,52 a 0,64, largura 0,10 a 0,16, binarizado antes de reduzir); inclinação de 1 a 3 graus; deslocamento até 3 mm; redução de 96% a 100%; desfoque 0,45 a 0,75 px; luz desigual 4% a 10%; ruído 5 a 9; JPEG 30 a 45; 0 a 2 riscos verticais por documento (escurecem 10% a 20%); 0 a 2 manchas por página (raio 12 a 35 mm, escurecem 5% a 12%), sempre ao menos uma mancha ou um risco; 15 a 45 pontos de sujeira por página, só a mais de 3 mm do texto |
| `foto_leve` | foto de celular boa | lado maior 2000 a 2400 px; folha ocupando 84% a 90% da altura; rotação 0,5 a 2,5 graus; trapézio vertical 2% a 5%, horizontal até 2%; mesa sorteada entre quatro; exposição 0,96 a 1,03; gradiente de luz 4% a 10%; vinheta 4% a 10%; luz quase neutra; desfoque 0,35 a 0,65 px; ruído 1,5 a 3; JPEG 85 a 92 |
| `foto_forte` | foto de celular ruim | lado maior 1700 a 1900 px; folha ocupando 78% a 85% da altura; rotação 4 a 9 graus; trapézio vertical 8% a 15%, horizontal 2% a 6%; exposição 0,88 a 0,98; gradiente de luz 15% a 28%; vinheta 10% a 20%; luz amarelada (ganho do verde 0,90 a 0,94, do azul 0,68 a 0,78); faixa de sombra atravessando a folha (largura de 18% a 35% da altura da folha, luz multiplicada por 0,55 a 0,70); desfoque 0,45 a 0,65 px; ruído 3 a 5; JPEG 68 a 80 |

As faixas completas ficam em `variacoes/escaneado.py` e `variacoes/foto_celular.py` e são copiadas para o `lote.json` de cada condição. O desfoque é medido em pixels da imagem; como a foto forte tem menos pixels, o mesmo valor borra mais o papel. Em todas as condições nada sai da imagem: se algum conteúdo ficaria a menos de 2 mm da borda (escaneado) ou a folha a menos de 1,5% da borda da foto, a escala diminui até caber.

**Calibração de legibilidade.** "Forte" quer dizer difícil, mas legível para uma pessoa atenta. As faixas foram calibradas olhando recortes na resolução que o leitor entrega (150 dpi), com todos os parâmetros presos ao mesmo tempo na ponta mais difícil. Dois recuos saíram dessa calibração: na foto forte, resolução e desfoque (com desfoque até 1,2 px, os sobrescritos de `x10³/µL` e `x10⁶/µL` viravam a mesma mancha); no escaneado forte, a binarização passou a acontecer antes de reduzir para 150 dpi (depois de reduzir, ela apagava vírgulas decimais e dois-pontos das referências). No pior caso combinado da foto forte, os sobrescritos ficam no limite do legível.

**Conferência.** `conferir_variacoes.py` confere: mesmos arquivos da origem; PDF abre, tem o mesmo número de páginas, uma imagem JPEG por página cobrindo a página, nenhuma fonte e nenhum texto; verdade igual à da origem fora de `documento.etapas` (só `documento.origem` pode diferir); SHA-256 de origem anotado igual ao do arquivo; todas as palavras da página de origem, inclusive a frase de documento fictício, caem dentro da imagem pela geometria anotada; fichas iguais às da origem; prévias presentes; nenhum travessão nos JSON. Com `--comparar-com OUTRA_PASTA`, compara parâmetros e bytes com outra geração da mesma semente. Não confere legibilidade: isso exige olhar as prévias. O `conferir.py` não serve para estes lotes, porque lê a camada de texto do PDF: nele passam as verificações de catálogo, de verdade contra ficha e de travessão, e falham todas as verificações feitas no PDF.

## Variações ainda previstas, não construídas

Letra de mão, unidade diferente, vírgula e ponto trocados, data em outro formato, laudo duplicado e laudo de outra pessoa no meio. Cada uma entra como etapa separada que recebe o documento (arquivo e verdade) e devolve documentos novos com a verdade ajustada e a etapa anotada em `documento.etapas`. Contrato em `variacoes/base.py`.

## O que não foi validado

- Faixas de referência, faixas plausíveis, tendências, métodos, materiais e prazos de liberação: escolhas plausíveis, sem revisão médica ou laboratorial.
- Fatores de conversão: valores usuais da literatura, sem conferência por especialista.
- Nomes dos laboratórios: palavras inventadas, conferidas contra uma lista de redes conhecidas do Brasil, sem busca na internet.
- Os PDFs de `lote_amostra/` saem limpos, como gerados por sistema. Os lotes difíceis simulam escâner e foto por processamento de imagem; a simulação não foi comparada com escaneamentos ou fotos reais de laudos.
- A legibilidade dos lotes difíceis foi julgada por inspeção visual de recortes, sem teste com pessoas.
- O leitor da máquina com GPU rasteriza com pdftoppm, que não existe na máquina de desenvolvimento; os PDFs só de imagem foram abertos e rasterizados com PyMuPDF.
