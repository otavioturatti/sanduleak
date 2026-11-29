# Trava de gasto específica do Google: teto de GPUs no projeto inteiro.
#
# A cota padrão era 360 GPUs em todas as regiões. O teto de 4 é proposital:
# nem um erro de código nem uma chave vazada conseguem ligar mais placas que isso.
#
# Atenção: a API de cotas não apaga preferências. Um "destroy" deste recurso só
# o tira do estado; a cota continua em 4 no projeto. Pelo mesmo motivo, criar
# de novo uma preferência com o mesmo nome falha: ela precisa ser importada.

resource "google_cloud_quotas_quota_preference" "gpus_globais" {
  parent        = "projects/${var.projeto}"
  name          = "gpus-globais-4"
  service       = "compute.googleapis.com"
  quota_id      = "GPUS-ALL-REGIONS-per-project"
  justification = "Teto de gasto proposital da prova de conceito."

  # Reduzir de 360 para 4 é uma queda de mais de 10%, que a API recusa sem
  # este aviso explícito.
  ignore_safety_checks = "QUOTA_DECREASE_PERCENTAGE_TOO_HIGH"

  quota_config {
    preferred_value = "4"
  }

  depends_on = [google_project_service.apis]
}
