output "maquina" {
  description = "A máquina criada."
  value = {
    nome          = google_compute_instance.maquina.name
    zona          = google_compute_instance.maquina.zone
    tipo          = google_compute_instance.maquina.machine_type
    ip_interno    = google_compute_instance.maquina.network_interface[0].network_ip
    prazo_minutos = var.prazo_minutos
    disco         = "${var.disco_gb} GB ${var.disco_tipo}"
    fila          = var.fila == "" ? "geral" : var.fila
  }
}
