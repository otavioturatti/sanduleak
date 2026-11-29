# Contas de serviço e papéis no projeto (parte portátil do desenho).
#
# Os papéis usam google_project_iam_member, que só acrescenta um membro a um
# papel. Nunca usar google_project_iam_policy nem google_project_iam_binding
# aqui: eles reescrevem o papel inteiro e podem tirar o acesso da poc-operador.
#
# Os nomes de exibição repetem os que existem hoje, sem acento, para que a
# importação não proponha alteração.

# Conta que roda o corte automático de gasto (trava-corte.tf).
resource "google_service_account" "corte" {
  account_id      = "poc-corte"
  display_name    = "Corte automatico de gasto da PoC"
  deletion_policy = "PREVENT"

  depends_on = [google_project_service.apis]
}

# Conta das máquinas. Só escreve registros e mexe no depósito de arquivos.
resource "google_service_account" "maquina" {
  account_id   = "poc-maquina"
  display_name = "Maquinas da PoC (so o deposito de arquivos)"

  depends_on = [google_project_service.apis]
}

locals {
  # Mínimo para parar máquinas, desligar o faturamento do projeto e registrar.
  papeis_corte = toset([
    "roles/compute.instanceAdmin.v1",
    "roles/billing.projectManager",
    "roles/browser",
    "roles/logging.logWriter",
    "roles/serviceusage.serviceUsageConsumer",
  ])
}

resource "google_project_iam_member" "corte" {
  for_each = local.papeis_corte

  project = var.projeto
  role    = each.key
  member  = google_service_account.corte.member
}

resource "google_project_iam_member" "maquina_registros" {
  project = var.projeto
  role    = "roles/logging.logWriter"
  member  = google_service_account.maquina.member
}
