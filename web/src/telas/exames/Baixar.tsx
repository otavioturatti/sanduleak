// Baixar o laudo em Exames: o que o balão do valor (computador) ou a folha do ponto (telefone) mostra enquanto a
// pessoa baixa (maquetes/40-exames.html, baixar-c, baixar-erro-c, baixar-travado-c, muitos-pedidos-c e baixar-t).
// A conversa do código do dia é a de todo download (moldura/Baixar.tsx).
import { useEffect, useRef, type ReactNode } from 'react'
import type { ControleDoBaixar } from '../../moldura/Baixar.tsx'
import { BAIXAR } from '../../textos/baixar.ts'
import { ACOES } from '../../textos/comuns.ts'
import { ERROS_POR_CODIGO, ERROS_POR_TIPO, textoDoErro } from '../../textos/erros.ts'
import { Botao, CampoDeCodigo, LinkBotao } from '../../ui/index.ts'
import css from './grafico.module.css'
import { GRAFICO } from './textos.ts'

export interface PropsDoBaixar {
  controle: ControleDoBaixar
  /** A data da coleta do laudo, como aparece ("12/08/2024"). */
  data: string
  /** Para onde "Ver o laudo" leva; nulo quando quem usa não pode ver o laudo. */
  laudo: string | null
  telefone: boolean
  idDoTitulo: string
  /** Fecha o download e volta ao valor. */
  aoVoltar: () => void
}

/** O que o balão (computador) ou a folha de baixo (telefone) mostra enquanto a pessoa baixa o laudo. */
export function ConteudoDoBaixar({ controle, data, laudo, telefone, idDoTitulo, aoVoltar }: PropsDoBaixar) {
  const { fase } = controle
  const campo = useRef<HTMLInputElement | null>(null)
  const aviso = useRef<HTMLDivElement | null>(null)
  const noCodigo = fase === 'codigo' || fase === 'baixando'
  const errou = controle.errou

  // O campo recebe o foco quando o SMS sai e de novo depois de um código errado. No telefone, o aviso de download
  // parado recebe o foco (no computador, o balão inteiro recebe).
  useEffect(() => {
    if (fase === 'codigo') campo.current?.focus()
    else if (telefone && (fase === 'travado' || fase === 'muitos' || fase === 'falha')) aviso.current?.focus()
  }, [fase, errou, telefone])

  const fechar = noCodigo ? BAIXAR.cancelar : ACOES.fechar
  const titulo = (
    <h3 className={css.redonda} id={idDoTitulo}>
      {BAIXAR.tituloDoLaudo(data)}
    </h3>
  )
  const topo = telefone ? (
    titulo
  ) : (
    <div className={css.bTopo}>
      {titulo}
      <Botao variante="neutro" onClick={aoVoltar} aria-label={noCodigo ? BAIXAR.cancelarLeitor : BAIXAR.fecharLeitor}>
        {fechar}
      </Botao>
    </div>
  )
  const verOLaudo = (variante: 'contorno' | 'neutro', alto: boolean): ReactNode =>
    laudo ? (
      <LinkBotao to={laudo} variante={variante} alto={alto}>
        {GRAFICO.verOLaudo}
      </LinkBotao>
    ) : null
  const fecharNoTelefone = telefone ? (
    <Botao variante="neutro" alto onClick={aoVoltar} aria-label={noCodigo ? BAIXAR.cancelarLeitor : BAIXAR.fecharLeitor}>
      {fechar}
    </Botao>
  ) : null

  if (noCodigo) {
    const erroDoCampo = controle.esgotado ? (
      <>
        <strong>{BAIXAR.esgotadoTitulo}</strong> {BAIXAR.esgotado}
      </>
    ) : errou ? (
      <>
        <strong>{ERROS_POR_CODIGO.codigo_invalido.titulo}.</strong> {BAIXAR.cincoErros}
      </>
    ) : undefined
    const confirmar = (
      <Botao
        type="submit"
        cheio={telefone}
        alto={telefone}
        carregando={fase === 'baixando'}
        textoCarregando={BAIXAR.baixando}
        disabled={controle.esgotado}
      >
        {BAIXAR.confirmar}
      </Botao>
    )
    const outro = (
      <button type="button" className={css.linkish} onClick={controle.pedirOutro} disabled={controle.esgotado}>
        {BAIXAR.outro}
      </button>
    )
    return (
      <form
        className={css.baixar}
        onSubmit={(evento) => {
          evento.preventDefault()
          controle.confirmar()
        }}
      >
        {topo}
        <p className={css.bTexto}>{controle.agora ? BAIXAR.mandamosAgora : BAIXAR.mandamos}</p>
        <CampoDeCodigo
          ref={campo}
          className={css.bCampo}
          rotulo={BAIXAR.rotulo}
          valor={controle.codigo}
          aoMudar={controle.setCodigo}
          largura={telefone ? '100%' : 150}
          enterKeyHint="done"
          erro={erroDoCampo}
          aoLado={
            telefone ? undefined : (
              <>
                {confirmar}
                {outro}
              </>
            )
          }
        />
        {telefone ? (
          <>
            <div className={css.confirmarNoTelefone}>{confirmar}</div>
            <div className={css.btPe}>
              {outro}
              {fecharNoTelefone}
            </div>
          </>
        ) : null}
        {erroDoCampo ? null : <p className={css.meta}>{telefone ? BAIXAR.hojeNaoPede : `${BAIXAR.hojeNaoPede} ${BAIXAR.registro}`}</p>}
      </form>
    )
  }

  if (fase === 'travado' || fase === 'muitos' || fase === 'falha') {
    const texto =
      fase === 'travado' ? ERROS_POR_CODIGO.downloads_travados : fase === 'muitos' ? ERROS_POR_TIPO.limite : textoDoErro(controle.falha)
    return (
      <div className={css.baixar} ref={aviso} tabIndex={-1}>
        {topo}
        <p className={css.bErro} role="alert">
          <strong>{texto.titulo}.</strong>
        </p>
        <p className={css.bTexto}>
          {texto.oQueFazer}
          {fase === 'muitos' ? ` ${BAIXAR.muitosContexto}` : ''}
        </p>
        <div className={telefone ? css.fpAcoes : css.bAcoes}>
          {fase === 'travado' ? verOLaudo('contorno', telefone) : null}
          {fase === 'muitos' ? (
            <>
              <Botao variante="contorno" alto={telefone} onClick={controle.pedirOutro}>
                {BAIXAR.pedirDeNovo}
              </Botao>
              {verOLaudo('neutro', telefone)}
            </>
          ) : null}
          {fase === 'falha' && controle.oQue ? (
            <Botao variante="contorno" alto={telefone} onClick={() => controle.oQue && controle.comecar(controle.oQue)}>
              {ACOES.tentarDeNovo}
            </Botao>
          ) : null}
          {fecharNoTelefone}
        </div>
      </div>
    )
  }
  return null
}
