# Arquivos da marca Sanduleak

Versão 0.2, de 21/11/2026. Constelação "arco", rabiola "original" e favicon "inteiro", escolhido na rodada 4.

Tudo aqui é gerado pelo código em `identidade/gerador`. Não edite à mão: mude o gerador e rode de novo. As regras de uso estão em `identidade/manual-de-marca.html`.

Todos os SVG são vetor em contorno: um caminho só, sem traço e sem fonte. Abrem igual em qualquer programa.

## Por onde começar

| Preciso de | Use |
|---|---|
| A marca num documento ou slide | `svg/sanduleak-horizontal-escuro.svg` (ou o PNG de mesmo nome em `png/`) |
| A marca sobre fundo escuro | os arquivos com `-branco` no nome |
| Escrever um título com a letra da marca | instale `fonte/SanduleakRedonda-Regular.ttf` |
| Um documento HTML já com a cara da marca | copie `modelos/documento.html` |
| Capa de apresentação | `apresentacao/slide-capa-escuro.png` |
| Foto de perfil | `social/avatar-escuro.png` |

## svg e png

| Arquivo | O que é |
|---|---|
| `sanduleak-horizontal` | Assinatura principal: símbolo ao lado da palavra |
| `sanduleak-vertical` | Símbolo em cima da palavra |
| `sanduleak-simbolo` | Só a constelação com a pipa |
| `sanduleak-palavra` | Só a palavra |
| `sanduleak-reduzido` | Símbolo reduzido, o do favicon, para tamanhos pequenos |

Cada SVG existe em cinco arquivos: sem sufixo (usa `currentColor`, a cor do texto em volta), `-escuro` (#0E2F33), `-petroleo` (#17877A), `-branco` e `-preto`. Os PNG têm as mesmas versões e cores, com fundo transparente; o número no fim do nome é a largura em pixels.

## fonte

A letra Redonda completa, com o nome de família "Sanduleak Redonda": maiúsculas, minúsculas, números, acentos do português e sinais.

| Arquivo | Para quê |
|---|---|
| `SanduleakRedonda-Regular.ttf` | Instalar no computador (Word, PowerPoint, Canva, Figma). No Windows: botão direito, Instalar |
| `SanduleakRedonda-Regular.otf` | A mesma fonte, para programas que preferem OTF |
| `SanduleakRedonda-Regular.woff2` | Para a web |
| `redonda.css` | A regra `@font-face` para usar com o arquivo .woff2 ao lado |
| `redonda-embutida.css` | A fonte dentro do próprio CSS, para HTML que precisa abrir sem internet |

A Redonda é para títulos e destaques. Texto corrido continua em Inter. A fonte não tem travessão, de propósito.

## elementos

A estrela, a constelação e a pipa soltas, para usar como elemento gráfico: `sanduleak-estrela`, `sanduleak-constelacao` e `sanduleak-pipa`, nas mesmas cinco cores, mais PNG de 512 px em escuro e branco.

## icones

| Arquivo | Para quê |
|---|---|
| `favicon.ico`, `favicon.svg`, `favicon-16.png`, `favicon-32.png`, `favicon-48.png` | Aba do navegador |
| `apple-touch-icon.png` | Tela inicial do iPhone (180 px) |
| `icone-app-192.png`, `icone-app-512.png`, `icone-app-1024.png` | Ícone do aplicativo, em Petróleo escuro |
| `icone-app-petroleo-1024.png` | Ícone do aplicativo, em Petróleo |
| `icone-maskable-512.png` | Ícone adaptável do Android |
| `icone-app-*.svg`, `icone-maskable.svg` | Os mesmos ícones em vetor |
| `og-imagem.png` | Imagem de compartilhamento, 1200 por 630 |
| `site.webmanifest` | Manifesto da aplicação web |

## social

Cada peça em SVG e PNG.

| Arquivo | Tamanho | Para quê |
|---|---|---|
| `avatar-escuro`, `avatar-petroleo`, `avatar-claro` | 1080 por 1080 | Foto de perfil. O símbolo cabe no recorte redondo |
| `post-quadrado-escuro`, `post-quadrado-claro` | 1080 por 1080 | Publicação quadrada só com a marca |
| `story-escuro` | 1080 por 1920 | Tela cheia de celular |
| `capa-linkedin-escuro`, `capa-linkedin-claro` | 1584 por 396 | Capa do LinkedIn |
| `capa-youtube-escuro` | 2560 por 1440 | Capa do canal no YouTube |
| `miniatura-de-video-escuro` | 1280 por 720 | Miniatura do vídeo |

## apresentacao

Em 1920 por 1080, SVG e PNG: `slide-capa-escuro`, `slide-capa-claro`, `slide-secao-petroleo`, `slide-fundo-claro` e `slide-fundo-escuro` (os fundos têm só o símbolo pequeno no canto, para escrever por cima).

## padrao

Padrão de estrelas em três tons (`claro`, `suave`, `escuro`). O SVG é um ladrilho de 240 por 240 que se repete sem emenda; o PNG mostra 4 por 4 ladrilhos em 960 px.

## papelaria

`timbrado-a4` (SVG e PNG em 2480 por 3508, que é A4 em 300 pontos por polegada) e `assinatura-de-email-360.png` e `-720.png`.

## modelos

`documento.html`: modelo de documento de leitura com a marca, a letra Redonda nos títulos e as cores. Tudo embutido, abre sem internet.

## tokens

`cores.css` e `cores.json` (as cores, com os contrastes calculados) e `tipografia.css`.
