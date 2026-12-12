# Cómo probar la demostración de Sanduleak

Guion para personas y para agentes automáticos con navegador. Todos los datos son ficticios.
Cada paso de abajo se hizo de verdad en un Chrome sin ventana, con dos pestañas: una en la página del acceso y otra en la app.
La interfaz está en portugués. Los textos de botones, enlaces y campos van entre comillas, tal como aparecen en la pantalla.

## Entrar sin registro (el camino más corto)

Cada dirección de abajo crea un acceso de demostración y abre la aplicación ya dentro de la cuenta, sin enlace, sin código y sin contraseña:

- Madre: `https://demo.sanduleak.org/demo/entrar/mae`
- Profesional de salud: `https://demo.sanduleak.org/demo/entrar/profissional`
- Escuela: `https://demo.sanduleak.org/demo/entrar/escola`

1. Abra una de las direcciones y espere hasta 30 segundos. La respuesta es una redirección a `https://demo.sanduleak.org/` ya con la sesión; la aplicación lleva sola hasta el niño.
2. Funcionó cuando el título de la pestaña es "Aurora: Linha do tempo | Sanduleak" (madre y profesional) o "Página da escola | Sanduleak" (escuela). La parte superior de la pantalla muestra el nombre de la cuenta, por ejemplo "Profissional da demonstração" o "Escola da demonstração".
3. Siga con la Parte 3 (madre), la Parte 4 (profesional) o la Parte 5 (escuela), desde el paso 1 de cada una.

Para agentes automáticos: es una petición GET que responde 303 con la cookie de la sesión. Siga la redirección guardando cookies y con JavaScript activado. Sin JavaScript, confirme la entrada con un GET a `https://demo.sanduleak.org/api/v1/me` enviando la cookie de la sesión: la respuesta 200 trae `tipoDeConta` y `nome`. Abra cada dirección una sola vez: cada apertura gasta un acceso, y hay un límite por hora para cada dirección de internet. Entrar con otro papel reemplaza la sesión de ese navegador; para dos papeles a la vez, use perfiles o contextos separados. Los informes de ejemplo para el envío están en `https://demo.sanduleak.org/demo/`. Si la página dice que no hay acceso disponible, espere un minuto y ábrala de nuevo.

La guía para personas, con las preguntas de opinión, está en `https://demo.sanduleak.org/demo/guia/`. El camino con enlace y código, descrito a continuación, sigue funcionando y muestra la entrada como es en el producto.

## Resumen en seis líneas

1. Abra `https://demo.sanduleak.org/demo/` y haga clic en "Começar".
2. Guarde la dirección de la página que se abre (`https://demo.sanduleak.org/demo/a/<token>`). Muestra tres cuentas ("Mãe" = madre, "Profissional" = profesional de salud, "Escola" = escuela), cada una con "E-mail" y "Celular" (número de móvil).
3. Abra `https://demo.sanduleak.org/` en otra pestaña, complete "E-mail" y "Celular, com DDD" con los datos de una cuenta y haga clic en "Pedir o link".
4. Vuelva a la página del acceso, tome la dirección del enlace "Abrir o link que chegou" y abra esa dirección en la pestaña de la app. Haga clic en "Entrar".
5. Si la app pide "Código", tome los 6 dígitos del aviso "SMS para ..." en la página del acceso, escríbalos y haga clic en "Entrar".
6. Usted está dentro cuando la dirección pasa a ser `https://demo.sanduleak.org/c/<id del niño>`.

## Reglas para agentes automáticos (léalas antes)

- **Pida un solo acceso.** Hay un límite de accesos por hora para cada dirección IP. Si aparece "Muitos acessos pedidos daqui", use el acceso que ya tiene.
- **No hay contraseña.** La entrada tiene tres etapas: pedir el enlace, abrir el enlace y hacer clic en "Entrar", escribir el código de 6 dígitos.
- **Use dos pestañas en el mismo navegador**: pestaña A en la página del acceso, pestaña B en la app. La sesión queda en el navegador que hace clic en "Entrar".
- **No espere a que la página del acceso se actualice sola.** Busca los avisos cada 5 segundos, pero en una pestaña en segundo plano el navegador retrasa ese reloj (medido: 21 segundos para un enlace, y un código que no apareció en 30 segundos). Solución que funciona: recargue la página del acceso, o lea `GET https://demo.sanduleak.org/demo/a/<token>/codigos`, que responde en JSON al instante (medido: menos de 2 segundos después del pedido).
- **Tome el aviso de la cuenta correcta.** La lista de avisos conserva los antiguos, con el más nuevo primero. El enlace correcto está en el aviso "E-mail para <e-mail de la cuenta>". El código correcto está en el aviso "SMS para <móvil de la cuenta>". No tome "el primer código de la página" sin comprobar el número: un código de otra cuenta gasta uno de los 5 intentos y muestra "Este código não confere ou já venceu."
- **Los enlaces de la página del acceso se abren en una pestaña nueva** (`target="_blank"`). En vez de hacer clic, lea el `href` y navegue hasta él en la pestaña correcta.
- **Los campos de la app no tienen `name`, y el `id` cambia en cada carga.** Use la etiqueta o estos selectores: `input[type=email]`, `input[type=tel]`, `input[autocomplete="one-time-code"]`, `input[type=file]`.
- **La app es una sola página, con rutas en el navegador.** Después de cada clic, espere el texto o el título indicado, no una carga de página.
- **Envío de archivo:** los botones visibles abren la ventana de archivos del sistema. Un agente debe colocar el archivo directamente en `input[type=file]` (campo oculto).

