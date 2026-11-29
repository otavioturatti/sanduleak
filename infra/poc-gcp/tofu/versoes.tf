# Versões fixas da ferramenta e dos provedores.
#
# O estado fica fora do repositório. O caminho do arquivo de estado é passado
# na inicialização pelo envoltório tofu-poc.sh, nunca escrito aqui.

terraform {
  required_version = "= 1.13.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.10.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "= 2.8.1"
    }
  }

  backend "local" {}
}
