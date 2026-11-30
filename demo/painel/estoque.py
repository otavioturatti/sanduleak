"""Estoque de acessos prontos da demonstração, gravado em JSON por troca atômica."""
import json
import os
import secrets
import threading
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Acesso:
    mae_email: str
    mae_celular: str
    prof_email: str
    prof_celular: str
    crianca_id: str
    criado_em: float
    escola_email: str = ""
    escola_celular: str = ""


class Estoque:
    def __init__(self, arquivo):
        self.arquivo = Path(arquivo)
        self._trava = threading.Lock()
        self._dados = {"livres": [], "reservados": {}}
        if self.arquivo.is_file():
            self._dados = json.loads(self.arquivo.read_text(encoding="utf-8"))

    def _gravar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.arquivo.with_name(self.arquivo.name + ".novo")
        temporario.write_text(json.dumps(self._dados, ensure_ascii=False), encoding="utf-8")
        os.replace(temporario, self.arquivo)

    def guardar(self, acesso):
        with self._trava:
            self._dados["livres"].append(asdict(acesso))
            self._gravar()

    def reservar(self):
        with self._trava:
            if not self._dados["livres"]:
                return None
            acesso = self._dados["livres"].pop(0)
            token = secrets.token_urlsafe(24)
            self._dados["reservados"][token] = acesso
            self._gravar()
            return token, Acesso(**acesso)

    def buscar(self, token):
        with self._trava:
            acesso = self._dados["reservados"].get(token)
            return Acesso(**acesso) if acesso else None

    def livres(self):
        with self._trava:
            return len(self._dados["livres"])
