/**
 * Marca Kairos: letreiro "kairos" (Poppins Medium) com a gota dourada no lugar do pingo do "i",
 * a gota é o instante decisivo, o kairos. Cores: Tinta #16171B, Instante #D9A23F, Papel #F4EFE6.
 * As formas foram tiradas da fonte e ficam aqui como caminhos (não dependem da fonte instalada).
 * Os mesmos desenhos estão em /marca (SVG e PNG) e em public/favicon.svg e public/icones.
 */
const LETREIRO = "M293 -275 547 0H393L189 -237V0H75V-740H189V-310L389 -551H547Z M863 -560Q928 -560 976.5 -534.5Q1025 -509 1054 -471V-551H1169V0H1054V-82Q1025 -43 975.0 -17.0Q925 9 861 9Q790 9 731.0 -27.5Q672 -64 637.5 -129.5Q603 -195 603 -278Q603 -361 637.5 -425.0Q672 -489 731.5 -524.5Q791 -560 863 -560ZM887 -461Q843 -461 805.0 -439.5Q767 -418 743.5 -376.5Q720 -335 720 -278Q720 -221 743.5 -178.0Q767 -135 805.5 -112.5Q844 -90 887 -90Q931 -90 969.0 -112.0Q1007 -134 1030.5 -176.5Q1054 -219 1054 -276Q1054 -333 1030.5 -375.0Q1007 -417 969.0 -439.0Q931 -461 887 -461Z M1445 -551V0H1331V-551Z M1886 -560V-442H1857Q1790 -442 1755.5 -408.0Q1721 -374 1721 -290V0H1607V-551H1721V-471Q1746 -513 1787.5 -536.5Q1829 -560 1886 -560Z M1966 -276Q1966 -360 2003.0 -425.0Q2040 -490 2104.0 -525.0Q2168 -560 2247 -560Q2326 -560 2390.0 -525.0Q2454 -490 2491.0 -425.0Q2528 -360 2528 -276Q2528 -192 2490.0 -127.0Q2452 -62 2386.5 -26.5Q2321 9 2242 9Q2164 9 2101.0 -26.5Q2038 -62 2002.0 -126.5Q1966 -191 1966 -276ZM2411 -276Q2411 -336 2388.0 -377.5Q2365 -419 2327.0 -440.0Q2289 -461 2245 -461Q2201 -461 2163.5 -440.0Q2126 -419 2104.0 -377.5Q2082 -336 2082 -276Q2082 -187 2127.5 -138.5Q2173 -90 2242 -90Q2286 -90 2324.5 -111.0Q2363 -132 2387.0 -174.0Q2411 -216 2411 -276Z M2623 -169H2741Q2744 -134 2774.5 -110.5Q2805 -87 2851 -87Q2899 -87 2925.5 -105.5Q2952 -124 2952 -153Q2952 -184 2922.5 -199.0Q2893 -214 2829 -232Q2767 -249 2728.0 -265.0Q2689 -281 2660.5 -314.0Q2632 -347 2632 -401Q2632 -445 2658.0 -481.5Q2684 -518 2732.5 -539.0Q2781 -560 2844 -560Q2938 -560 2995.5 -512.5Q3053 -465 3057 -383H2943Q2940 -420 2913.0 -442.0Q2886 -464 2840 -464Q2795 -464 2771.0 -447.0Q2747 -430 2747 -402Q2747 -380 2763.0 -365.0Q2779 -350 2802.0 -341.5Q2825 -333 2870 -320Q2930 -304 2968.5 -287.5Q3007 -271 3035.0 -239.0Q3063 -207 3064 -154Q3064 -107 3038.0 -70.0Q3012 -33 2964.5 -12.0Q2917 9 2853 9Q2788 9 2736.5 -14.5Q2685 -38 2655.0 -78.5Q2625 -119 2623 -169Z"
const GOTA_LETREIRO = "M1388.0 -854.2C1410.8 -794.9 1479.2 -763.0 1479.2 -708.3A91.2 91.2 0 0 1 1296.8 -708.3C1296.8 -763.0 1365.2 -794.9 1388.0 -854.2Z"
/** gota num quadro 100×100: ponta em y=19, fundo em y=71 */
const GOTA = "M50.0 19.0C55.0 32.0 70.0 39.0 70.0 51.0A20.0 20.0 0 0 1 30.0 51.0C30.0 39.0 45.0 32.0 50.0 19.0Z"
const K = "M293 -275 547 0H393L189 -237V0H75V-740H189V-310L389 -551H547Z"

/**
 * Símbolo: a gota dourada num quadrado arredondado cor de tinta (o mesmo do favicon).
 * No escuro o quadrado clareia um pouco para não sumir no fundo (--logo-fundo, em estilos/global.css).
 */
export function Simbolo({ tamanho = 32 }: { tamanho?: number }) {
  return (
    <svg className="simbolo-marca" width={tamanho} height={tamanho} viewBox="0 0 100 100" role="img" aria-label="Kairos">
      <rect width="100" height="100" rx="24" style={{ fill: "var(--logo-fundo, #16171B)" }} />
      <g transform="translate(50 55) scale(0.8) translate(-50 -45)"><path d={GOTA} style={{ fill: "var(--logo-gota, #D9A23F)" }} /></g>
    </svg>
  )
}

/** Ícone do app: "k" branco + gotinha dourada no quadrado cor de tinta (o mesmo do app instalado). */
export function IconeApp({ tamanho = 40 }: { tamanho?: number }) {
  const s = 0.062, kw = 472 * s, kh = 740 * s, gw = 12, total = kw + 3 + gw
  const x0 = 50 - total / 2 - 75 * s, base = 50 + kh / 2, gx = 50 - total / 2 + kw + 3 + gw / 2
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 100 100" role="img" aria-label="Kairos">
      <rect width="100" height="100" rx="24" fill="#16171B" />
      <path fill="#FFFFFF" transform={`translate(${x0} ${base}) scale(${s})`} d={K} />
      <g transform={`translate(${gx} ${base - 52 * 0.3}) scale(0.3) translate(-50 -19)`}><path fill="#D9A23F" d={GOTA} /></g>
    </svg>
  )
}

/** Nome por extenso: o letreiro "kairos" na cor do texto, com a gota dourada. `altura` em px. */
export function NomeMarca({ altura = 18 }: { altura?: number }) {
  return (
    <svg className="nome-marca" height={altura} width={(altura * 3112) / 864} viewBox="0 -864 3112 864" role="img" aria-label="Kairos">
      <path d={LETREIRO} fill="currentColor" />
      <path d={GOTA_LETREIRO} style={{ fill: "var(--logo-gota, #D9A23F)" }} />
    </svg>
  )
}
