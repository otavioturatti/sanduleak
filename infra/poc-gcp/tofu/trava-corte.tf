# Trava de gasto específica do Google: corte automático pelo orçamento.
#
# O orçamento (criado à mão) publica avisos no tópico orcamento-poc. A função
# corte-orcamento recebe cada aviso e age em dois degraus: em 90% para todas as
# máquinas; em 100% também desliga o faturamento do projeto. O código está em
# ../corte e o comportamento está descrito no README da pasta de cima.
#
# A função e a conta que a roda estão protegidas contra remoção pelo OpenTofu
# (deletion_policy PREVENT): tirar a trava exige mudar isso de propósito antes.

# Pacote do código da função, gerado na hora do plano.
data "archive_file" "corte" {
  type        = "zip"
  source_dir  = "${path.module}/../corte"
  output_path = "${path.module}/.construcao/corte-orcamento.zip"
  excludes    = ["__pycache__"]
}

# Depósito só para o pacote da função. Fica separado do depósito das máquinas
# de propósito: a conta poc-maquina pode escrever lá, e não pode poder trocar o
# código que roda com permissão de desligar o faturamento.
resource "google_storage_bucket" "fontes" {
  name                        = "${var.projeto}-poc-fontes"
  location                    = upper(var.regiao)
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  depends_on = [google_project_service.apis]
}

# O nome leva o resumo do pacote: código novo vira objeto novo e publica a função de novo.
resource "google_storage_bucket_object" "corte" {
  name   = "corte-orcamento/${data.archive_file.corte.output_md5}.zip"
  bucket = google_storage_bucket.fontes.name
  source = data.archive_file.corte.output_path
}

resource "google_cloudfunctions2_function" "corte" {
  name            = "corte-orcamento"
  location        = var.regiao
  deletion_policy = "PREVENT"

  build_config {
    runtime     = "python312"
    entry_point = "corte"

    source {
      storage_source {
        bucket = google_storage_bucket.fontes.name
        object = google_storage_bucket_object.corte.name
      }
    }
  }

  service_config {
    max_instance_count             = 1
    available_memory               = "256Mi"
    timeout_seconds                = 120
    service_account_email          = google_service_account.corte.email
    ingress_settings               = "ALLOW_ALL"
    all_traffic_on_latest_revision = true

    environment_variables = {
      # 0 = modo real. Com 1 a função só registra o que faria (ensaio).
      ENSAIO = "0"
      # Posto pelo gcloud na publicação manual; mantido para os registros
      # trazerem o identificador de cada execução.
      LOG_EXECUTION_ID = "true"
    }
  }

  # Gatilho no tópico do orçamento. A mesma conta roda a função e o gatilho.
  event_trigger {
    trigger_region        = var.regiao
    event_type            = "google.cloud.pubsub.topic.v1.messagePublished"
    pubsub_topic          = data.google_pubsub_topic.orcamento.id
    retry_policy          = "RETRY_POLICY_DO_NOT_RETRY"
    service_account_email = google_service_account.corte.email
  }

  depends_on = [
    google_project_service.apis,
    google_project_iam_member.corte,
  ]
}

# A função não aceita chamada sem autenticação. Só a conta do gatilho invoca o
# serviço Cloud Run por trás dela.
resource "google_cloud_run_v2_service_iam_member" "corte_invoca" {
  project  = var.projeto
  location = var.regiao
  name     = google_cloudfunctions2_function.corte.name
  role     = "roles/run.invoker"
  member   = google_service_account.corte.member
}
