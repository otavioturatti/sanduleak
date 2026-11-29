# Regras de firewall da rede-poc (parte portátil do desenho).
#
# Desenho:
#   - nenhuma entrada vinda da internet;
#   - máquinas com a etiqueta "modelo" não têm saída nenhuma, exceto para a
#     faixa interna 10.10.0.0/16;
#   - máquinas com a etiqueta "telas" podem chamar as de etiqueta "modelo" só
#     na porta TCP 8000;
#   - só no teste do módulo (teste_modulo_ligado = true): "telas" chama "caixa"
#     na porta TCP 8090 e "leitura" na 8100. Nada liga "caixa" a "leitura".
#
# No Google, a prioridade menor vence. As regras de liberação usam números
# menores que as de bloqueio correspondentes.

locals {
  faixa_interna = "10.10.0.0/16"
}

# Entrada: tudo bloqueado, de qualquer origem. Repete de forma explícita a regra
# implícita do Google, para o bloqueio aparecer na listagem e não depender dela.
# As liberações mais abaixo (telas para modelo e, no teste do módulo, telas para
# caixa e para leitura) têm prioridade maior.
resource "google_compute_firewall" "nega_entrada_internet" {
  name          = "nega-entrada-internet"
  network       = google_compute_network.rede.id
  description   = "Nenhuma entrada vinda da internet."
  direction     = "INGRESS"
  priority      = 65534
  source_ranges = ["0.0.0.0/0"]

  deny {
    protocol = "all"
  }
}

# Saída das máquinas "modelo": bloqueada para qualquer destino...
resource "google_compute_firewall" "modelo_nega_saida" {
  name               = "modelo-nega-saida"
  network            = google_compute_network.rede.id
  description        = "Máquinas com a etiqueta modelo não têm saída para fora da rede interna."
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = ["0.0.0.0/0"]
  target_tags        = ["modelo"]

  deny {
    protocol = "all"
  }
}

# ...exceto para a faixa interna, que vence por ter prioridade maior.
resource "google_compute_firewall" "modelo_permite_saida_interna" {
  name               = "modelo-permite-saida-interna"
  network            = google_compute_network.rede.id
  description        = "Máquinas com a etiqueta modelo só falam com a faixa interna 10.10.0.0/16."
  direction          = "EGRESS"
  priority           = 900
  destination_ranges = [local.faixa_interna]
  target_tags        = ["modelo"]

  allow {
    protocol = "all"
  }
}

# Telas chamam o modelo, só na porta TCP 8000.
resource "google_compute_firewall" "telas_para_modelo" {
  name        = "telas-para-modelo-8000"
  network     = google_compute_network.rede.id
  description = "Máquinas com a etiqueta telas chamam as de etiqueta modelo só na porta TCP 8000."
  direction   = "INGRESS"
  priority    = 1000
  source_tags = ["telas"]
  target_tags = ["modelo"]

  allow {
    protocol = "tcp"
    ports    = ["8000"]
  }
}

# Teste do módulo de ingestão na nuvem (etapa 2). As duas regras abaixo só
# existem com teste_modulo_ligado = true; desligada, nenhuma delas existe.
#
# O módulo, na máquina pequena (etiqueta "telas"), chama a caixa na porta TCP
# 8090 e a leitura na 8100. Nenhuma regra liga "caixa" a "leitura", em nenhuma
# direção: as respostas voltam porque o firewall acompanha a conexão aberta pela
# máquina pequena.
#
# As máquinas do teste não levam a etiqueta "modelo": a regra modelo-nega-saida
# cortaria o acesso privado ao Google, e elas recebem as tarefas pelo depósito.
resource "google_compute_firewall" "telas_para_caixa" {
  count = var.teste_modulo_ligado ? 1 : 0

  name        = "telas-para-caixa-8090"
  network     = google_compute_network.rede.id
  description = "Teste do módulo: máquinas com a etiqueta telas chamam as de etiqueta caixa só na porta TCP 8090."
  direction   = "INGRESS"
  priority    = 1000
  source_tags = ["telas"]
  target_tags = ["caixa"]

  allow {
    protocol = "tcp"
    ports    = ["8090"]
  }
}

resource "google_compute_firewall" "telas_para_leitura" {
  count = var.teste_modulo_ligado ? 1 : 0

  name        = "telas-para-leitura-8100"
  network     = google_compute_network.rede.id
  description = "Teste do módulo: máquinas com a etiqueta telas chamam as de etiqueta leitura só na porta TCP 8100."
  direction   = "INGRESS"
  priority    = 1000
  source_tags = ["telas"]
  target_tags = ["leitura"]

  allow {
    protocol = "tcp"
    ports    = ["8100"]
  }
}
