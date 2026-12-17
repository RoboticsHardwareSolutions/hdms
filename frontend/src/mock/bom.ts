/**
 * Mock 100% BOM tree — the acceptance scenario of REQ.md §14 (steps 5, 7, 8, 10).
 * Used only by the tree-table demo; the real configurator (§7.4) replaces it in MVP-2.
 */
export type BomSource = 'MCAD' | 'ECAD_QET' | 'ECAD_ALTIUM' | 'MANUAL'
export type MergeRule = 'MAX' | 'MCAD' | 'ECAD' | 'SUM'

export interface BomNode {
  id: string
  /** own SKU `xxY.zz.nnnnn` (for items) … */
  sku?: string
  /** … or MPN (for catalog components) */
  mpn?: string
  name: string
  qty: number
  uom: string
  source: BomSource
  refDes: string[]
  /** applicability rule (product lines of P), e.g. `WINTER_PACK and not CHIP_V2` */
  rule?: string
  /** explicit merge rule (REQ-REC-05) */
  mergeRule?: MergeRule
  warnings: string[]
  children?: BomNode[]
}

export const bomTree: BomNode[] = [
  {
    id: 'GAP.A1.00001',
    sku: 'GAP.A1.00001',
    name: 'Изделие (продукт)',
    qty: 1,
    uom: 'шт',
    source: 'MANUAL',
    refDes: [],
    warnings: [],
    children: [
      {
        id: 'GAA.GF.00534',
        sku: 'GAA.GF.00534',
        name: 'Рама в сборе',
        qty: 1,
        uom: 'шт',
        source: 'MANUAL',
        refDes: [],
        warnings: [],
        children: [
          { id: 'GAD.32.00002', sku: 'GAD.32.00002', name: 'Кронштейн', qty: 4, uom: 'шт', source: 'MCAD', refDes: [], warnings: [] },
          { id: '17HS4401-mcad', mpn: '17HS4401', name: 'Двигатель шаговый NEMA17', qty: 2, uom: 'шт', source: 'MCAD', refDes: ['M1', 'M2'], mergeRule: 'MAX', warnings: [] },
          { id: 'DIN 912 M3x10 A2', mpn: 'DIN 912 M3x10 A2', name: 'Винт DIN 912 M3x10 A2', qty: 16, uom: 'шт', source: 'MCAD', refDes: [], warnings: [] },
          { id: 'ПуГВ-mcad', mpn: 'Провод ПуГВ 0,75', name: 'Провод ПуГВ 0,75', qty: 5, uom: 'м', source: 'MCAD', refDes: [], mergeRule: 'SUM', warnings: [] },
        ],
      },
      {
        id: 'GAE.AV.00001',
        sku: 'GAE.AV.00001',
        name: 'Схема электрическая принципиальная',
        qty: 1,
        uom: 'шт',
        source: 'MANUAL',
        refDes: [],
        warnings: [],
        children: [
          { id: '17HS4401-qet', mpn: '17HS4401', name: 'Двигатель шаговый NEMA17', qty: 2, uom: 'шт', source: 'ECAD_QET', refDes: [], mergeRule: 'MAX', warnings: [] },
          { id: 'ПуГВ-qet', mpn: 'Провод ПуГВ 0,75', name: 'Провод ПуГВ 0,75', qty: 50, uom: 'м', source: 'ECAD_QET', refDes: [], mergeRule: 'SUM', warnings: [] },
        ],
      },
      {
        id: 'GAB.ZY.10000',
        sku: 'GAB.ZY.10000',
        name: 'Плата управления',
        qty: 1,
        uom: 'шт',
        source: 'MANUAL',
        refDes: [],
        rule: 'WINTER_PACK and not CHIP_V2',
        warnings: [],
        children: [
          { id: 'RC0603FR-0710KL', mpn: 'RC0603FR-0710KL', name: 'Резистор 10 кОм 0603', qty: 3, uom: 'шт', source: 'ECAD_ALTIUM', refDes: ['R1', 'R2', 'R5'], warnings: [] },
        ],
      },
    ],
  },
]
