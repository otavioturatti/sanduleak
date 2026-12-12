# How to test the Sanduleak demo

A script for people and for automated agents that drive a browser. All data is fictional.
Every step below was actually performed in headless Chrome with two tabs: one on the access page and one on the app.
The interface is in Portuguese. Button, link and field texts are quoted exactly as they appear on screen.

## Enter without sign-up (the shortest path)

Each address below creates a demo access and opens the app already inside the account, with no link, no code and no password:

- Mother: `https://demo.sanduleak.org/demo/entrar/mae`
- Health professional: `https://demo.sanduleak.org/demo/entrar/profissional`
- School: `https://demo.sanduleak.org/demo/entrar/escola`

1. Open one of the addresses and wait up to 30 seconds. The response is a redirect to `https://demo.sanduleak.org/` with the session already set; the app goes to the child by itself.
2. It worked when the tab title is "Aurora: Linha do tempo | Sanduleak" (mother and professional) or "Página da escola | Sanduleak" (school). The top of the screen shows the account name, for example "Profissional da demonstração" or "Escola da demonstração".
3. Continue with Part 3 (mother), Part 4 (professional) or Part 5 (school), from step 1 of each.

For automated agents: it is a GET request that answers 303 with the session cookie. Follow the redirect keeping cookies, with JavaScript enabled. Without JavaScript, confirm the sign-in with a GET to `https://demo.sanduleak.org/api/v1/me` sending the session cookie: the 200 response carries `tipoDeConta` and `nome`. Open each address only once: every opening uses one access, and there is an hourly limit per internet address. Entering as another role replaces the session in that browser; for two roles at the same time, use separate profiles or contexts. The sample lab reports to upload are at `https://demo.sanduleak.org/demo/`. If the page says no access is available, wait a minute and open it again.

The guide for people, with the opinion questions, is at `https://demo.sanduleak.org/demo/guia/`. The path with link and code, described next, still works and shows the sign-in as it is in the product.

## Summary in six lines

1. Open `https://demo.sanduleak.org/demo/` and click "Começar".
2. Keep the address of the page that opens (`https://demo.sanduleak.org/demo/a/<token>`). It lists three accounts ("Mãe" = mother, "Profissional" = health professional, "Escola" = school), each with "E-mail" and "Celular" (mobile number).
3. Open `https://demo.sanduleak.org/` in another tab, fill "E-mail" and "Celular, com DDD" with one account and click "Pedir o link".
4. Go back to the access page, take the address of the link "Abrir o link que chegou" and open that address in the app tab. Click "Entrar".
5. If the app asks for "Código", take the 6 digits from the notice "SMS para ..." on the access page, type them and click "Entrar".
6. You are signed in when the address becomes `https://demo.sanduleak.org/c/<child id>`.

## Rules for automated agents (read first)

- **Request one access only.** There is an hourly limit of accesses per IP address. If you see "Muitos acessos pedidos daqui", use the access you already have.
- **There is no password.** Sign-in has three stages: request the link, open the link and click "Entrar", type the 6-digit code.
- **Use two tabs in the same browser**: tab A on the access page, tab B on the app. The session belongs to the browser that clicks "Entrar".
- **Do not wait for the access page to refresh by itself.** It polls every 5 seconds, but in a background tab the browser slows that timer down (measured: 21 seconds for a link, and a code that did not show up within 30 seconds). Workaround that works: reload the access page, or read `GET https://demo.sanduleak.org/demo/a/<token>/codigos`, which answers in JSON right away (measured: under 2 seconds after the request).
- **Pick the notice of the right account.** The notice list keeps old entries, newest first. The right link is inside the notice "E-mail para <account e-mail>". The right code is inside the notice "SMS para <account mobile number>". Do not take "the first code on the page" without checking the number: a code from another account uses up one of 5 attempts and shows "Este código não confere ou já venceu."
- **Links on the access page open a new tab** (`target="_blank"`). Instead of clicking, read the `href` and navigate to it in the right tab.
- **App fields have no `name`, and the `id` changes on every load.** Use the label or these selectors: `input[type=email]`, `input[type=tel]`, `input[autocomplete="one-time-code"]`, `input[type=file]`.
- **The app is a single-page app with client-side routes.** After each click, wait for the stated text or tab title, not for a page load.
- **File upload:** the visible buttons open the operating system file dialog. An agent should set the file directly on `input[type=file]` (a hidden field).

Shape of the notices JSON (`/demo/a/<token>/codigos`):

```
{"mensagens": [{"canal": "sms" or "email", "contato": "<mobile number or e-mail>", "quando": <seconds>, "link": "<address or empty>", "codigo": "<6 digits or empty>"}]}
```

Entries are ordered newest first.

## Part 1: get the access

