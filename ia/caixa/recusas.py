"""Motivos de recusa da caixa e a exceção que os carrega."""

MOTIVOS: tuple[str, ...] = (
    "tipo_nao_aceito",
    "grande_demais",
    "senha_de_abertura",
    "paginas_demais",
    "pagina_grande_demais",
    "tempo_esgotado",
    "memoria_esgotada",
    "nao_abriu",
)


class Recusa(Exception):
    """Recusa de um documento, sempre com um dos `MOTIVOS`."""

    def __init__(self, motivo: str) -> None:
        if not isinstance(motivo, str) or motivo not in MOTIVOS:
            raise ValueError(f"motivo de recusa desconhecido: {motivo!r}")
        super().__init__(motivo)
        self.motivo = motivo
