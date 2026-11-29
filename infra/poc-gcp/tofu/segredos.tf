# Segredos do teste do módulo de ingestão na nuvem (etapa 2).
#
# Só existem com teste_modulo_ligado = true; desligada, nenhum recurso deste
# arquivo existe. Guardam o código que a caixa e a leitura exigem de quem as
# chama: o módulo, na máquina pequena, lê os dois; a caixa e a leitura leem
# cada uma o seu.
#
# Aqui só nascem o segredo, vazio, e a permissão de leitura. O valor é posto
# por fora, com "gcloud secrets versions add ... --data-file=-" lendo da
# entrada padrão, e nunca passa pelo OpenTofu. Por isso não há versão de
# segredo neste código, e o valor nunca entra no estado.
#
# Replicação só na região da prova de conceito. A leitura vai para a conta das
# máquinas (poc-maquina, em contas.tf), uma permissão por segredo, nunca um
# papel no projeto inteiro.
#
# Limite, dito às claras: na etapa 2 as três máquinas do teste usam a mesma
# conta poc-maquina, então qualquer uma delas consegue ler os dois segredos.

resource "google_secret_manager_secret" "codigo_caixa" {
  count = var.teste_modulo_ligado ? 1 : 0

  secret_id = "modulo-teste-codigo-caixa"

  # Explícito, embora seja o padrão do provedor: o passo 7 do teste apaga os
  # segredos (com teste_modulo_ligado desligada), e a proteção impediria isso.
  deletion_protection = false

  replication {
    user_managed {
      replicas {
        location = var.regiao
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret" "codigo_leitura" {
  count = var.teste_modulo_ligado ? 1 : 0

  secret_id = "modulo-teste-codigo-leitura"

  # Explícito, embora seja o padrão do provedor: o passo 7 do teste apaga os
  # segredos (com teste_modulo_ligado desligada), e a proteção impediria isso.
  deletion_protection = false

  replication {
    user_managed {
      replicas {
        location = var.regiao
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "maquina_le_codigo_caixa" {
  count = var.teste_modulo_ligado ? 1 : 0

  project   = google_secret_manager_secret.codigo_caixa[0].project
  secret_id = google_secret_manager_secret.codigo_caixa[0].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.maquina.member
}

resource "google_secret_manager_secret_iam_member" "maquina_le_codigo_leitura" {
  count = var.teste_modulo_ligado ? 1 : 0

  project   = google_secret_manager_secret.codigo_leitura[0].project
  secret_id = google_secret_manager_secret.codigo_leitura[0].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.maquina.member
}
