# Uma máquina com GPU, descartável (parte portátil do desenho).
#
# Nasce da imagem base na zona que tiver placa e é apagada no fim da sessão.
# Nada de valor fica no disco dela. A rede, o depósito, a conta de serviço e a
# imagem são do código principal (../tofu) e aqui são só citados pelo nome.
#
# Sempre nasce com prazo de vida e ação STOP. Sem endereço público e sem SSH:
# ao ligar, roda o laço de tarefas, que lê a fila dela no depósito.

locals {
  script_inicializacao = replace(file("${path.module}/../maquina/laco-de-tarefas.sh"), "\r\n", "\n")
}

resource "google_compute_instance" "maquina" {
  name         = var.nome
  zone         = var.zona
  machine_type = var.tipo

  labels = {
    uso  = "preparo"
    fila = var.fila == "" ? "geral" : var.fila
  }

  # Etiquetas de rede, só no teste do módulo (telas, caixa ou leitura). Com a
  # lista vazia, o padrão, o plano das outras máquinas não muda.
  tags = var.etiquetas

  boot_disk {
    auto_delete = true

    initialize_params {
      image = var.imagem
      size  = var.disco_gb
      type  = var.disco_tipo
    }
  }

  # Sem bloco access_config: a máquina não recebe endereço público.
  network_interface {
    subnetwork = "projects/${var.projeto}/regions/${var.regiao}/subnetworks/sub-preparo"
  }

  service_account {
    email  = "poc-maquina@${var.projeto}.iam.gserviceaccount.com"
    scopes = ["cloud-platform"]
  }

  scheduling {
    provisioning_model          = "STANDARD"
    preemptible                 = false
    automatic_restart           = true
    on_host_maintenance         = "TERMINATE"
    instance_termination_action = "STOP"

    max_run_duration {
      seconds = var.prazo_minutos * 60
    }
  }

  # Só existe com virtualizacao_aninhada = true (teste da caixa isolada). Sem a
  # variável o bloco não é gerado, e o plano das outras máquinas não muda.
  dynamic "advanced_machine_features" {
    for_each = var.virtualizacao_aninhada ? [1] : []

    content {
      enable_nested_virtualization = true
    }
  }

  metadata = {
    "install-nvidia-driver" = "True"
    "startup-script"        = local.script_inicializacao
    "fila"                  = var.fila
  }

  allow_stopping_for_update = true
  deletion_protection       = false

  lifecycle {
    # A zona só vale na criação. Para mudar de zona: desligar e ligar de novo.
    ignore_changes = [zone]

    precondition {
      condition     = startswith(var.zona, "${var.regiao}-")
      error_message = "A zona da máquina precisa estar na região ${var.regiao}, onde fica a sub-preparo."
    }
  }

  depends_on = [data.google_client_openid_userinfo.operador]
}
