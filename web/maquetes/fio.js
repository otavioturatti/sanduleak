/* Apoio das maquetes do fio. Não é código do aplicativo.
   ?tela=<código>  mostra só um quadro, no tamanho exato
   ?still=1        tudo parado e completo (também com "menos movimento" no sistema)
   ?fundo=<nome>   troca o campo de trabalho para comparar (papel, claro, areia)
   Também mede os trechos do fio de cada tela para a ponta descer de uma vez só. */
(function () {
  var p = new URLSearchParams(location.search), h = document.documentElement, t = p.get('tela');
  h.classList.add('js');
  if (t) h.classList.add('so');
  if (p.get('fundo')) h.dataset.fundo = p.get('fundo');
  var parado = p.has('still') || matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (parado) h.classList.add('parado');

  function px(el, pseudo) { var v = parseFloat(getComputedStyle(el, pseudo).height); return v > 0 ? v : 0; }

  function desenhar(tela) {
    var cs = getComputedStyle(tela);
    var T = parseFloat(cs.getPropertyValue('--fio-tempo')) || 1.8;
    var atraso = parseFloat(tela.dataset.fioAtraso || '.3');
    var caminhos = tela.querySelectorAll('.fio-entrada path');
    var itens = tela.querySelectorAll('.fio-item');
    var trechos = [], total = 0, c0 = 0;
    if (caminhos.length) { try { c0 = caminhos[0].getTotalLength(); } catch (e) { c0 = 0; } }
    trechos.push({ c: c0 }); total += c0;
    itens.forEach(function (it) {
      var a = px(it, '::before'), b = px(it, '::after');
      trechos.push({ el: it, n: 1, c: a }); trechos.push({ el: it, n: 2, c: b }); total += a + b;
    });
    if (total > 0) {
      /* instante em que a ponta chega a uma distância: inversa de uma saída cúbica */
      var quando = function (s) { return T * (1 - Math.pow(1 - Math.min(1, s / total), 1 / 3)); };
      var s = 0;
      trechos.forEach(function (tr) {
        var ini = quando(s), fim = quando(s + tr.c); s += tr.c;
        var d = (atraso + ini).toFixed(3) + 's', dur = Math.max(0, fim - ini).toFixed(3) + 's';
        if (!tr.el) {
          caminhos.forEach(function (c) { c.style.setProperty('--comprimento', Math.ceil(tr.c + 1)); c.style.setProperty('--d0', d); c.style.setProperty('--t0', dur); });
        } else {
          tr.el.style.setProperty('--d' + tr.n, d); tr.el.style.setProperty('--t' + tr.n, dur);
          if (tr.n === 1) tr.el.style.setProperty('--chega', (atraso + fim).toFixed(3) + 's');
        }
      });
    }
    tela.style.setProperty('--fio-fim', (atraso + (total > 0 ? T : 0)).toFixed(3) + 's');
    tela.classList.add('fio-ok');
  }

  document.addEventListener('DOMContentLoaded', function () {
    if (t) { var q = document.querySelector('.quadro[data-tela="' + t + '"]'); if (q) q.classList.add('ativo'); }
    if (parado) return;
    var ir = function () { document.querySelectorAll('.tela').forEach(desenhar); };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(ir, ir); else ir();
  });
})();
