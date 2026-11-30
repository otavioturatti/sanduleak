// As palavras de baixar com o código do dia (maquetes/40-exames.html, baixar-c e baixar-t), as mesmas em todo
// lugar que baixa: o laudo em Exames, a cópia no registro, a linha do tempo em PDF.
export const BAIXAR = {
  tituloDoLaudo: (data: string) => `Baixar o laudo de ${data}`,
  mandamosAgora: 'Mandamos agora um código de 6 números por SMS para o celular da sua conta. Ele vale por 10 minutos.',
  mandamos: 'Mandamos um código de 6 números por SMS para o celular da sua conta. Ele vale por 10 minutos.',
  naoMandou: 'Não deu para mandar o SMS agora.',
  rotulo: 'Código do SMS',
  confirmar: 'Confirmar e baixar',
  baixando: 'Baixando',
  conferindo: 'Conferindo',
  mandando: 'Mandando',
  outro: 'Mandar outro código',
  hojeNaoPede: 'Neste aparelho, os downloads de hoje não pedem o código de novo.',
  registro: 'Cada download fica no registro de acessos que a família vê, com o seu nome e a hora.',
  cincoErros: 'Depois de 5 erros, o código para de valer, e um novo só sai 10 minutos depois.',
  esgotadoTitulo: 'O código parou de valer depois de 5 erros.',
  esgotado: 'Espere 10 minutos e peça outro código.',
  muitosContexto: 'Entrar e pedir código contam juntos. Ver o laudo continua liberado.',
  pedirDeNovo: 'Pedir o código de novo',
  baixadoTitulo: 'Laudo baixado.',
  baixado: 'O download ficou no registro de acessos que a família vê.',
  /** A frase no lugar do botão, depois que o arquivo foi entregue ao navegador. */
  baixadoAs: (hora: string) => `Baixado às ${hora}.`,
  cancelar: 'Cancelar',
  cancelarLeitor: 'Cancelar o download',
  fecharLeitor: 'Fechar o aviso de download',
} as const
