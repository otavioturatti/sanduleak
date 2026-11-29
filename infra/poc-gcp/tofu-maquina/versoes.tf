# Versões fixas, iguais às do código principal (../tofu/versoes.tf).
#
# Cada máquina tem o próprio arquivo de estado, fora do repositório. O caminho
# é passado na inicialização pelo maquina.sh.

terraform {
  required_version = "= 1.13.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.10.0"
    }
  }

  backend "local" {}
}
