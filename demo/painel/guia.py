"""O guia da demonstração: os passos de cada papel, em linguagem simples, para seguir com o aplicativo aberto.

Os passos saem do roteiro de teste (demo/producao/como-testar/pt.md, partes 3, 4 e 5), sem seletor nem tempo
medido. As caixas "feito" e a opinião ficam por conta do paginas/guia.js, que guarda tudo só no navegador.
"""
import html

LAUDOS = object()  # no lugar de um parágrafo: a lista dos laudos fictícios para baixar

PAPEIS = {
    "mae": {
        "titulo": "Guia da mãe",
        "como": "mãe",
        "apresentacao": "Você entra como a mãe da Aurora, uma criança fictícia que já tem dois laudos de exames "
                        "no histórico. Siga os passos com o aplicativo aberto em outra aba.",
        "passos": [
            ("Veja a linha do tempo", [
                'O aplicativo abre na linha do tempo da Aurora. Ela mostra dois laudos de exames, cada um com a '
                'marca "Conferido", e o cartão "Sobre a criança".']),
            ("Abra Exames", [
                'No alto da tela, toque em "Exames". Aparece a lista dos exames que já têm mais de um valor.']),
            ("Abra o gráfico de um exame", [
                'Toque no nome de um exame, por exemplo "Colesterol HDL". O gráfico leva alguns segundos para '
                'aparecer. Ele mostra os valores ao longo do tempo e a referência impressa em cada laudo.',
                'Para voltar, toque em "Voltar para todos os exames".']),
            ("Envie um laudo de exemplo", [
                "Baixe um destes laudos fictícios. A demonstração só lê estes: outro PDF é recusado.",
                LAUDOS,
                'No aplicativo, toque em "Linha do tempo" e depois em "Enviar documento". Toque em "Escolher PDF", '
                'escolha o laudo que você baixou e toque em "Enviar".',
                "A leitura pode levar até um minuto. Espere sem tocar de novo."]),
            ("Confira os valores em dúvida", [
                "O aplicativo mostra, um por vez, só os valores em que o leitor ficou em dúvida. Os outros "
                "entram direto.",
                'Decida cada um com os botões da tela, por exemplo "Guardar sem gráfico". O próximo abre '
                'sozinho.']),
            ("Confirme o laudo", [
                'Quando não faltar nenhuma decisão, toque em "Confirmar laudo". Em alguns segundos a tela mostra '
                '"Laudo conferido".']),
            ("Veja o ponto novo no gráfico", [
                'Toque em "Ver em Exames" e abra "Hemoglobina". O gráfico tem agora um valor a mais: o do laudo '
                'que você enviou.']),
        ],
    },
    "profissional": {
        "titulo": "Guia da profissional",
        "como": "profissional",
        "apresentacao": "Você entra como uma profissional de saúde convidada pela família da Aurora, uma criança "
                        "fictícia. Siga os passos com o aplicativo aberto em outra aba.",
        "passos": [
            ("Veja a linha do tempo", [
                'O alto da tela mostra "Profissional da demonstração". A linha do tempo traz os dois laudos do '
                'histórico, como "Enviado por você", e o cartão "Sobre a criança".',
                'O que a família envia aparece nesta mesma linha, como "Enviado pela família". Cada entrada pelo '
                'botão acima abre um acesso separado, então o laudo que você enviou no guia da mãe não aparece '
                'aqui.']),
            ("Abra Exames", [
                'Toque em "Exames", no alto da tela. A lista mostra os exames que já têm mais de um valor.']),
            ("Abra o gráfico de um exame", [
                'Toque no nome de um exame, por exemplo "Colesterol HDL". O gráfico leva alguns segundos para '
                'aparecer. Ele mostra os valores ao longo do tempo e a referência impressa em cada laudo.',
                "O aplicativo mostra os valores e não diz se um valor é bom ou ruim."]),
        ],
    },
    "escola": {
        "titulo": "Guia da escola",
        "como": "escola",
        "apresentacao": "Você entra como a escola da Aurora, uma criança fictícia. A escola vê o cartão da "
                        "criança e os avisos de quem a acompanha. Siga os passos com o aplicativo aberto em outra "
                        "aba.",
        "passos": [
            ("Leia o aviso da profissional e marque ciente", [
                'O aplicativo abre na página da escola, e o alto da tela mostra "Escola da demonstração". Leia o '
                '"Aviso de profissional" e toque em "Marcar ciente".']),
            ('Leia o cartão "Sobre a criança"', [
                'O cartão "Sobre a criança" foi escrito pela família: como a criança entende melhor, o que a '
                'agita e o que a acalma.']),
            ("Escreva uma observação", [
                'Em "As observações que você escreveu", toque em "Nova observação" e registre algo que teria '
                'notado na sala. Escreva só coisa inventada.']),
            ("Repare no que a escola não vê", [
                'No alto da tela só existe "Sair": não há "Exames" nem "Enviar documento". A escola não vê exames, '
                'nem pelo endereço direto.']),
        ],
    },
}


def _passo(numero, titulo, paragrafos, laudos):
    linhas = [f'      <li class="passo">', f"        <h3>{html.escape(titulo)}</h3>"]
    for paragrafo in paragrafos:
        if paragrafo is LAUDOS:
            linhas.append('        <ul class="laudos">')
            linhas += [f'          <li><a href="/demo/laudos/{html.escape(nome)}">{html.escape(nome)}</a></li>'
                       for nome in sorted(laudos)]
            linhas.append("        </ul>")
        else:
            linhas.append(f"        <p>{html.escape(paragrafo)}</p>")
    linhas.append(f'        <label class="feito"><input type="checkbox" data-passo="{numero}"> Feito</label>')
    linhas.append("      </li>")
    return "\n".join(linhas)


def pagina(papel, laudos):
    """Os valores do modelo paginas/guia.html para o papel, ou None quando o papel não existe."""
    guia = PAPEIS.get(papel)
    if guia is None:
        return None
    passos = "\n".join(_passo(n, titulo, paragrafos, laudos)
                       for n, (titulo, paragrafos) in enumerate(guia["passos"], start=1))
    return {"papel": papel, "titulo": html.escape(guia["titulo"]), "como": html.escape(guia["como"]),
            "apresentacao": html.escape(guia["apresentacao"]), "passos": passos}
