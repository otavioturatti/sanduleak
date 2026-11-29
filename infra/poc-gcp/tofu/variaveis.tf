# Variáveis da prova de conceito.

variable "projeto" {
  description = "Projeto do Google Cloud. Só o projeto da prova de conceito é aceito."
  type        = string
  nullable    = false

  validation {
    condition     = var.projeto == "sanduleak-exemplo"
    error_message = "Projeto recusado: este código só pode atuar no projeto sanduleak-exemplo."
  }
}

variable "regiao" {
  description = "Região de todos os recursos regionais."
  type        = string
  default     = "us-central1"
  nullable    = false
}

variable "regioes_extras" {
  description = "Outras regiões onde a máquina com GPU pode nascer, com a faixa de endereços da sub-preparo de cada uma. Preço conferido no catálogo oficial em 21/11/2026: g2-standard-4 com uma L4 a US$ 0,7068 por hora nas três."
  type        = map(string)
  default = {
    "us-east1" = "10.10.11.0/24"
    "us-west1" = "10.10.21.0/24"
  }
  nullable = false

  validation {
    condition     = alltrue([for r, faixa in var.regioes_extras : startswith(r, "us-") && can(cidrhost(faixa, 0)) && startswith(faixa, "10.10.")])
    error_message = "Regiões extras: só regiões dos Estados Unidos, com faixa dentro de 10.10.0.0/16."
  }
}

variable "zona" {
  description = "Zona padrão do provedor."
  type        = string
  default     = "us-central1-b"
  nullable    = false
}

# Rede

variable "nat_preparo_ligado" {
  description = "Liga o NAT da sub-preparo. Só deve existir durante o preparo, porque cobra por hora."
  type        = bool
  default     = false
  nullable    = false
}

# Máquina com GPU

variable "maquina_gpu_ligada" {
  description = "Cria a máquina com GPU. Desligado por padrão: ela sobe e desce o tempo todo."
  type        = bool
  default     = false
  nullable    = false
}

variable "maquina_gpu_nome" {
  description = "Nome da máquina com GPU."
  type        = string
  default     = "preparo-l4"
  nullable    = false

  validation {
    condition     = can(regex("^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$", var.maquina_gpu_nome))
    error_message = "Nome inválido: use letras minúsculas, números e hífen, começando por letra."
  }
}

variable "maquina_gpu_tipo" {
  description = "Tipo da máquina com GPU. O g2-standard-4 já vem com uma placa L4."
  type        = string
  default     = "g2-standard-4"
  nullable    = false
}

variable "maquina_gpu_imagem" {
  description = "Imagem de onde a máquina com GPU nasce. O padrão é a família da nossa imagem base, que serve em qualquer zona."
  type        = string
  default     = "projects/sanduleak-exemplo/global/images/family/poc-base"
  nullable    = false
}

variable "maquina_gpu_zona" {
  description = "Zona em que a máquina com GPU é criada. Precisa estar na região da rede. Só vale na criação: o ligar-maquina.sh tenta uma zona por vez até achar placa."
  type        = string
  default     = "us-central1-b"
  nullable    = false
}

variable "maquina_gpu_prazo_minutos" {
  description = "Prazo de vida da máquina com GPU, em minutos. Ao fim do prazo ela para sozinha. Não existe máquina sem prazo."
  type        = number
  default     = 105
  nullable    = false

  validation {
    condition = (
      var.maquina_gpu_prazo_minutos == floor(var.maquina_gpu_prazo_minutos)
      && var.maquina_gpu_prazo_minutos >= 10
      && var.maquina_gpu_prazo_minutos <= 480
    )
    error_message = "O prazo de vida precisa ser um número inteiro de minutos entre 10 e 480 (8 horas)."
  }
}

variable "maquina_gpu_disco_gb" {
  description = "Tamanho do disco de inicialização da máquina com GPU, em GB."
  type        = number
  default     = 100
  nullable    = false

  validation {
    condition     = var.maquina_gpu_disco_gb >= 50 && var.maquina_gpu_disco_gb <= 500
    error_message = "O disco precisa ter entre 50 e 500 GB."
  }
}

# Teste do módulo de ingestão na nuvem (etapa 2)

variable "teste_modulo_ligado" {
  description = "Cria as duas regras de firewall (telas-para-caixa-8090 e telas-para-leitura-8100) e os dois segredos do teste do módulo de ingestão na nuvem. Desligado por padrão: sem ela, nada disso existe."
  type        = bool
  default     = false
  nullable    = false
}
