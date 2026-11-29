# APIs ativas no projeto.
#
# Ao sair do código, uma API é só esquecida (ABANDON), nunca desligada:
# desligar o faturamento, o Pub/Sub ou as funções derrubaria o corte automático.

locals {
  apis = toset([
    "cloudresourcemanager",
    "cloudbilling",
    "pubsub",
    "compute",
    "iam",
    "cloudquotas",
    "logging",
    "cloudfunctions",
    "run",
    "cloudbuild",
    "eventarc",
    "artifactregistry",
    "cloudscheduler",
    "storage",
    # Segredos do teste do módulo (segredos.tf). Ligar a API não cria segredo.
    "secretmanager",
  ])
}

resource "google_project_service" "apis" {
  for_each = local.apis

  project                    = var.projeto
  service                    = "${each.key}.googleapis.com"
  disable_on_destroy         = false
  disable_dependent_services = false
  deletion_policy            = "ABANDON"
}