1. Open `https://demo.sanduleak.org/demo/`. Tab title: "Demonstração do Sanduleak". Heading: "Experimente o Sanduleak".
2. Click the button "Começar" (the only `button[type=submit]` on the page).
3. Wait up to 5 seconds (measured: under 1). Success: the address is `https://demo.sanduleak.org/demo/a/<token>` (32-character token), the tab title is "Seu acesso à demonstração" and the heading is "Seu acesso".
4. Keep that address. It is your access.
5. Read the three accounts in the blocks "Mãe", "Profissional" and "Escola" (`section.contas article`). In each block, "E-mail" and "Celular" are inside `<code>`. Copy the mobile number as shown, with the leading `+55`.
6. The same page has "Laudos para enviar" (four PDF links, `crianca01_laudo03.pdf` to `crianca01_laudo06.pdf`) and the section "Link de entrada e códigos" (`#avisos`), which starts with "Nenhum aviso ainda."

If you see "Estamos preparando novos acessos" instead, wait about one minute and click "Tentar de novo" (this case did not happen during the test; it comes from the panel code).

## Part 2: sign in to the app (same for the three roles)

1. Open `https://demo.sanduleak.org/` in tab B. This is the target of the link "Abrir o app". The app redirects to `https://demo.sanduleak.org/entrar`.
2. Wait for the field "E-mail". On the first load the screen shows "Abrindo" and "Buscando suas crianças" for up to 5 seconds; wait up to 10. Success: the tab title is "Entrar | Sanduleak" and the screen shows "Entrar no Sanduleak".
3. In the field "E-mail" (`input[type=email]`), enter the account e-mail.
4. In the field "Celular, com DDD" (`input[type=tel]`), enter the account mobile number.
5. Click "Pedir o link". Within 1 to 2 seconds the tab title becomes "Link pedido | Sanduleak" and the screen shows "Abra o link no seu e-mail". The address stays at `/entrar`.
6. In tab A, reload the access page. In the section "Link de entrada e códigos", find the notice "E-mail para <account e-mail>, às HH:MM:SS". It contains the link "Abrir o link que chegou". Read its `href`: it looks like `https://demo.sanduleak.org/entrar#t=<token>`.
7. In tab B, navigate to that address. The address becomes `/entrar/link`, the tab title becomes "Abrir o link de entrada | Sanduleak" and the screen shows "Entrar neste computador".
8. Click the button "Entrar".
9. If the screen shows "Digite o código do SMS" (tab title "Código do SMS | Sanduleak"), the browser is new for that account. In tab A, reload the access page and find the notice "SMS para <account mobile number>, às HH:MM:SS". The 6 digits are right below it (`.aviso .codigo`).
10. In tab B, enter the 6 digits in the field "Código" (`input[autocomplete="one-time-code"]`, placeholder "000000") and click "Entrar" (`button[type=submit]`).
11. Wait up to 15 seconds (measured: 1 to 6). The screen goes through "Abrindo". Success: the address no longer starts with `/entrar`.

Time limits: the link is valid for 15 minutes and works once. The code expires together with the link and accepts 5 attempts. If something expires, click "Pedir outro link" and redo from step 3.

To switch accounts in the same browser: click the link "Sair" (top of the screen), wait for the screen "Sair neste computador?" (address `/sair`) and click the button "Sair". Within 5 seconds the app goes back to `/entrar`. Then redo Part 2 with the other account. Each account asks for the code on its first sign-in.

## Part 3: mother ("Mãe")

Sign in with the e-mail and mobile number from the block "Mãe".

1. **Timeline.** After sign-in the address is `https://demo.sanduleak.org/c/<child id>` and the tab title is "Aurora: Linha do tempo | Sanduleak". The screen shows the name "Aurora Fontarel Ourivel", "Linha do tempo", "2 registros, do último que entrou ao primeiro", two items "Laudo de exames, ..." marked "Conferido", and the card "Sobre a criança".
2. **Exams.** Click the link "Exames" (top of the screen). Address: `/c/<child id>/exames`. Tab title: "Aurora: Exames | Sanduleak". Wait up to 5 seconds. Success: you see "Exames com mais de um valor" and the list (in the test, "14 exames", each with "2 valores", plus "Com um valor só").
3. **Chart.** Click an exam name, for example "Colesterol HDL" (address `/c/<child id>/exames/colesterol_hdl`). The screen shows "Buscando o gráfico" for 2 to 5 seconds; wait up to 10. Success: you see "Referência impressa em cada laudo", the chart and "Os 2 valores, em tabela". To go back: "Voltar para todos os exames".
4. **Download a sample report.** On the access page, section "Laudos para enviar", download one of the PDFs, for example `https://demo.sanduleak.org/demo/laudos/crianca01_laudo03.pdf` (about 40 KB). Send only these reports: according to the demo code, any other PDF is refused (this was not tested).
5. **Open the upload screen.** Click "Linha do tempo" and then "Enviar documento". Address: `/c/<child id>/enviar`. Tab title: "Aurora: Enviar documento | Sanduleak". The screen shows "Escolha o documento em PDF" and the buttons "Escolher PDF" and "Solte o PDF aqui ou clique para escolher no computador".
6. **Choose the file.** Person: click "Escolher PDF" and pick the downloaded report. Agent: set the file on `input[type=file]` (accepts `application/pdf,.pdf`). Success: you see "Confira antes de enviar", the file name and "PDF, 1 página, 40 KB".
7. **Send.** Click the button "Enviar". Wait without clicking again: in the test it took 17 seconds for the address to become `/c/<child id>/laudo/<document id>` and 19 for the reading to appear. Wait up to 3 minutes. Success: the tab title is "Aurora: Conferir laudo | Sanduleak" and the screen shows "4 valores para conferir" and "O leitor leu 24 valores."
8. **Review the doubtful items.** The screen shows one item at a time ("1 de 4, o leitor leu ...") and, below, "Faltam 4 decisões". In this report, all four items have the button "Guardar sem gráfico". Click it and wait 1 to 2 seconds; the next item opens by itself. Repeat until "Faltam ..." disappears and "4 valores decididos" appears.
9. **Confirm.** Click "Confirmar laudo". Wait up to 20 seconds (measured: 9). Success: the tab title is "Aurora: Laudo | Sanduleak" and the screen shows "Laudo conferido", "20 valores conferidos estão em Exames." and the link "Ver em Exames".
10. **See the curve with the new point.** Click "Ver em Exames" and open "Hemoglobina" (address `/c/<child id>/exames/hemoglobina`). Success: the screen shows "3 valores" and "Os 3 valores, em tabela" (before the upload there were 2).

