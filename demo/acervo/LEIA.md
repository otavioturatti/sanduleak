# Acervo da demonstração

Laudos fictícios de uma criança fictícia, com as leituras que o motor de leitura de verdade gravou neles
(modelo Qwen/Qwen3.5-4B, regras na versão 2, rodada R-20261121-340). Nada aqui é dado real.

- `para-enviar/`: os PDFs. Os do histórico já entram na criança quando o painel prepara um acesso; os outros
  são os que o jurado baixa e envia.
- `laudos/<sha256>/`: o que o simulador devolve para cada PDF (leitura gravada, imagens das páginas e cópia
  limpa).
- `roteiro.json`: qual criança, quais laudos vão para o histórico e quais ficam para o jurado.

Gerado por `escolher_acervo.py` a partir do acervo completo de 96 laudos.
