# Provedor do Google Cloud.
#
# A credencial vem só da variável de ambiente GOOGLE_APPLICATION_CREDENTIALS,
# que o envoltório tofu-poc.sh aponta para a chave da conta poc-operador. O
# envoltório também apaga as variáveis que poderiam trocar essa identidade.
# A identidade efetiva é conferida em externos.tf antes de qualquer mudança.

provider "google" {
  project = var.projeto
  region  = var.regiao
  zone    = var.zona
}
