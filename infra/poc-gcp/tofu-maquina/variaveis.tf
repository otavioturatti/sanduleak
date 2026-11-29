# Variáveis de UMA máquina com GPU. Cada máquina é um estado separado.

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
  description = "Região da rede e da máquina."
  type        = string
  default     = "us-central1"
  nullable    = false
}

variable "nome" {
  description = "Nome da máquina. Também dá nome ao arquivo de estado dela."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[a-z]([-a-z0-9]{0,40}[a-z0-9])?$", var.nome))
    error_message = "Nome inválido: use letras minúsculas, números e hífen, começando por letra."
  }
}

variable "tipo" {
  description = "Tipo da máquina. O tipo já traz a placa: g2-standard-4 = uma L4; a2-highgpu-1g = uma A100 de 40 GB."
  type        = string
  default     = "g2-standard-4"
  nullable    = false
}

variable "zona" {
  description = "Zona em que a máquina é criada. Só vale na criação: o maquina.sh tenta uma zona por vez até achar placa."
  type        = string
  nullable    = false
}

variable "imagem" {
  description = "Imagem de onde a máquina nasce. O padrão é a família da nossa imagem base."
  type        = string
  default     = "projects/sanduleak-exemplo/global/images/family/poc-base"
  nullable    = false
}

variable "prazo_minutos" {
  description = "Prazo de vida, em minutos. Ao fim do prazo a máquina para sozinha. Não existe máquina sem prazo."
  type        = number
  default     = 105
  nullable    = false

  validation {
    condition = (
      var.prazo_minutos == floor(var.prazo_minutos)
      && var.prazo_minutos >= 10
      && var.prazo_minutos <= 480
    )
    error_message = "O prazo de vida precisa ser um número inteiro de minutos entre 10 e 480 (8 horas)."
  }
}

variable "disco_gb" {
  description = "Tamanho do disco, em GB. No disco pd-ssd a velocidade de leitura cresce com o tamanho."
  type        = number
  default     = 250
  nullable    = false

  validation {
    condition     = var.disco_gb >= 100 && var.disco_gb <= 500
    error_message = "O disco precisa ter entre 100 GB (tamanho da imagem base) e 500 GB."
  }
}

variable "disco_tipo" {
  description = "Tipo do disco. A máquina é apagada no fim da sessão, então o disco só custa enquanto ela existe."
  type        = string
  default     = "pd-ssd"
  nullable    = false

  validation {
    condition     = contains(["pd-ssd", "pd-balanced"], var.disco_tipo)
    error_message = "Tipo de disco aceito: pd-ssd ou pd-balanced."
  }
}

variable "virtualizacao_aninhada" {
  description = "Liga a virtualização aninhada (KVM dentro da máquina). Só para o teste da caixa isolada, que sobe máquinas virtuais leves dentro da máquina. Desligada por padrão: sem ela, o plano das máquinas com GPU fica igual ao de antes."
  type        = bool
  default     = false
  nullable    = false
}

variable "fila" {
  description = "Fila de tarefas desta máquina. Vazio usa a fila geral (tarefas/). Com nome, usa tarefas/<fila>/, feitas/<fila>/ e saidas/<fila>/."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = can(regex("^[a-z0-9-]{0,30}$", var.fila))
    error_message = "Fila inválida: só letras minúsculas, números e hífen, com até 30 caracteres."
  }
}

# Vazia por padrão: sem etiqueta, o plano das outras máquinas não muda. As
# regras de firewall que usam estas etiquetas só existem com a variável
# teste_modulo_ligado do código principal. "modelo" fica de fora de propósito:
# a regra modelo-nega-saida cortaria o acesso privado ao Google, e a máquina
# recebe as tarefas pelo depósito.
#
# No máximo uma etiqueta por máquina (decisão R35): uma máquina "caixa" que
# também fosse "telas" alcançaria a leitura, e caixa e leitura nunca se falam.
variable "etiquetas" {
  description = "Etiquetas de rede da máquina. Só as do teste do módulo: telas, caixa e leitura."
  type        = list(string)
  default     = []
  nullable    = false

  validation {
    condition     = alltrue([for e in var.etiquetas : contains(["telas", "caixa", "leitura"], e)])
    error_message = "Etiqueta recusada: use só telas, caixa ou leitura."
  }

  validation {
    condition     = length(var.etiquetas) <= 1
    error_message = "Etiqueta recusada: no máximo uma etiqueta por máquina (telas, caixa ou leitura)."
  }
}
