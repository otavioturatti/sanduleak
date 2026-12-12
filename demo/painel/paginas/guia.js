// Guia da demonstração: guarda as caixas "feito" e as respostas só neste navegador (localStorage) e monta a
// mensagem da opinião, que segue pelo WhatsApp de quem responde. Nada vai para o servidor da demonstração.
(function () {
  'use strict';

  var papel = document.body.getAttribute('data-papel');
  var lugar = document.getElementById('opiniao');
  if (!papel || !lugar) return;

  var CHAVE = 'sdlk_guia';
  var WHATSAPP = 'https://wa.me/5534991312220?text=';
  var NOMES = { mae: 'Mãe', profissional: 'Profissional de saúde', escola: 'Escola' };

  var P_ENTENDEU = { id: 'p1', n: 1, tipo: 'escolha_e_texto', q: 'Deu para entender o que o Sanduleak faz?', op: ['Sim', 'Mais ou menos', 'Não'], rt: 'Com as suas palavras, o que ele faz?' };
  var P_USARIA = { id: 'p4', n: 4, tipo: 'escolha_e_texto', q: 'Você usaria?', op: ['Sim', 'Talvez', 'Não', 'Não sei'], rt: 'O que te faria deixar de usar?' };

  /* O que fica guardado: por papel, quando o guia foi aberto, as caixas marcadas e as respostas. */
  function ler() {
    try {
      var o = JSON.parse(window.localStorage.getItem(CHAVE) || 'null');
      if (o && o.v === 1 && o.papeis) return o;
    } catch (e) { /* sem armazenamento: vale só enquanto a página está aberta */ }
    return { v: 1, papeis: {} };
  }
  var S = ler();
  function guardar() {
    try { window.localStorage.setItem(CHAVE, JSON.stringify(S)); } catch (e) { /* segue sem guardar */ }
  }
  var E = S.papeis[papel];
  if (!E || typeof E.inicio !== 'number' || !E.feitos || !E.r) {
    E = S.papeis[papel] = { inicio: Date.now(), feitos: {}, area: '', r: {} };
    guardar();
  }

  function limpo(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }
  function ehCelular() {
    try { return window.matchMedia('(pointer: coarse)').matches; } catch (e) { return false; }
  }

  /* Os passos: as caixas vêm no HTML; aqui só a marca guardada e a conta. */
  var caixas = Array.prototype.slice.call(document.querySelectorAll('input[type=checkbox][data-passo]'));
  var andamento = document.getElementById('andamento');

  function contaPassos() {
    var feitos = 0;
    var primeiroSemMarca = 0;
    caixas.forEach(function (c, i) {
      if (c.checked) feitos += 1;
      else if (!primeiroSemMarca) primeiroSemMarca = i + 1;
    });
    return { total: caixas.length, feitos: feitos, primeiroSemMarca: primeiroSemMarca };
  }

  function mostraAndamento() {
    var n = contaPassos();
    caixas.forEach(function (c) {
      var passo = c.closest ? c.closest('.passo') : null;
      if (passo) passo.classList.toggle('esta-feito', c.checked);
    });
    if (andamento) andamento.textContent = n.feitos + ' de ' + n.total + ' passos marcados.';
  }

  caixas.forEach(function (c) {
    c.checked = !!E.feitos[c.getAttribute('data-passo')];
    c.addEventListener('change', function () {
      E.feitos[c.getAttribute('data-passo')] = c.checked;
      guardar();
      mostraAndamento();
      atualizaPrevia();
    });
  });

  function perguntas() {
    if (papel === 'mae') {
      return [
        P_ENTENDEU,
        { id: 'p2', n: 2, tipo: 'escolha_e_texto', q: 'No app, os valores sem dúvida entram direto e você confere só os marcados. Como você se sente com isso?', op: ['Tudo bem assim', 'Queria conferir alguns', 'Queria conferir todos'], rt: 'Por quê?' },
        { id: 'p3', n: 3, tipo: 'texto', q: 'O que ficou confuso ou faltou?' },
        P_USARIA
      ];
    }
    if (papel === 'escola') {
      return [
        P_ENTENDEU,
        { id: 'p2', n: 2, tipo: 'escolha_e_texto', q: 'As orientações dariam para aplicar na sala?', op: ['Sim', 'Em parte', 'Não'], rt: 'O que faltou?' },
        { id: 'p3', n: 3, tipo: 'texto', q: 'Hoje, quando chega uma orientação de um profissional sobre um aluno, o que acontece com ela?' },
        P_USARIA
      ];
    }
    var medicina = E.area === 'Medicina';
    return [
      { id: 'p0', n: 0, tipo: 'escolha', q: 'Qual é a sua área?', op: ['Medicina', 'Psicologia', 'Fonoaudiologia', 'Terapia ocupacional', 'Outra'] },
      P_ENTENDEU,
      medicina
        ? { id: 'p2m', n: 2, tipo: 'escolha_e_texto', q: 'Na consulta, você usaria este histórico?', op: ['Sim, no lugar da pasta', 'Sim, junto com a pasta', 'Não'], rt: 'O que você olharia primeiro, e o que faltou?' }
        : { id: 'p2', n: 2, tipo: 'escolha_e_texto', q: 'Na sua rotina, conferir um resumo assim depois de cada relatório seria viável?', op: ['Viável', 'Viável às vezes', 'Inviável'], rt: 'Por quê?' },
      medicina
        ? { id: 'p3m', n: 3, tipo: 'escolha_e_texto', q: 'Na sua rotina, conferir um resumo assim depois de escrever um relatório seria viável?', op: ['Viável', 'Viável às vezes', 'Inviável'], rt: 'Por quê? Quanto tempo por relatório você aceitaria gastar?' }
        : { id: 'p3', n: 3, tipo: 'escolha', q: 'Quanto tempo por relatório você aceitaria gastar conferindo?', op: ['Até 2 minutos', 'De 2 a 5 minutos', 'Mais de 5 minutos', 'Não aceitaria'] },
      P_USARIA
    ];
  }

  function mensagem() {
    var n = contaPassos();
    var L = ['Teste da prévia do Sanduleak'];
    L.push('Papel: ' + NOMES[papel] + (papel === 'profissional' && E.area ? ', área: ' + E.area : ''));
    L.push('Guia: ' + (n.feitos >= n.total ? 'concluído' : 'parou no passo ' + n.primeiroSemMarca + ' de ' + n.total));
    L.push('Aparelho: ' + (ehCelular() ? 'celular' : 'computador'));
    L.push('Tempo: ' + Math.max(1, Math.round((Date.now() - E.inicio) / 60000)) + ' min');
    L.push('O que fez: marcou ' + n.feitos + ' de ' + n.total + ' passos no aplicativo de demonstração');
    perguntas().forEach(function (p) {
      if (!p.n) return;
      var r = E.r[p.id] || {};
      var texto = limpo(r.t);
      L.push('');
      L.push(p.n + '. ' + p.q);
      if (p.tipo === 'texto') { L.push(texto || '(sem resposta)'); return; }
      L.push(r.o || '(sem resposta)');
      if (p.tipo === 'escolha_e_texto' && texto) L.push(p.rt + ' ' + texto);
    });
    return L.join('\n');
  }

  function temResposta() {
    return perguntas().some(function (p) {
      var r = E.r[p.id] || {};
      return !!p.n && (!!r.o || !!limpo(r.t));
    });
  }

  /* A tela do formulário, montada com elementos (nada de HTML a partir de texto). */
  function el(nome, atributos, texto) {
    var e = document.createElement(nome);
    Object.keys(atributos || {}).forEach(function (chave) { e.setAttribute(chave, atributos[chave]); });
    if (texto != null) e.textContent = texto;
    return e;
  }

  var corpo = el('div', { 'class': 'opiniao-corpo' });
  lugar.appendChild(corpo);
  var pre = null;
  var link = null;
  var erro = null;
  var depois = null;
  var copiaMsg = null;
  var mostrouDepois = false;

  function atualizaPrevia() {
    var texto = mensagem();
    if (pre) pre.textContent = texto;
    if (link) link.setAttribute('href', WHATSAPP + encodeURIComponent(texto));
  }

  function copia(texto, feito) {
    function antigo() {
      var ok = false;
      try {
        var caixa = el('textarea', { readonly: '', 'class': 'fora-da-tela', 'aria-hidden': 'true' });
        caixa.value = texto;
        document.body.appendChild(caixa);
        caixa.select();
        ok = document.execCommand('copy');
        document.body.removeChild(caixa);
      } catch (e) { ok = false; }
      feito(ok);
    }
    try {
      if (window.navigator.clipboard && window.navigator.clipboard.writeText) {
        window.navigator.clipboard.writeText(texto).then(function () { feito(true); }, antigo);
        return;
      }
    } catch (e) { /* cai no jeito antigo */ }
    antigo();
  }

  function pergunta(p) {
    var r = E.r[p.id] || {};
    var caixa = el('fieldset', { 'class': 'perg' });
    caixa.appendChild(el('legend', null, (p.n ? p.n + '. ' : '') + p.q));
    if (p.op) {
      var chips = el('div', { 'class': 'chips' });
      var marcada = p.id === 'p0' ? E.area : r.o;
      p.op.forEach(function (o) {
        var chip = el('button', { type: 'button', 'class': 'chip', 'aria-pressed': marcada === o ? 'true' : 'false' }, o);
        chip.addEventListener('click', function () {
          var nova = chip.getAttribute('aria-pressed') === 'true' ? '' : o;
          if (p.id === 'p0') {
            E.area = nova;
            guardar();
            desenha(p.id);  // a área muda as perguntas da profissional
            return;
          }
          if (!E.r[p.id]) E.r[p.id] = {};
          E.r[p.id].o = nova;
          guardar();
          Array.prototype.forEach.call(chips.children, function (outro) {
            outro.setAttribute('aria-pressed', outro === chip && nova ? 'true' : 'false');
          });
          if (erro) erro.hidden = true;
          atualizaPrevia();
        });
        chips.appendChild(chip);
      });
      caixa.appendChild(chips);
    }
    if (p.tipo === 'escolha_e_texto' || p.tipo === 'texto') {
      var id = 'op-' + p.id;
      caixa.appendChild(el('label', { 'class': 'perg-rotulo', 'for': id }, p.tipo === 'texto' ? 'Se quiser, escreva aqui' : p.rt));
      var area = el('textarea', { 'class': 'area', id: id, rows: p.tipo === 'texto' ? '3' : '2', maxlength: '600' });
      if (p.tipo !== 'texto') area.setAttribute('placeholder', 'Se quiser, escreva aqui');
      area.value = r.t || '';
      area.addEventListener('input', function () {
        if (!E.r[p.id]) E.r[p.id] = {};
        E.r[p.id].t = area.value;
        guardar();
        if (erro) erro.hidden = true;
        atualizaPrevia();
      });
      caixa.appendChild(area);
    }
    return caixa;
  }

  function desenha(focoNaPergunta) {
    corpo.textContent = '';
    corpo.appendChild(el('p', { 'class': 'apoio' }, 'Perguntas curtas. Nenhuma é obrigatória.'));
    corpo.appendChild(el('p', { 'class': 'aviso-topo' }, 'Suas respostas vão pelo seu WhatsApp para o time do Sanduleak. Não escreva nome nem dado de saúde de ninguém de verdade.'));
    corpo.appendChild(el('p', { 'class': 'miudo' }, 'As respostas ficam guardadas só neste navegador, mesmo depois de mandar. Para apagar: Começar de novo, no fim desta página.'));

    var formulario = el('form', { novalidate: '' });
    formulario.addEventListener('submit', function (evento) { evento.preventDefault(); });
    perguntas().forEach(function (p) {
      var caixa = pergunta(p);
      formulario.appendChild(caixa);
      if (focoNaPergunta === p.id) {
        var apertado = caixa.querySelector('.chip[aria-pressed="true"]') || caixa.querySelector('.chip');
        window.setTimeout(function () { if (apertado) apertado.focus(); }, 0);
      }
    });
    corpo.appendChild(formulario);

    corpo.appendChild(el('p', { 'class': 'apoio antes' }, 'Vai abrir o seu WhatsApp com esta mensagem, para o número do time, (34) 99131-2220. Lá, aperte a seta verde para enviar. O time vai ver o seu número. Se preferir falar, mande um áudio na mesma conversa, sem nada sobre a saúde de ninguém de verdade.'));
    corpo.appendChild(el('p', { 'class': 'apoio' }, 'Vamos usar as respostas, sem nome nem número, no material do projeto.'));

    erro = el('p', { 'class': 'erro', role: 'alert' }, 'Responda pelo menos uma pergunta.');
    erro.hidden = true;
    corpo.appendChild(erro);

    var linha = el('div', { 'class': 'linha-bts' });
    link = el('a', { 'class': 'botao', id: 'op-mandar', target: '_blank', rel: 'noopener', href: WHATSAPP }, 'Mandar pelo WhatsApp');
    link.addEventListener('click', function (evento) {
      if (!temResposta()) {
        evento.preventDefault();
        erro.hidden = false;
        return;
      }
      atualizaPrevia();  // o tempo é o do momento do envio
      erro.hidden = true;
      mostrouDepois = true;
      depois.hidden = false;
    });
    linha.appendChild(link);
    corpo.appendChild(linha);

    depois = el('div', { 'class': 'depois', role: 'status' });
    var falta = el('p');
    falta.appendChild(el('strong', null, 'Falta um toque: no WhatsApp, aperte a seta verde para enviar.'));
    depois.appendChild(falta);
    depois.appendChild(el('p', null, ehCelular()
      ? 'Se o WhatsApp não abriu, copie as respostas e mande para (34) 99131-2220.'
      : 'Se o WhatsApp não abriu neste computador, tire uma foto desta mensagem com o celular e mande para (34) 99131-2220, ou copie as respostas e mande pelo WhatsApp Web.'));
    var linhaCopia = el('div', { 'class': 'linha-bts' });
    var copiar = el('button', { type: 'button', 'class': 'bt-fio' }, 'Copiar as respostas');
    copiaMsg = el('p', { 'class': 'copia-msg', 'aria-live': 'polite' });
    copiar.addEventListener('click', function () {
      copia(mensagem(), function (ok) {
        copiaMsg.textContent = ok ? 'Respostas copiadas. Cole numa conversa com o time do Sanduleak.' : 'Não deu para copiar. Selecione o texto abaixo e copie.';
      });
    });
    linhaCopia.appendChild(copiar);
    depois.appendChild(linhaCopia);
    depois.appendChild(copiaMsg);
    depois.appendChild(el('p', null, 'Obrigado por testar a prévia.'));
    depois.hidden = !mostrouDepois;
    corpo.appendChild(depois);

    corpo.appendChild(el('h3', { 'class': 'sec' }, 'É isto que vai ser enviado:'));
    pre = el('pre', { 'class': 'previa', id: 'op-previa', tabindex: '0' });
    corpo.appendChild(pre);

    var fim = el('p', { 'class': 'recomecar' });
    var recomecar = el('button', { type: 'button', 'class': 'bt-fio' }, 'Começar de novo');
    recomecar.addEventListener('click', function () {
      delete S.papeis[papel];
      guardar();
      window.location.reload();
    });
    fim.appendChild(recomecar);
    fim.appendChild(document.createTextNode(' Apaga as marcas e as respostas deste guia neste navegador.'));
    corpo.appendChild(fim);

    atualizaPrevia();
  }

  mostraAndamento();
  desenha();
  // o tempo da mensagem anda sozinho enquanto a página fica aberta
  window.setInterval(atualizaPrevia, 30000);
})();
