"""Gera docs/postman/sanduleak.postman_collection.json: todas as rotas dos Planos 1, 2 e 3, cada uma com guia de teste.

Uso, na pasta backend:  python docs/postman/gerar_colecao.py
Duas pessoas logadas ao mesmo tempo: a família em {{base}} (localhost) e a outra pessoa (revisor, profissional,
escola ou visitante, uma de cada vez) em {{base2}} (127.0.0.1). O Postman guarda o cookie da sessão por endereço,
então cada uma fica com o seu.
"""
import json
import pathlib
import uuid

OUT = pathlib.Path(__file__).with_name("sanduleak.postman_collection.json")

ORIGIN = [{"key": "Origin", "value": "{{origem}}"}]


def url(raw):
    base, _, rest = raw.partition("/")
    path, _, query = rest.partition("?")
    u = {"raw": raw, "host": [base], "path": [p for p in path.split("/") if p]}
    if query:
        u["query"] = [{"key": k, "value": v} for k, _, v in (q.partition("=") for q in query.split("&"))]
    return u


def req(name, method, raw, desc, body=None, tests=None, form=None, file=None):
    r = {"method": method, "header": list(ORIGIN), "url": url(raw), "description": desc.strip()}
    if body is not None:
        r["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2), "options": {"raw": {"language": "json"}}}
    if form is not None:
        r["body"] = {"mode": "formdata", "formdata": form}
    if file is not None:
        r["header"].append({"key": "Content-Type", "value": "application/pdf"})
        r["body"] = {"mode": "file", "file": {"src": file}}
    item = {"name": name, "request": r}
    if tests:
        item["event"] = [{"listen": "test", "script": {"type": "text/javascript", "exec": tests}}]
    return item


def expect(code, *extra):
    return [f"pm.test('status {code}', () => pm.response.to.have.status({code}));", *extra]


def save(var, expr):
    return f"if (pm.response.code < 300) pm.collectionVariables.set('{var}', {expr});"


def folder(name, desc, items):
    return {"name": name, "description": desc.strip(), "item": items}


def login(prefix, base, email_var, phone_var, who):
    return [
        req(f"{prefix}a. Pedir link de entrada ({who})", "POST", f"{{{{{base}}}}}/auth/link", f"""
**O que faz:** pede o link mágico (sem senha, D66). A resposta é sempre 202, exista ou não a conta.

**Antes:** confira as variáveis `{email_var}` e `{phone_var}` (fictícias; e-mail termina em `.invalid`).

**Esperado:** `202`. O link cai num arquivo `.txt` novo em `backend/deploy/caixa-de-saida/` (linha `para:` com o e-mail).
Copie o que vem depois de `#t=` e cole na variável `token`.

**Erros para testar:**
- Sem o cabeçalho `Origin`: `403 origem_invalida` (proteção contra CSRF).
- `celular` com letras: `400 dados_invalidos`.
- Mais de 5 pedidos de login por minuto do mesmo computador: `429`. Espere 1 minuto. (Vale também para confirmar
  link, código do aparelho, código do dia, trocar canal e aceitar convite: é o mesmo limite.)
""", {"email": f"{{{{{email_var}}}}}", "celular": f"{{{{{phone_var}}}}}"}, expect(202)),
        req(f"{prefix}b. Confirmar link ({who})", "POST", f"{{{{{base}}}}}/auth/link/confirm", """
**O que faz:** troca o token do link pela sessão. Aparelho novo pede um código de 6 dígitos pelo SMS (o canal contrário
ao do link).

**Esperado:** aparelho já confiável: `204` e a sessão abre (cookie `sdlk_sessao`). Aparelho novo: `202` com
`{ "precisaCodigo": true, "canal": "sms" }`; o código cai na caixa de saída (linha `para:` com o celular). Cole em `codigo`.

**Erros para testar:**
- Usar o mesmo token duas vezes, ou depois de 15 minutos: `400 link_invalido`.
- `deviceId` com espaço ou acento: `400`.
""", {"token": "{{token}}", "deviceId": "{{aparelho}}"}, ["pm.test('202 ou 204', () => pm.expect([202, 204]).to.include(pm.response.code));"]),
        req(f"{prefix}c. Confirmar código do aparelho ({who})", "POST", f"{{{{{base}}}}}/auth/device/confirm", """
**O que faz:** confirma o código do aparelho novo e abre a sessão de 30 dias. O aparelho fica confiável: no próximo
login pelo mesmo `aparelho` o código não é pedido.

**Esperado:** `204` e o cookie de sessão.

**Erros para testar:**
- Código errado: `400`. Na quinta tentativa errada o código deixa de valer, mesmo certo depois.
- Pedir o link de novo para o mesmo aparelho não gera outro código (não zera as tentativas).
""", {"token": "{{token}}", "deviceId": "{{aparelho}}", "codigo": "{{codigo}}"}, expect(204)),
    ]


def build():
    fam = "base"
    p2 = "base2"
    items = []

    items.append(folder("1. Família: login e conta", """
A família usa `{{base}}` (localhost). Faça 1a, 1b e, se pedir código, 1c. Para sair e entrar de novo, use 1f.
""", login("1", fam, "email", "celular", "família") + [
        req("1d. Pedir código do dia", "POST", "{{base}}/auth/step-up", """
**O que faz:** pede o código do dia, exigido para baixar arquivos (rotas com * da v3). Vale até o fim do dia em Brasília
e só para esta sessão.

**Esperado:** `202`; o código cai na caixa de saída (SMS). Cole em `codigo` e rode 1e.
""", {}, expect(202)),
        req("1e. Confirmar código do dia", "POST", "{{base}}/auth/step-up", """
**Esperado:** `204`. A partir daqui os downloads (pasta 8) passam.

**Erros para testar:** código errado: `400`; 5 erros invalidam o código. Pedir outro (1d) não zera as tentativas: com
os 5 gastos, 1d responde `202` e nenhum SMS sai até o último código vencer (10 minutos).
""", {"codigo": "{{codigo}}"}, expect(204)),
        req("1f. Sair", "POST", "{{base}}/auth/logout", """
**O que faz:** derruba a sessão no banco. **Esperado:** `204`; depois disso qualquer rota dá `401` até entrar de novo.
""", None, expect(204)),
        req("1g. Trocar canal perdido: passo 1 (código ao contato novo; use uma conta descartável)", "POST",
            "{{base}}/auth/channel", """
**O que faz:** começa a troca do e-mail ou do celular da conta (D66). Manda um código de 6 dígitos ao contato novo e
não grava nada: o contato só muda em 1h, com esse código.

**Cuidado:** 1h trava os downloads desta conta por 24 h. Teste com uma conta separada (troque `email` e entre de novo).

**Esperado:** `202`; o código cai na caixa de saída para o contato novo (aqui, SMS para `+5534988887777`). Cole em
`codigo` e rode 1h.

**Erros para testar:**
- Trocar o outro canal até 24 h depois de 1h: `409 troca_recente`.
- Contato que já é de outra conta: `409 contato_em_uso`.
""", {"canal": "celular", "novoValor": "+5534988887777"}, expect(202)),
        req("1h. Trocar canal perdido: passo 2 (com o código)", "POST", "{{base}}/auth/channel", """
**O que faz:** confere o código que chegou no contato novo e troca o contato. O contato antigo recebe o aviso "Um contato
da sua conta foi trocado". Downloads travam por 24 horas, e o outro canal não pode ser trocado nesse período.

**Esperado:** `204`; aviso ao contato antigo na caixa de saída.

**Erros para testar:**
- Código errado, vencido (10 minutos) ou pedido para outro contato: `400 codigo_invalido`, nada muda. Na quinta
  tentativa errada o código deixa de valer, e pedir outro (1g) não zera as tentativas.
- Download logo depois (8b): `423 downloads_travados`.
""", {"canal": "celular", "novoValor": "+5534988887777", "codigo": "{{codigo}}"}, expect(204)),
    ]))

    items.append(folder("2. Família: histórico da criança", """
O histórico só vale depois que o time aprova o vínculo (pasta 3). Até lá, toda rota da criança dá 404.
""", [
        req("2a. Criar histórico com as duas provas", "POST", "{{base}}/children", """
**O que faz:** cria a criança e manda as duas provas de vínculo (certidão e documento do responsável) para a fila do time
(D67). As provas vão ao armazenamento sem abrir e são apagadas depois da decisão.

**Antes:** na aba Body, em `certidao` e `documentoResponsavel`, escolha o arquivo `backend/docs/exemplos/prova-ficticia.png`.

**Esperado:** `201` com `childId` (salvo sozinho na variável `childId`).

**Erros para testar:**
- Arquivo que não é PDF, JPEG nem PNG (por exemplo um `.txt`): `400`.
- Falta uma das provas, ou arquivo acima de 10 MB: `400`.
- Data de nascimento no futuro ou fora de AAAA-MM-DD: `400`.
""", form=[{"key": "nome", "value": "Criança Fictícia", "type": "text"},
           {"key": "dataNascimento", "value": "2020-03-14", "type": "text"},
           {"key": "certidao", "type": "file", "src": ""},
           {"key": "documentoResponsavel", "type": "file", "src": ""}],
            tests=expect(201, save("childId", "pm.response.json().childId"))),
        req("2b. Minhas crianças", "GET", "{{base}}/me/children", """
**Esperado:** `200`. Antes da aprovação a criança aparece como aguardando conferência; depois, com o perfil `responsavel`.
""", None, expect(200)),
        req("2c. Sobre a criança: escrever", "POST", "{{base}}/children/{{childId}}/about", """
**O que faz:** grava uma versão nova do cartão (D61). Nada se apaga: cada POST é versão nova apontando para a anterior.

**Esperado:** `201`. **Erros:** texto vazio ou com mais de 4000 caracteres: `400`. Profissional tentando: `404`.
""", {"conteudo": "Gosta de música e de desenho."}, expect(201)),
        req("2d. Sobre a criança: ler", "GET", "{{base}}/children/{{childId}}/about", """
**Esperado:** `200` com a versão mais nova. Antes da aprovação do vínculo: `404`.
""", None, expect(200)),
        req("2e. Pedir segundo responsável", "POST", "{{base}}/children/{{childId}}/guardians", """
**O que faz:** o responsável aprovado pede o segundo, com e-mail, celular e as duas provas. Entra pendente na fila do time;
só depois da aprovação o segundo tem os mesmos poderes. Não existe rota para um remover o outro.

**Antes:** escolha `prova-ficticia.png` nos dois arquivos.

**Esperado:** `201 { "vinculo": "pendente" }`.

**Erros para testar:** repetir a mesma pessoa: `409 ja_e_responsavel`; e-mail de conta de profissional: `409 conta_de_outro_tipo`;
`DELETE {{base}}/children/{{childId}}/guardians/<id>`: `404` ou `405` (não existe).
""", form=[{"key": "email", "value": "segundo-responsavel@exemplo.invalid", "type": "text"},
           {"key": "celular", "value": "+5534977776666", "type": "text"},
           {"key": "certidao", "type": "file", "src": ""},
           {"key": "documentoResponsavel", "type": "file", "src": ""}], tests=expect(201)),
    ]))

    items.append(folder("3. Revisor: fila do time", """
**Antes:** crie a conta de revisor (só por comando, nunca por rota), na pasta `backend`:

`docker compose -f deploy/compose.yaml --env-file deploy/.env run --rm api criar-revisor {{emailOutro}} {{celularOutro}}`

(troque pelos valores das variáveis `emailOutro` e `celularOutro`). Depois faça 3a, 3b, 3c: o revisor usa `{{base2}}`.
""", login("3", p2, "emailOutro", "celularOutro", "revisor") + [
        req("3d. Fila de vínculo", "GET", "{{base2}}/review/queue?tipo=vinculo", """
**O que faz:** lista os pedidos pendentes, do mais antigo para o mais novo, sem dado da criança nem dado clínico: tipo,
quem pediu (`subjectId`), quando e o link de cada prova. O `itemId` do último item é salvo em `itemId`.

**Esperado:** `200`. **Erros:** a família (`{{base}}`) chamando: `404`. `tipo=outro`: `400`.
""", None, expect(200, save("itemId", "pm.response.json().items.slice(-1)[0].itemId"))),
        req("3e. Ver a prova 1", "GET", "{{base2}}/review/{{itemId}}/evidence?n=1", """
**Esperado:** `200` com a imagem, como anexo e sem cache (`Cache-Control: no-store`). A abertura vai para o registro da
criança (`vinculo.ver_prova`). Troque `n=2` para a segunda prova. Depois da decisão: `404`.
""", None, expect(200)),
        req("3f. Decidir vínculo", "POST", "{{base2}}/review/{{itemId}}/decision", """
**O que faz:** aprova ou recusa, com a base (até 500 caracteres). Grava quem, quando e com base em quê; as provas são
apagadas do armazenamento.

**Esperado:** `204`. Depois disso a família vê a criança (2b, 2d).

**Erros para testar:** decidir de novo: `409 ja_decidido`; `decisao` fora de aprovado|recusado ou `base` vazia: `400`;
revisor chamando qualquer rota de criança (por exemplo `{{base2}}/children/{{childId}}/about`): `404`.
""", {"decisao": "aprovado", "base": "Certidão e documento conferem (teste)."}, expect(204)),
        req("3g. Fila de selo", "GET", "{{base2}}/review/queue?tipo=selo", """
**O que faz:** pedidos de selo de profissional (nascem quando um profissional aceita convite, pasta 6). Traz o nome
informado no convite. O `itemId` do último é salvo em `itemId`.

**Antes:** faça a pasta 6 até 6d e entre de novo como revisor (3a a 3c).
""", None, expect(200, save("itemId", "pm.response.json().items.slice(-1)[0].itemId"))),
        req("3h. Aprovar selo", "POST", "{{base2}}/review/{{itemId}}/decision", """
**O que faz:** aprova o selo por 12 meses com conselho, número e UF. A partir daí os registros do profissional saem com
`verificado: true` (alertas e linha do tempo).

**Esperado:** `204`. **Erros:** sem conselho, número ou UF: `400`. Revisor decidindo pedido dele mesmo: `409 proprio_item`.
""", {"decisao": "aprovado", "base": "Registro ativo no conselho (teste).", "conselho": "CRM", "numero": "123456", "uf": "MG"}, expect(204)),
    ]))

    items.append(folder("4. Família: laudo e conferência", """
**Antes:** o simulador do motor do João de pé (porta 8120, com o mesmo `INGESTAO_CODIGO` do `deploy/.env`).
Laudos fictícios prontos: `sanduleak-simulador-2026-11-24-v2/sanduleak-simulador/ia/simulador/acervo/para-enviar/`.
""", [
        req("4a. Enviar laudo ao motor", "POST", "{{base}}/children/{{childId}}/documents", """
**O que faz:** repassa o PDF ao motor sem abrir nem guardar (D73). Só com o protocolo aceito o documento nasce. O envio
não segura conexão do banco enquanto o arquivo sobe.

**Antes:** na aba Body (binary), escolha um laudo de `para-enviar/`.

**Esperado:** `202` com `documentId` (salvo) e `status: recebido`.

**Erros para testar:** arquivo acima de 50 MB: `413`; escola enviando: `404`; tipo diferente de `application/pdf`: `415`;
simulador parado: `503 motor_indisponivel`.
""", file="", tests=expect(202, save("documentId", "pm.response.json().documentId"))),
        req("4b. Consultar documento (andamento)", "GET", "{{base}}/documents/{{documentId}}", """
**Esperado:** `200`. Repita até `status` virar `aguardando_conferencia` (o Worker consulta o motor a cada 2 s).
Outros finais: `sem_leitura_automatica` (nenhuma página lida, use 4h), `recusado` (também depois de a leitura começar:
`tempo_esgotado`, `memoria_esgotada`, `pagina_grande_demais`), `indisponivel_no_motor`.
""", None, expect(200)),
        req("4c. Imagem da página", "GET", "{{base}}/documents/{{documentId}}/pages/1", """
**Esperado:** `200` com PNG, sem cache. Profissional vê só o que enviou ou o que a família liberou (6j). Escola: `404`.
""", None, expect(200)),
        req("4d. Leituras do documento", "GET", "{{base}}/documents/{{documentId}}/readings", """
**O que faz:** itens lidos com texto impresso, situação (`aceitar` ou `confirmar`) e motivos. Nada de "alto" ou "baixo".
O primeiro item marcado para conferir é salvo em `readingId`. `unidadePadrao` é a unidade em que o valor entra na curva
ao confirmar, também no item sem conversão (o `valorCorrigido` de 4e é gravado nela).

**Esperado:** `200`. Com o interruptor `Documentos__ExigirValidacaoDocumentoFamilia=true`, documento da família sem
validação dá `404` (D17).

**Erros para testar:** escola: `404`. Profissional essencial e revogado: `200` só no documento que podem confirmar (o que
enviaram ou validaram), `404` nos outros; para o autor revogado, `nomeConfere` vem nulo.
""", None, expect(200, "const it = pm.response.json().paginas.flatMap(p => p.itens).find(i => i.situacao === 'confirmar');",
                  "if (it) pm.collectionVariables.set('readingId', it.readingId);")),
        req("4e. Decidir um item", "POST", "{{base}}/readings/{{readingId}}/decision", """
**O que faz:** decide o item: `certo` (só se houver conversão segura), `corrigido` (com `valorCorrigido`, na
`unidadePadrao` do item em 4d) ou `nao_e_exame`.

**Esperado:** `204`. **Erros:** `corrigido` sem valor: `400`; `certo` em item sem conversão: `400`; página já confirmada: `409`;
pessoa que não enviou nem validou: `404`.
""", {"decisao": "corrigido", "valorCorrigido": 31}, expect(204)),
        req("4f. Confirmar página", "POST", "{{base}}/documents/{{documentId}}/pages/1/confirm", """
**O que faz:** grava os valores da página na curva, com autoria e versões. Quando todas as páginas lidas estão confirmadas,
o documento vira `conferido` e nasce a entrada na linha do tempo.

**Esperado:** `201 { "resultados": n }`. **Erros:** item a conferir sem decisão: `409 decisoes_pendentes`; confirmar de novo:
`409 pagina_ja_confirmada`; laudo sem data de coleta: `400 data_coleta_obrigatoria` (mande `dataColeta`).
""", {"dataColeta": "2026-03-14"}, expect(201)),
        req("4g. Validar documento da família (profissional)", "POST", "{{base2}}/documents/{{documentId}}/validate", """
**Quem:** profissional com nível tudo, logado em `{{base2}}` (pasta 6). **O que faz:** dá a ele o direito de decidir e
confirmar as leituras daquele documento da família (D17).

**Esperado:** `204`. **Erros:** documento enviado por profissional: `409`; família ou visitante validando: `404`.
""", {}, expect(204)),
        req("4h. Registrar à mão (sem leitura automática)", "POST", "{{base}}/documents/{{documentId}}/manual", """
**O que faz:** quando o motor não leu nada, quem enviou informa data e tipo; nasce a entrada `manual` na linha do tempo,
sem dado clínico (D42).

**Esperado:** `201` só em documento `sem_leitura_automatica`. **Erros:** documento com leitura: `409`; segunda vez: `409`;
outra pessoa: `404`; data no futuro (dia de Brasília) ou fora de AAAA-MM-DD: `400`.
""", {"data": "2026-03-14", "tipo": "Receita"}, expect(201)),
    ]))

    items.append(folder("5. Exames e linha do tempo", "", [
        req("5a. Exames da criança", "GET", "{{base}}/children/{{childId}}/exams", """
**Esperado:** `200`: cada exame com o último valor confirmado. O primeiro `exameId` é salvo. Escola e profissional
essencial: `404` (D79).
""", None, expect(200, "const e = pm.response.json().items[0]; if (e) pm.collectionVariables.set('exameId', e.exameId);")),
        req("5b. Curva do exame", "GET", "{{base}}/children/{{childId}}/exams/{{exameId}}/series", """
**Esperado:** `200` com os pontos (data da coleta, valor, laboratório, referência impressa).
""", None, expect(200)),
        req("5c. Linha do tempo", "GET", "{{base}}/children/{{childId}}/timeline", """
**O que faz:** entradas conferidas mais documentos ainda não conferidos ("aguardando", só data). Nenhum valor de exame.
Profissional essencial, escola, visitante e revogado veem só o que enviaram. `verificado` mostra o selo do autor.

**Esperado:** `200`; paginação por `nextCursor` (`?cursor=`). **Erros:** cursor inventado: `400`.
""", None, expect(200)),
    ]))

    items.append(folder("6. Acesso: convites, concessões, liberação e visita", """
A outra pessoa (profissional, escola ou visitante) usa `{{base2}}`. Para trocar de pessoa em `{{base2}}`, troque
`emailOutro` e `celularOutro` e entre de novo.
""", [
        req("6a. Convidar profissional", "POST", "{{base}}/children/{{childId}}/invites", """
**O que faz:** manda um convite preso ao contato informado (7 dias). O texto do aviso não traz nome de criança.

**Antes:** use em `emailOutro` um e-mail ainda sem conta (para profissional novo).

**Esperado:** `201`. O link cai na caixa de saída para `emailOutro`: copie o que vem depois de `#c=` e cole em `conviteToken`.
**Erros:** `tipoUsuario` fora de profissional|escola|instrutor: `400`; profissional convidando: `404`.
""", {"contato": "{{emailOutro}}", "tipoContato": "email", "tipoUsuario": "profissional", "nivel": "tudo"}, expect(201)),
        req("6b. Aceitar convite: passo 1 (pede o código)", "POST", "{{base2}}/invites/{{conviteToken}}/accept", """
**O que faz:** a pessoa repete o contato; o código só sai se for o contato preso ao convite. A resposta é a mesma nos dois
casos (não serve para testar contato).

**Esperado:** `202`; o código cai na caixa de saída para `emailOutro`. Cole em `codigo`.
""", {"contato": "{{emailOutro}}"}, expect(202)),
        req("6c. Aceitar convite: passo 2 (conta nova pede o código do outro contato)", "POST",
            "{{base2}}/invites/{{conviteToken}}/accept", """
**O que faz:** confere o código de 6b e o contato. Conta nova: o contato que não está preso ao convite (aqui o celular,
porque o convite foi por e-mail) recebe um segundo código e nada é criado ainda; a conta nasce em 6c2. Conta que já
existe e está logada em `{{base2}}`: o acesso é somado a ela aqui mesmo.

**Esperado:** conta nova: `202 { "precisaCodigo": true, "canal": "sms" }`; o código cai na caixa de saída para
`celularOutro`. Cole em `codigoOutro` e rode 6c2. Conta já logada: `204`.

**Erros para testar:**
- Convite encaminhado: outra pessoa sem o código: `400`, sem concessão.
- E-mail de uma conta que já existe e não está logada: `409 entre_na_conta` (ninguém entra na conta de outro só pelo convite).
- 5 códigos errados: o convite trava, mesmo pedindo código novo.
- Quem já tem acesso: `409 ja_tem_acesso`.
""", {"codigo": "{{codigo}}", "nome": "Profissional Fictício", "email": "{{emailOutro}}", "celular": "{{celularOutro}}",
      "deviceId": "{{aparelho}}"}, ["pm.test('202 ou 204', () => pm.expect([202, 204]).to.include(pm.response.code));"]),
        req("6c2. Aceitar convite: passo 3 (conta nova, com o código do outro contato)", "POST",
            "{{base2}}/invites/{{conviteToken}}/accept", """
**O que faz:** o corpo de 6c, sem trocar e-mail nem celular, mais o código que chegou no celular
(`codigoDoOutroContato`). Com os dois códigos certos, cria a conta (do tipo do convite), a concessão e abre a sessão em
`{{base2}}`. Profissional novo entra na fila do selo (3g).

**Antes:** rode até 10 minutos depois de 6b (o código do convite vence) e de 6c (o código do celular).

**Esperado:** `204`.

**Erros para testar:**
- `codigoOutro` errado: `400 codigo_invalido`; soma nas mesmas 5 tentativas do convite.
- Celular diferente do usado em 6c: `400` (o código fica preso ao celular digitado).
- Rodar 6c de novo manda outro código ao celular e não zera as tentativas.
- Código do convite vencido: `400 convite_invalido`; volte a 6b.
""", {"codigo": "{{codigo}}", "nome": "Profissional Fictício", "email": "{{emailOutro}}", "celular": "{{celularOutro}}",
      "deviceId": "{{aparelho}}", "codigoDoOutroContato": "{{codigoOutro}}"}, expect(204)),
        req("6d. Código pessoal (profissional)", "GET", "{{base2}}/me/personal-code", """
**O que faz:** gera o código pessoal de 8 letras que o profissional passa à família (cada pedido gera um novo e invalida o
anterior). **Esperado:** `200`. Responsável: `404`. Salva em `codigoPessoal`.
""", None, expect(200, save("codigoPessoal", "pm.response.json().codigo"))),
        req("6e. Conceder pelo código pessoal", "POST", "{{base}}/children/{{childId}}/grants", """
**O que faz:** a família concede acesso pelo código pessoal: 12 meses ou `ateRevogar`. Nível padrão: essencial.

**Esperado:** `201`. **Erros:** quem já tem acesso: `409 ja_tem_acesso`; dois cliques ao mesmo tempo: um `201`, um `409`;
código desconhecido: `400`.
""", {"codigoPessoal": "{{codigoPessoal}}", "nivel": "tudo", "ateRevogar": False}, expect(201)),
        req("6f. Quem tem acesso", "GET", "{{base}}/children/{{childId}}/grants", """
**Esperado:** `200`. O primeiro `grantId` e `granteeId` de profissional são salvos.
""", None, expect(200, "const g = pm.response.json().items.find(i => i.tipoUsuario === 'profissional' && !i.revogada);",
                  "if (g) { pm.collectionVariables.set('grantId', g.grantId); pm.collectionVariables.set('granteeId', g.granteeId); }")),
        req("6g. Mudar nível", "PATCH", "{{base}}/children/{{childId}}/grants/{{grantId}}", """
**Esperado:** `204`. Com `essencial`, o profissional deixa de ver exames (5a dá `404` para ele).
""", {"nivel": "essencial"}, expect(204)),
        req("6h. Revogar", "DELETE", "{{base}}/children/{{childId}}/grants/{{grantId}}", """
**O que faz:** revoga na hora: a próxima chamada do profissional já dá `404`. Ele ainda vê o que ele mesmo enviou, e tem
7 dias para confirmar documento que esteja aguardando (depois vira `nao_confirmado`, pelo Worker).

**Esperado:** `204`.
""", None, expect(204)),
        req("6i. Profissional depois da revogação", "GET", "{{base2}}/children/{{childId}}/about", """
**Esperado:** `404` logo depois de 6h.
""", None, expect(404)),
        req("6j. Liberar documento completo ao profissional", "POST", "{{base}}/documents/{{documentId}}/release", """
**O que faz:** a família libera a imagem do documento a um profissional com nível tudo (D23). `desfazer: true` desfaz.

**Esperado:** `201` ou `204`. **Erros:** pessoa sem acesso ativo: `404`.
""", {"granteeId": "{{granteeId}}", "desfazer": False}, ["pm.test('2xx', () => pm.expect(pm.response.code).to.be.within(200, 299));"]),
        req("6k. Gerar link de visita", "POST", "{{base}}/children/{{childId}}/visit-links", """
**O que faz:** link de 24 h, nível tudo, preso ao primeiro aparelho que abrir. Gerar outro cancela o anterior.

**Esperado:** `201` com `link`; o que vem depois de `#v=` é salvo em `visitaToken`.
""", None, expect(201, save("visitaToken", "pm.response.json().link.split('#v=')[1]"))),
        req("6l. Abrir link de visita (visitante)", "POST", "{{base2}}/visit-links/{{visitaToken}}/open", """
**Antes:** nada. Abrir o link troca a sessão de `{{base2}}` pela do visitante (o visitante não tem login).

**Esperado:** `204`; o visitante lê exames e alertas, mas não concede nem escreve alerta. A família recebe o aviso do
primeiro uso. **Erros:** abrir de novo com outro `deviceId`: `404`.
""", {"deviceId": "aparelho-visita"}, expect(204)),
        req("6m. Cancelar link de visita", "DELETE", "{{base}}/children/{{childId}}/visit-links", """
**Esperado:** `204`; o visitante passa a receber `404`.
""", None, expect(204)),
    ]))

    items.append(folder("7. Alertas e escola", """
Para a escola: convide com `tipoUsuario: escola` (6a a 6c2 com outro `emailOutro`).
""", [
        req("7a. Escrever alerta", "POST", "{{base2}}/children/{{childId}}/alerts", """
**Quem:** profissional (ou família em `{{base}}`). **O que faz:** só texto, de 1 a 1000 caracteres, sem link. `destinatarios`:
`"todos"` (quem tem acesso agora) ou lista de ids. Os destinatários recebem o aviso "Há uma novidade", sem o texto.

**Esperado:** `201` com `alertId` (salvo). **Erros:** 1001 caracteres: `400`; texto com `http://`, `https://` ou `www.`:
`400`; destinatário sem acesso: `400`; visitante escrevendo: `404`.
""", {"texto": "Retorno em 30 dias.", "destinatarios": "todos"}, expect(201, save("alertId", "pm.response.json().alertId"))),
        req("7b. Listar alertas", "GET", "{{base}}/children/{{childId}}/alerts", """
**Esperado:** `200`, não lidos primeiro, com `origem`, `verificado` (selo do autor) e quem deu ciente. Família e visitante
veem todos; os outros, os que escreveram ou receberam.
""", None, expect(200)),
        req("7c. Ciente", "POST", "{{base}}/alerts/{{alertId}}/ack", """
**Esperado:** `204`. Quem não é destinatário: `404`.
""", None, expect(204)),
        req("7d. Encerrar (família tenta, deve falhar)", "POST", "{{base}}/alerts/{{alertId}}/close", """
**Esperado:** `404`: só o autor encerra; o alerta continua aberto. Rode em `{{base2}}` com o autor para ver `204`.
""", None, expect(404)),
        req("7e. Observação da escola", "POST", "{{base2}}/children/{{childId}}/observations", """
**Quem:** escola em `{{base2}}`. **Esperado:** `201`. **Erros:** profissional: `404`; texto acima de 1000 ou tema vazio: `400`.
""", {"tema": "rotina", "texto": "Participou bem da roda."}, expect(201)),
        req("7f. Visão da escola", "GET", "{{base2}}/children/{{childId}}/school", """
**Esperado:** `200` com o cartão, os alertas abertos e as observações da própria escola. Nenhum exame. Profissional: `404`.
A família (`{{base}}`) vê todas as observações.
""", None, expect(200)),
    ]))

    items.append(folder("8. Registro de acessos e downloads", "", [
        req("8a. Registro de acessos", "GET", "{{base}}/children/{{childId}}/audit", """
**O que faz:** quem fez o quê, inclusive as negações (404 registrados). A família vê tudo; profissional e escola, só os
eventos deles (rode em `{{base2}}`). Paginação por `nextCursor`.

**Esperado:** `200`. Visitante: `404`.
""", None, expect(200)),
        req("8b. Baixar cópia limpa", "GET", "{{base}}/documents/{{documentId}}/download", """
**O que faz:** PDF da cópia limpa do motor (o original nunca sai; não há rota para ele). Cada download vai para o registro.

**Antes:** código do dia (1d, 1e).

**Esperado:** `200 application/pdf`. **Erros:** sem código do dia: `403 codigo_do_dia`; troca de canal nas últimas 24 h:
`423 downloads_travados`; profissional baixando o que não enviou: `404`; escola: `404`.
""", None, expect(200)),
        req("8c. Baixar linha do tempo em PDF", "GET", "{{base}}/children/{{childId}}/downloads/timeline.pdf", """
**Esperado:** `200 application/pdf` com datas, tipos, autores e situação, sem nenhum valor de exame. Profissional essencial
recebe só as entradas dele. Mesmos erros de 8b.
""", None, expect(200)),
    ]))
    return items


def main():
    variables = {
        "base": "http://localhost:8080/api/v1", "base2": "http://127.0.0.1:8080/api/v1", "origem": "http://localhost:8080",
        "email": "familia-arthur@exemplo.invalid", "celular": "+5534999990001",
        "emailOutro": "outra-pessoa-arthur@exemplo.invalid", "celularOutro": "+5534999990002",
        "aparelho": "postman-arthur", "token": "", "codigo": "", "codigoOutro": "", "childId": "", "documentId": "", "readingId": "",
        "itemId": "", "alertId": "", "grantId": "", "granteeId": "", "conviteToken": "", "visitaToken": "",
        "codigoPessoal": "", "exameId": "hemoglobina",
    }
    collection = {
        "info": {
            "_postman_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "sanduleak-backend-colecao")),
            "name": "Sanduleak back-end (Planos 1, 2 e 3)",
            "description": (
                "Todas as rotas do back-end, cada uma com guia de teste. **Só dado fictício.**\n\n"
                "**Preparação:** veja o guia em backend/docs/relatorio-backend.html e o README do back.\n\n"
                "**Duas pessoas ao mesmo tempo:** a família em `{{base}}` (localhost) e a outra pessoa em `{{base2}}` (127.0.0.1). "
                "O Postman guarda um cookie de sessão por endereço.\n\n"
                "**Links e códigos:** caem em arquivos `.txt` em `backend/deploy/caixa-de-saida/` (simulador de e-mail e SMS).\n\n"
                "**Limite:** 5 pedidos de login por minuto por computador (link, código, código do dia, trocar canal, "
                "aceitar convite). "
                "Recebeu `429`, espere 1 minuto."),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "item": build(),
        "variable": [{"key": k, "value": v} for k, v in variables.items()],
    }
    OUT.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    count = sum(len(f["item"]) for f in collection["item"])
    print(f"{OUT.name}: {count} requisições em {len(collection['item'])} pastas")


if __name__ == "__main__":
    main()
