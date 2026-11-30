import type { ReactNode } from 'react'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useFioDaCasa } from '../../moldura/topoDaCasa.ts'
import { Fio, FioItem, Folha } from '../../ui/index.ts'
import css from './exames.module.css'

export interface PropsDaFolhaNoFio {
  /** O que fica acima do fio: o cabeçalho da tela. */
  cabecalho?: ReactNode
  titulo: string
  /** h3 quando o cabeçalho já tem o h2 da tela; h2 quando não tem. */
  nivel: 'h2' | 'h3'
  /** A folha fala de uma falha: o leitor de tela ouve na hora. */
  alerta?: boolean
  children?: ReactNode
}

/**
 * O fio desce reto da pipa até um ponto vazado, com uma folha pendurada: Exames ainda vazio (vazio-c) ou o endereço
 * de um exame que não existe. A busca que falhou é a de todas as telas (moldura/FalhaNaBusca.tsx).
 */
export function FolhaNoFio({ cabecalho, titulo, nivel: Titulo, alerta, children }: PropsDaFolhaNoFio) {
  const { x } = useFioDaCasa()
  const telefone = useArranjo() === 'telefone'
  return (
    <div className={css.tela}>
      {cabecalho}
      <div className={css.antesDoFio} />
      <Fio x={x} py={telefone ? 34 : 38} className={css.fioReto}>
        <FioItem estado="futuro" fim className={css.itemReto}>
          <Folha className={css.folhaVazia} role={alerta ? 'alert' : undefined}>
            <Titulo className={css.redonda}>{titulo}</Titulo>
            {children}
          </Folha>
        </FioItem>
      </Fio>
    </div>
  )
}
