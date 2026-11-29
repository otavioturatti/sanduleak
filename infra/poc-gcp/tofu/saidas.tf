# Saídas para conferência rápida depois de um plano ou de uma aplicação.

output "conta_operador" {
  description = "Conta com que o OpenTofu está autenticado."
  value       = data.google_client_openid_userinfo.operador.email
}

output "nat_preparo_ligado" {
  description = "Se o NAT da sub-preparo existe."
  value       = var.nat_preparo_ligado
}

output "maquina_gpu" {
  description = "Máquina com GPU, quando ligada."
  value = var.maquina_gpu_ligada ? {
    nome          = google_compute_instance.gpu[0].name
    zona          = google_compute_instance.gpu[0].zone
    tipo          = google_compute_instance.gpu[0].machine_type
    ip_interno    = google_compute_instance.gpu[0].network_interface[0].network_ip
    prazo_minutos = var.maquina_gpu_prazo_minutos
  } : null
}

output "funcao_corte" {
  description = "Nome e estado da função de corte automático."
  value = {
    nome   = google_cloudfunctions2_function.corte.name
    estado = google_cloudfunctions2_function.corte.state
  }
}
