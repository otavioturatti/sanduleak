# O que existe no projeto mas NÃO é gerenciado por este código.
#
# Passos manuais de partida, feitos no console por quem administra o
# faturamento (a conta poc-operador não tem permissão para eles):
#   1. criar o projeto sanduleak-exemplo;
#   2. ligar o projeto à conta de faturamento;
#   3. criar o orçamento, só deste projeto, contando antes dos créditos;
#   4. criar o tópico Pub/Sub orcamento-poc e ligá-lo ao orçamento;
#   5. criar a conta de serviço poc-operador, com papel de dono só neste
#      projeto, e a chave dela, guardada em C:/.sanduleak-poc/.
#
# Aqui o código só lê o que precisa desses itens, por fontes de dados.

# Confere quem está autenticado. Se a credencial não for a da poc-operador, o
# plano falha antes de propor qualquer mudança.
data "google_client_openid_userinfo" "operador" {
  lifecycle {
    postcondition {
      condition     = self.email == "poc-operador@${var.projeto}.iam.gserviceaccount.com"
      error_message = "Identidade recusada: o OpenTofu precisa rodar com a conta poc-operador. Use o envoltório tofu-poc.sh."
    }
  }
}

# Tópico que recebe os avisos do orçamento. Criado à mão junto com o orçamento.
data "google_pubsub_topic" "orcamento" {
  project = var.projeto
  name    = "orcamento-poc"

  lifecycle {
    postcondition {
      condition     = try(self.id, "") != ""
      error_message = "O tópico orcamento-poc não existe. Ele é um passo manual de partida (ver o topo deste arquivo)."
    }
  }
}
