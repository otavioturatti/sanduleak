# Máquina com GPU (parte portátil do desenho).
#
# Descartável: só existe quando maquina_gpu_ligada for verdadeira. Nasce da
# imagem base (imagem.tf) na zona que tiver placa e é apagada no fim da sessão.
# Nada de valor fica no disco dela: resultados, marcas de tarefa, contêineres e
# pesos ficam no depósito. Quem escolhe a zona é o ligar-maquina.sh, que tenta
# uma por uma.
#
# Sempre nasce com prazo de vida (max_run_duration) e ação STOP: ao fim do
# prazo ela para sozinha, mesmo que ninguém lembre dela.
#
# Não tem endereço público nem acesso por SSH. Ao ligar, roda o laço de tarefas,
# que busca scripts no depósito, executa cada um uma vez e devolve a saída lá.

locals {
  # Referência pela família: imagem nova na família não recria a máquina,
  # porque o nome de cada imagem começa pelo nome da família.
  imagem_gpu = var.maquina_gpu_imagem

  # Troca finais de linha do Windows, caso o arquivo seja salvo assim por engano.
  script_inicializacao = replace(file("${path.module}/../maquina/laco-de-tarefas.sh"), "\r\n", "\n")
}

resource "google_compute_instance" "gpu" {
  count = var.maquina_gpu_ligada ? 1 : 0

  name         = var.maquina_gpu_nome
  zone         = var.maquina_gpu_zona
  machine_type = var.maquina_gpu_tipo

  labels = {
    uso = "preparo"
  }

  boot_disk {
    auto_delete = true

    initialize_params {
      image = local.imagem_gpu
      size  = var.maquina_gpu_disco_gb
      type  = "pd-balanced"
    }
  }

  # Sem bloco access_config: a máquina não recebe endereço público. A saída
  # para a internet, quando precisa, passa pelo NAT da sub-preparo.
  network_interface {
    subnetwork = google_compute_subnetwork.preparo.id
  }

  service_account {
    email  = google_service_account.maquina.email
    scopes = ["cloud-platform"]
  }

  scheduling {
    provisioning_model          = "STANDARD"
    preemptible                 = false
    automatic_restart           = true
    on_host_maintenance         = "TERMINATE"
    instance_termination_action = "STOP"

    # Prazo de vida. A variável não aceita valor vazio nem fora de 10 a 480
    # minutos, então a máquina nunca nasce sem ele.
    max_run_duration {
      seconds = var.maquina_gpu_prazo_minutos * 60
    }
  }

  metadata = {
    "install-nvidia-driver" = "True"
    "startup-script"        = local.script_inicializacao
  }

  # Permite parar a máquina para trocar tipo ou prazo de vida.
  allow_stopping_for_update = true
  deletion_protection       = false

  # A máquina só nasce depois que a conta dela já pode usar o depósito e os
  # registros; senão o laço de tarefas começaria sem permissão.
  depends_on = [
    google_storage_bucket_iam_member.maquina_objetos,
    google_project_iam_member.maquina_registros,
    google_compute_image.base_v1,
  ]

  lifecycle {
    # A zona só vale na criação. Depois de criada, um plano com outra zona na
    # variável não propõe recriar a máquina. Para mudar de zona: apagar e ligar.
    ignore_changes = [zone]

    precondition {
      condition     = startswith(var.maquina_gpu_zona, "${var.regiao}-")
      error_message = "A zona da máquina precisa estar na região ${var.regiao}, onde fica a sub-preparo."
    }
  }
}

# Aviso (não bloqueia): máquina ligada sem NAT só alcança as APIs do Google
# pelo acesso privado; não baixa contêiner nem modelo da internet.
check "maquina_sem_nat" {
  assert {
    condition     = !var.maquina_gpu_ligada || var.nat_preparo_ligado
    error_message = "A máquina com GPU está ligada sem o NAT da sub-preparo: ela não alcança a internet."
  }
}