Formato del JSON de avisos (`/demo/a/<token>/codigos`):

```
{"mensagens": [{"canal": "sms" o "email", "contato": "<móvil o e-mail>", "quando": <segundos>, "link": "<dirección o vacío>", "codigo": "<6 dígitos o vacío>"}]}
```

El orden va del más nuevo al más antiguo.

## Parte 1: obtener el acceso

1. Abra `https://demo.sanduleak.org/demo/`. Título de la pestaña: "Demonstração do Sanduleak". Título en la pantalla: "Experimente o Sanduleak".
2. Haga clic en el botón "Começar" (el único `button[type=submit]` de la página).
3. Espere hasta 5 segundos (medido: menos de 1). Salió bien cuando la dirección es `https://demo.sanduleak.org/demo/a/<token>` (token de 32 caracteres), el título de la pestaña es "Seu acesso à demonstração" y el título en la pantalla es "Seu acesso".
4. Guarde esa dirección. Es su acceso.
5. Lea las tres cuentas, en los bloques "Mãe", "Profissional" y "Escola" (`section.contas article`). En cada bloque, "E-mail" y "Celular" están dentro de `<code>`. Copie el móvil tal como está, con `+55` delante.
6. En la misma página están los "Laudos para enviar" (cuatro enlaces a PDF, de `crianca01_laudo03.pdf` a `crianca01_laudo06.pdf`) y la sección "Link de entrada e códigos" (`#avisos`), que empieza con "Nenhum aviso ainda."

Si en vez de eso aparece "Estamos preparando novos acessos", espere cerca de un minuto y haga clic en "Tentar de novo" (este caso no ocurrió en la prueba; está en el código del panel).

## Parte 2: entrar en la app (igual para los tres papeles)

1. Abra `https://demo.sanduleak.org/` en la pestaña B. Es el destino del enlace "Abrir o app". La app lleva a `https://demo.sanduleak.org/entrar`.
2. Espere a que aparezca el campo "E-mail". En la primera carga la pantalla muestra "Abrindo" y "Buscando suas crianças" durante hasta 5 segundos; espere hasta 10. Salió bien cuando el título de la pestaña es "Entrar | Sanduleak" y la pantalla muestra "Entrar no Sanduleak".
3. En el campo "E-mail" (`input[type=email]`), escriba el e-mail de la cuenta.
4. En el campo "Celular, com DDD" (`input[type=tel]`), escriba el móvil de la cuenta.
5. Haga clic en "Pedir o link". En 1 a 2 segundos el título de la pestaña pasa a ser "Link pedido | Sanduleak" y la pantalla muestra "Abra o link no seu e-mail". La dirección sigue siendo `/entrar`.
6. En la pestaña A, recargue la página del acceso. En la sección "Link de entrada e códigos", busque el aviso "E-mail para <e-mail de la cuenta>, às HH:MM:SS". Dentro de él está el enlace "Abrir o link que chegou". Lea el `href`: tiene la forma `https://demo.sanduleak.org/entrar#t=<token>`.
7. En la pestaña B, navegue hasta esa dirección. La dirección pasa a ser `/entrar/link`, el título de la pestaña pasa a ser "Abrir o link de entrada | Sanduleak" y la pantalla muestra "Entrar neste computador".
8. Haga clic en el botón "Entrar".
9. Si la pantalla muestra "Digite o código do SMS" (título de la pestaña "Código do SMS | Sanduleak"), el navegador es nuevo para esa cuenta. En la pestaña A, recargue la página del acceso y busque el aviso "SMS para <móvil de la cuenta>, às HH:MM:SS". Los 6 dígitos están justo debajo (`.aviso .codigo`).
10. En la pestaña B, escriba los 6 dígitos en el campo "Código" (`input[autocomplete="one-time-code"]`, texto de ejemplo "000000") y haga clic en "Entrar" (`button[type=submit]`).
11. Espere hasta 15 segundos (medido: de 1 a 6). La pantalla pasa por "Abrindo". Salió bien cuando la dirección ya no empieza con `/entrar`.

