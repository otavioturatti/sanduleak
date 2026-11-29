# Provedor do Google Cloud. A credencial vem só do envoltório ../tofu/tofu-poc.sh,
# chamado pelo maquina.sh, que usa a chave da conta poc-operador.

provider "google" {
  project = var.projeto
  region  = var.regiao
}

# Confere quem está autenticado. Se não for a poc-operador, o plano falha antes
# de propor qualquer mudança.
data "google_client_openid_userinfo" "operador" {
  lifecycle {
    postcondition {
      condition     = self.email == "poc-operador@${var.projeto}.iam.gserviceaccount.com"
      error_message = "Identidade recusada: o OpenTofu precisa rodar com a conta poc-operador. Use o maquina.sh."
    }
  }
}
