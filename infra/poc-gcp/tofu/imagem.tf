# Imagem base das máquinas com GPU (parte portátil do desenho).
#
# A máquina com GPU é descartável: nasce desta imagem na zona que tiver placa e
# é apagada no fim da sessão. A imagem é um recurso global, então não prende a
# máquina a uma zona. O que é pesado e muda (contêiner do vLLM, pesos) fica no
# depósito de arquivos, em artefatos/, e é trazido para o disco quando precisa.
#
# A poc-base-v1 foi tirada, em 19/11/2026, do disco da primeira máquina de
# preparo. Contém o que os scripts maquina/tarefas/01 e 02 instalaram sobre a
# imagem do Google (Docker, nvidia-container-toolkit, poppler), mais o contêiner
# do Ollama e os modelos qwen3.5:9b e qwen3.5:4b em /dados/ollama.
#
# O disco de origem é apagado depois da criação. Por isso a origem é ignorada
# nos planos seguintes e a imagem não pode ser apagada por engano. Num projeto
# novo, esta imagem é refeita subindo uma máquina da imagem do Google, rodando
# os scripts 01 e 02 e tirando a imagem do disco dela.

resource "google_compute_image" "base_v1" {
  name              = "poc-base-v1"
  family            = "poc-base"
  description       = "Base das maquinas com GPU da PoC: imagem do Google com Docker, nvidia-container-toolkit, Ollama e dois modelos. Tirada do disco preparo-l4 em 19/11/2026."
  source_disk       = "projects/${var.projeto}/zones/us-central1-b/disks/preparo-l4"
  storage_locations = [var.regiao]

  labels = {
    uso = "preparo"
  }

  timeouts {
    create = "40m"
  }

  lifecycle {
    ignore_changes  = [source_disk]
    prevent_destroy = true
  }

  depends_on = [google_project_service.apis]
}
