# Rede da prova de conceito (parte portátil do desenho).
#
# Duas sub-redes com papéis diferentes:
#   sub-preparo: onde roda o preparo (baixar contêiner e modelo). Tem acesso
#                privado às APIs do Google e, só quando ligado, NAT para a internet.
#   sub-modelo:  onde roda o modelo com dados. Sem acesso privado ao Google e
#                sem NAT. As regras de firewall.tf fecham a saída das máquinas
#                com a etiqueta "modelo".

resource "google_compute_network" "rede" {
  name                    = "rede-poc"
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"

  depends_on = [google_project_service.apis]
}

resource "google_compute_subnetwork" "preparo" {
  name                     = "sub-preparo"
  region                   = var.regiao
  network                  = google_compute_network.rede.id
  ip_cidr_range            = "10.10.1.0/24"
  private_ip_google_access = true
}

# A mesma sub-preparo em outras regiões, para a máquina com GPU poder nascer onde
# houver placa quando a região principal estiver sem estoque (risco R15). Só a
# sub-rede: sem NAT e sem roteador, porque a máquina de teste usa só o que está
# na imagem e no depósito. Sub-rede não cobra. As regiões entram pela variável
# regioes_extras e precisam ter o mesmo preço da principal.
resource "google_compute_subnetwork" "preparo_extra" {
  for_each = var.regioes_extras

  name                     = "sub-preparo"
  region                   = each.key
  network                  = google_compute_network.rede.id
  ip_cidr_range            = each.value
  private_ip_google_access = true
}

resource "google_compute_subnetwork" "modelo" {
  name                     = "sub-modelo"
  region                   = var.regiao
  network                  = google_compute_network.rede.id
  ip_cidr_range            = "10.10.2.0/24"
  private_ip_google_access = false
}

resource "google_compute_router" "roteador" {
  name    = "roteador-poc"
  region  = var.regiao
  network = google_compute_network.rede.id
}

# NAT só da sub-preparo. Cobra por hora enquanto existe, então só é criado
# quando a variável nat_preparo_ligado for verdadeira.
resource "google_compute_router_nat" "preparo" {
  count = var.nat_preparo_ligado ? 1 : 0

  name                               = "nat-preparo"
  router                             = google_compute_router.roteador.name
  region                             = var.regiao
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"

  subnetwork {
    name                    = google_compute_subnetwork.preparo.id
    source_ip_ranges_to_nat = ["PRIMARY_IP_RANGE"]
  }
}
