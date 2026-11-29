# Nomes de exame nunca vistos

## Para que serve

Conjunto de teste para medir, com honestidade, se o catálogo de exames reconhece nomes que nunca viu. Cada linha de `nomes.json` traz um nome de exame do jeito que um laboratório brasileiro poderia imprimir no laudo e a resposta esperada:

- o id de um dos 36 exames do catálogo;
- `FORA`: exame real que não está no catálogo e deve ser recusado, não encaixado à força;
- `AMBIGUO`: o nome sozinho não permite decidir. O campo `candidatos` lista os ids possíveis; o valor `FORA` dentro de `candidatos` quer dizer "ou algum exame que não está no catálogo".

Campos: `nome_impresso`, `resposta`, `candidatos` (só em `AMBIGUO`), `estilo` e `comentario`.

## Como foi feito

Às cegas. Quem escreveu recebeu apenas a lista dos 36 exames (id, conceito, unidade e material) e **não abriu** `catalogo_exames.json`, nada de `poc/laudos-sinteticos/` nem `poc/testes/juntar_nomes.py`. Os nomes saíram do conhecimento geral sobre como laudos brasileiros são escritos. Por isso alguns nomes podem coincidir com sinônimos que o catálogo já tem; isso é esperado e não foi evitado nem buscado.

Regras seguidas: nenhum nome de laboratório, rede, hospital ou plano de saúde real; nenhum nome repetido depois de tirar maiúsculas, acentos e pontuação; nos erros de digitação ou de leitura, o nome continua reconhecível por uma pessoa. A conferência (JSON válido, campos, ids, duplicatas, contagens) foi feita por script.

## Contagens

| Grupo | Itens |
|---|---|
| Um dos 36 exames | 294 (de 7 a 9 por exame) |
| FORA | 45 |
| AMBIGUO | 25 |
| **Total** | **364** |

| Estilo | Dos 36 | FORA | AMBIGUO |
|---|---|---|---|
| nome_completo | 43 | 33 | 16 |
| com_metodo | 36 | 1 | 0 |
| em_ingles_ou_misto | 36 | 0 | 0 |
| erro_de_digitacao_ou_de_leitura | 36 | 0 | 0 |
| sigla | 27 | 4 | 4 |
| com_material | 26 | 5 | 0 |
| nome_antigo_ou_popular | 26 | 0 | 2 |
| abreviado_truncado | 24 | 0 | 2 |
| dentro_de_painel | 19 | 2 | 1 |
| maiusculas_sem_acento | 16 | 0 | 0 |
| ordem_invertida | 5 | 0 | 0 |

Há um erro de digitação ou de leitura para cada um dos 36 exames. Nos itens `dentro_de_painel`, o nome aparece como a linha do painel sai quando o cabeçalho vem junto (por exemplo "Leucograma - neutrófilos" ou "Fração HDL").

## Limites honestos

- Foi escrito por um modelo de IA a partir de conhecimento geral. **Não saiu de laudos reais** e não há garantia de que cada forma exista exatamente assim em algum laboratório.
- Precisa de revisão por alguém de laboratório, principalmente nos casos de fronteira: glicose sem a palavra jejum, "Colesterol" sozinho, "Cálcio" e "Calcemia", "Vitamina D" sozinha, "Folato" sozinho, ácido valproico livre (marcado como `FORA`), nitrogênio ureico (marcado como `AMBIGUO`) e "Segmentados" (marcado como `AMBIGUO`).
- Em `AMBIGUO`, 12 dos 25 itens são títulos de painel ou de grupo ("Lipidograma", "Hemograma completo", "Hepatograma", "Transaminases" e parecidos). Os outros 13 são nomes de linha que, sozinhos, não decidem; dois deles ("TGO/TGP" e "Na/K") são linhas com dois exames juntos.
- A distribuição de estilos não reflete a frequência real nos laudos; ela foi escolhida para cobrir variações, não para imitar proporções.
- Os 36 exames têm entre 7 e 9 nomes cada; o número é pequeno para estimar acerto por exame, serve melhor para acerto geral e por estilo.