Plazos: el enlace vale 15 minutos y sirve una vez. El código vence junto con el enlace y acepta 5 intentos. Si algo vence, haga clic en "Pedir outro link" y repita desde el paso 3.

Para cambiar de cuenta en el mismo navegador: haga clic en el enlace "Sair" (arriba), espere la pantalla "Sair neste computador?" (dirección `/sair`) y haga clic en el botón "Sair". En hasta 5 segundos la app vuelve a `/entrar`. Después repita la Parte 2 con la otra cuenta. Cada cuenta pide el código en la primera entrada.

## Parte 3: madre ("Mãe")

Entre con el e-mail y el móvil del bloque "Mãe".

1. **Línea de tiempo.** Después de la entrada, la dirección es `https://demo.sanduleak.org/c/<id del niño>` y el título de la pestaña es "Aurora: Linha do tempo | Sanduleak". La pantalla muestra el nombre "Aurora Fontarel Ourivel", "Linha do tempo", "2 registros, do último que entrou ao primeiro", dos ítems "Laudo de exames, ..." con la marca "Conferido" y la tarjeta "Sobre a criança".
2. **Exámenes.** Haga clic en el enlace "Exames" (arriba). Dirección: `/c/<id del niño>/exames`. Título de la pestaña: "Aurora: Exames | Sanduleak". Espere hasta 5 segundos. Salió bien cuando aparece "Exames com mais de um valor" y la lista (en la prueba, "14 exames", cada uno con "2 valores", y además "Com um valor só").
3. **Gráfico.** Haga clic en el nombre de un examen, por ejemplo "Colesterol HDL" (dirección `/c/<id del niño>/exames/colesterol_hdl`). La pantalla muestra "Buscando o gráfico" durante 2 a 5 segundos; espere hasta 10. Salió bien cuando aparecen "Referência impressa em cada laudo", el gráfico y "Os 2 valores, em tabela". Para volver: "Voltar para todos os exames".
4. **Descargar un informe de ejemplo.** En la página del acceso, sección "Laudos para enviar", descargue uno de los PDF, por ejemplo `https://demo.sanduleak.org/demo/laudos/crianca01_laudo03.pdf` (cerca de 40 KB). Envíe solo esos informes: según el código de la demostración, cualquier otro PDF es rechazado (esto no se probó).
5. **Abrir el envío.** Haga clic en "Linha do tempo" y después en "Enviar documento". Dirección: `/c/<id del niño>/enviar`. Título de la pestaña: "Aurora: Enviar documento | Sanduleak". La pantalla muestra "Escolha o documento em PDF" y los botones "Escolher PDF" y "Solte o PDF aqui ou clique para escolher no computador".
6. **Elegir el archivo.** Persona: haga clic en "Escolher PDF" y elija el informe descargado. Agente: coloque el archivo en `input[type=file]` (acepta `application/pdf,.pdf`). Salió bien cuando aparecen "Confira antes de enviar", el nombre del archivo y "PDF, 1 página, 40 KB".
7. **Enviar.** Haga clic en el botón "Enviar". Espere sin volver a hacer clic: en la prueba pasaron 17 segundos hasta que la dirección pasó a ser `/c/<id del niño>/laudo/<id del documento>` y 19 hasta que apareció la lectura. Espere hasta 3 minutos. Salió bien cuando el título de la pestaña es "Aurora: Conferir laudo | Sanduleak" y la pantalla muestra "4 valores para conferir" y "O leitor leu 24 valores."
8. **Revisar los ítems en duda.** La pantalla muestra un ítem a la vez ("1 de 4, o leitor leu ...") y, debajo, "Faltam 4 decisões". En ese informe, los cuatro ítems tienen el botón "Guardar sem gráfico". Haga clic en él y espere 1 a 2 segundos; el ítem siguiente se abre solo. Repita hasta que "Faltam ..." desaparezca y aparezca "4 valores decididos".
9. **Confirmar.** Haga clic en "Confirmar laudo". Espere hasta 20 segundos (medido: 9). Salió bien cuando el título de la pestaña es "Aurora: Laudo | Sanduleak" y la pantalla muestra "Laudo conferido", "20 valores conferidos estão em Exames." y el enlace "Ver em Exames".
10. **Ver la curva con el punto nuevo.** Haga clic en "Ver em Exames" y abra "Hemoglobina" (dirección `/c/<id del niño>/exames/hemoglobina`). Salió bien cuando la pantalla muestra "3 valores" y "Os 3 valores, em tabela" (antes del envío eran 2).