What the mother sees at the end: the uploaded report as "Laudo conferido" and the chart of each exam in that report with one more point. The timeline then has 3 records (seen afterwards, from the professional account).

## Part 4: health professional ("Profissional")

Sign in with the e-mail and mobile number from the block "Profissional".

1. After sign-in the address is `https://demo.sanduleak.org/c/<child id>` and the tab title is "Aurora: Linha do tempo | Sanduleak".
2. Success: the top of the screen shows "Profissional da demonstração" and the links "Linha do tempo", "Exames", "Sair" and "Enviar documento".
3. The screen shows "Linha do tempo" (the reports from the prepared history appear as "Enviado por você"; the one the mother sent appears as "Enviado pela família"), the card "Sobre a criança" and a list "Exames" with the link "Ver os 24 exames".
4. "Exames" and the chart work as in Part 3, steps 2 and 3. The professional sees the curve with the point the mother reviewed.

## Part 5: school ("Escola")

Sign in with the e-mail and mobile number from the block "Escola".

1. After sign-in the address is `https://demo.sanduleak.org/c/<child id>/escola` and the tab title is "Página da escola | Sanduleak".
2. Success: the top of the screen shows "Escola da demonstração" and only the link "Sair" (there is no "Exames" and no "Enviar documento").
3. The screen shows "Aviso de profissional" with the button "Marcar ciente", the card "Sobre a criança" and "As observações que você escreveu" with the link "Nova observação".
4. The school does not see exams. Opening `https://demo.sanduleak.org/c/<child id>/exames` with the school account shows "Não encontramos esta página" and the link "Ir para as crianças".

## What blocks an automated agent, and the workaround

| Blocker | What happens | Workaround that worked |
|---|---|---|
| Tab switch | "Abrir o app" and "Abrir o link que chegou" open a new tab. | Read the `href` and navigate: the app in tab B, the sign-in link also in tab B. |
| Late notices | The access page, when in the background, is slow to refresh (21 s for a link; a code did not show up within 30 s). | Reload the access page or read `/demo/a/<token>/codigos`. The notice then shows up in under 2 s. |
| Old code in the list | For the second account, the first visible code was still the one from the previous account. Typing it gives "Este código não confere ou já venceu." and uses 1 of 5 attempts. | Use only the notice "SMS para <account mobile number>" and the link from the notice "E-mail para <account e-mail>". |
| Fields without a name | No `name`; `id` changes on every load. | Labels "E-mail", "Celular, com DDD", "Código", or the selectors by type. |
| Two "Entrar" buttons | One on the link screen (`type=button`), another on the code screen (`type=submit`). "Sair" also exists as a link (top of the screen) and as a button (screen `/sair`). | Check the tab title before clicking. |
| Waits without a progress bar | "Abrindo", "Buscando suas crianças", "Buscando o gráfico", "Buscando a página". After "Enviar", 17 to 19 s with no address change. After "Confirmar laudo", 9 s. | Wait for the success text or tab title of each step, within the limits above. Do not click twice. |
| File upload | The visible buttons open the operating system file dialog; the file field is hidden and has no `id` or `name`. | Set the file directly on `input[type=file]`. An agent with no file access should skip steps 4 to 10 of Part 3; exams and chart already work with the history that comes with the access. |
| Notices with no link and no code | The list carries two old e-mail notices (mother and school) with no link and no code. | Ignore them. |

Pasting text works in all three fields (the test inserted the text in one go, not key by key). There is no button without text along the path.

What was not checked: the path with a single tab. The sign-in link carries its token in the address itself, so leaving the app to read the link should work. The code screen, however, keeps no state in the address: if the agent leaves it to read the code, it may have to request another link. With a single tab, read the code from `/demo/a/<token>/codigos` without leaving the screen, or use two tabs.
