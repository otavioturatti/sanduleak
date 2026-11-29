# Trava de gasto específica do Google: parada noturna de todas as máquinas.
#
# Às 4h (horário de Brasília) o agendador publica no tópico do orçamento uma
# mensagem com o comando "parar-tudo". A função de corte reconhece o comando e
# para todas as máquinas ligadas do projeto, sem olhar valores, menos a máquina
# da demo do Hack Brasil (rótulo demo=sim), que precisa ficar no ar durante a
# avaliação. O corte pelo valor do orçamento continua parando a demo também.

resource "google_cloud_scheduler_job" "parada_noturna" {
  name            = "parada-noturna"
  region          = var.regiao
  schedule        = "0 4 * * *"
  time_zone       = "America/Sao_Paulo"
  deletion_policy = "PREVENT"

  pubsub_target {
    topic_name = data.google_pubsub_topic.orcamento.id
    data       = base64encode("{\"comando\":\"parar-tudo\"}")
  }

  depends_on = [google_project_service.apis]
}