Lo que la madre ve al final: el informe enviado como "Laudo conferido" y el gráfico de cada examen de ese informe con un punto más. La línea de tiempo pasa a tener 3 registros (visto después, con la cuenta de la profesional).

## Parte 4: profesional de salud ("Profissional")

Entre con el e-mail y el móvil del bloque "Profissional".

1. Después de la entrada, la dirección es `https://demo.sanduleak.org/c/<id del niño>` y el título de la pestaña es "Aurora: Linha do tempo | Sanduleak".
2. Salió bien cuando la parte de arriba de la pantalla muestra "Profissional da demonstração" y los enlaces "Linha do tempo", "Exames", "Sair" y "Enviar documento".
3. La pantalla muestra la "Linha do tempo" (los informes del historial preparado aparecen como "Enviado por você"; el que envió la madre aparece como "Enviado pela família"), la tarjeta "Sobre a criança" y una lista "Exames" con el enlace "Ver os 24 exames".
4. "Exames" y el gráfico funcionan como en la Parte 3, pasos 2 y 3. La profesional ve la curva con el punto que la madre revisó.

## Parte 5: escuela ("Escola")

Entre con el e-mail y el móvil del bloque "Escola".

1. Después de la entrada, la dirección es `https://demo.sanduleak.org/c/<id del niño>/escola` y el título de la pestaña es "Página da escola | Sanduleak".
2. Salió bien cuando la parte de arriba de la pantalla muestra "Escola da demonstração" y solo el enlace "Sair" (no hay "Exames" ni "Enviar documento").
3. La pantalla muestra el "Aviso de profissional" con el botón "Marcar ciente", la tarjeta "Sobre a criança" y "As observações que você escreveu", con el enlace "Nova observação".
4. La escuela no ve exámenes. Abrir `https://demo.sanduleak.org/c/<id del niño>/exames` con la cuenta de la escuela muestra "Não encontramos esta página" y el enlace "Ir para as crianças".

## Qué bloquea a un agente automático, y la solución

| Bloqueo | Qué ocurre | Solución que funcionó |
|---|---|---|
| Cambio de pestaña | "Abrir o app" y "Abrir o link que chegou" abren una pestaña nueva. | Leer el `href` y navegar: la app en la pestaña B, el enlace de entrada también en la pestaña B. |
| Avisos atrasados | La página del acceso, en segundo plano, tarda en actualizarse (21 s para un enlace; un código no apareció en 30 s). | Recargar la página del acceso o leer `/demo/a/<token>/codigos`. Así el aviso aparece en menos de 2 s. |
| Código antiguo en la lista | En la segunda cuenta, el primer código visible todavía era el de la cuenta anterior. Escribirlo da "Este código não confere ou já venceu." y gasta 1 de 5 intentos. | Usar solo el aviso "SMS para <móvil de la cuenta>" y el enlace del aviso "E-mail para <e-mail de la cuenta>". |
| Campos sin nombre | Sin `name`; el `id` cambia en cada carga. | Etiquetas "E-mail", "Celular, com DDD", "Código", o los selectores por tipo. |
| Dos botones "Entrar" | Uno en la pantalla del enlace (`type=button`), otro en la pantalla del código (`type=submit`). "Sair" también existe como enlace (arriba en la pantalla) y como botón (pantalla `/sair`). | Comprobar el título de la pestaña antes de hacer clic. |
| Esperas sin barra de progreso | "Abrindo", "Buscando suas crianças", "Buscando o gráfico", "Buscando a página". Después de "Enviar", 17 a 19 s sin cambio de dirección. Después de "Confirmar laudo", 9 s. | Esperar el texto o el título de éxito de cada paso, con los límites de arriba. No hacer clic dos veces. |
| Envío de archivo | Los botones visibles abren la ventana de archivos del sistema; el campo de archivo está oculto, sin `id` ni `name`. | Colocar el archivo directamente en `input[type=file]`. Un agente sin acceso a archivos debe saltarse los pasos 4 a 10 de la Parte 3; exámenes y gráfico ya funcionan con el historial que viene con el acceso. |
| Avisos sin enlace ni código | La lista trae dos avisos antiguos de e-mail (madre y escuela) sin enlace y sin código. | Ignorarlos. |

Pegar texto funciona en los tres campos (la prueba insertó el texto de una vez, sin escribir tecla por tecla). No hay ningún botón sin texto en el camino.

Lo que no se comprobó: el camino con una sola pestaña. El enlace de entrada lleva el token en la propia dirección, así que debería funcionar salir de la app para leer el enlace. En cambio, la pantalla del código no guarda estado en la dirección: si el agente sale de ella para leer el código, puede tener que pedir otro enlace. Con una sola pestaña, lea el código en la dirección `/demo/a/<token>/codigos` sin salir de la pantalla, o use dos pestañas.
