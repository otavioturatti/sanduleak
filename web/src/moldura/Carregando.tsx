import { useArranjo } from '../estilo/arranjo.ts'
import { CARREGANDO } from '../textos/comuns.ts'
import { CeuInteiro, Fio, FioItem, FioNoCeu, ItemNoCeu } from '../ui/index.ts'
import css from './moldura.module.css'
import { useFioDaCasa } from './topoDaCasa.ts'

export interface PropsDoCarregando {
  /** O que está sendo buscado ("Buscando os registros do Benício"). */
  texto?: string
  /** Antes de saber quem usa: a tela inteira de céu. */
  emTelaCheia?: boolean
}

/**
 * Enquanto os dados não chegam: o fio desce até um ponto, e o ponto pulsa três vezes (maquetes/30-linha-do-tempo,
 * carregando-c). Dentro da casa da criança, o fio é o da tela; antes da conta aberta, é o do céu inteiro.
 */
export function Carregando({ texto, emTelaCheia }: PropsDoCarregando) {
  if (emTelaCheia) {
    return (
      <CeuInteiro titulo={CARREGANDO.abrindo}>
        <FioNoCeu x={0}>
          <ItemNoCeu estado="aceso" fim py={12} className={css.buscandoNoCeu}>
            <p role="status">{texto ?? CARREGANDO.buscando('suas crianças')}</p>
          </ItemNoCeu>
        </FioNoCeu>
      </CeuInteiro>
    )
  }
  return <CarregandoNaCasa texto={texto ?? CARREGANDO.buscando('os registros')} />
}

function CarregandoNaCasa({ texto }: { texto: string }) {
  const { x, recuo } = useFioDaCasa()
  const telefone = useArranjo() === 'telefone'
  return (
    <div className={css.buscando} style={{ paddingTop: telefone ? 16 : 70 }}>
      <Fio x={x}>
        <FioItem estado="aceso" fim py={12} style={{ paddingLeft: recuo }}>
          <p role="status" className={css.textoBuscando}>
            {texto}
          </p>
        </FioItem>
      </Fio>
    </div>
  )
}
