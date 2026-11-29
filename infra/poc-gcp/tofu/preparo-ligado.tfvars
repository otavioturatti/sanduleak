# Valores para uma sessão de preparo: liga o NAT da sub-preparo e a máquina com GPU.
#
# Uso: ./tofu-poc.sh plan -var-file=preparo-ligado.tfvars
#
# Sem este arquivo, os dois ficam desligados (o padrão das variáveis). Se eles
# existirem na nuvem e o arquivo for esquecido, o plano propõe apagá-los.

nat_preparo_ligado        = true
maquina_gpu_ligada        = true
maquina_gpu_nome          = "preparo-l4"
maquina_gpu_tipo          = "g2-standard-4"
maquina_gpu_zona          = "us-central1-b"
maquina_gpu_prazo_minutos = 105
