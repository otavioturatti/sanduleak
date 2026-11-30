// Atualiza os avisos (link de entrada e códigos) do acesso a cada 5 segundos.
(function () {
  var caixa = document.getElementById("avisos");
  if (!caixa) return;
  var token = caixa.getAttribute("data-token");

  function hora(segundos) {
    return new Date(segundos * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function aviso(m) {
    var bloco = document.createElement("div");
    bloco.className = "aviso";
    var de = document.createElement("p");
    de.className = "de";
    de.textContent = (m.canal === "sms" ? "SMS para " : "E-mail para ") + m.contato + ", às " + hora(m.quando);
    bloco.appendChild(de);
    if (m.link) {
      var a = document.createElement("a");
      a.href = m.link;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "Abrir o link que chegou";
      bloco.appendChild(a);
    }
    if (m.codigo) {
      var c = document.createElement("p");
      c.className = "codigo";
      c.textContent = m.codigo;
      bloco.appendChild(c);
    }
    return bloco;
  }

  function atualizar() {
    fetch("/demo/a/" + encodeURIComponent(token) + "/codigos", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (dados) {
        if (!dados) return;
        caixa.replaceChildren();
        if (!dados.mensagens.length) {
          var vazio = document.createElement("p");
          vazio.className = "vazio";
          vazio.textContent = "Nenhum aviso ainda.";
          caixa.appendChild(vazio);
          return;
        }
        dados.mensagens.forEach(function (m) { caixa.appendChild(aviso(m)); });
      })
      .catch(function () {});
  }

  atualizar();
  setInterval(atualizar, 5000);
})();
