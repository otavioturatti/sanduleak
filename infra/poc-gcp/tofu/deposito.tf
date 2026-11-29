# Depósito de arquivos da prova de conceito (parte portátil do desenho).
#
# Guarda tarefas, entradas sintéticas e saídas das máquinas. Acesso uniforme,
# sem acesso público, e só a conta das máquinas mexe nos objetos.

resource "google_storage_bucket" "deposito" {
  name                        = "${var.projeto}-poc"
  location                    = upper(var.regiao)
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  deletion_policy             = "PREVENT"

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "maquina_objetos" {
  bucket = google_storage_bucket.deposito.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.maquina.member
}
