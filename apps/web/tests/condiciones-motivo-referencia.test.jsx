/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-16.
 * CP-03 y CP-04: condiciones específicas de malnutrición y necesidades especiales
 * en la referencia. Decisiones de la reunión de validación de diciembre de 2026.
 */
import { render, screen as pantalla, within } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import FormularioReferencia from '../src/funcionalidades/referencias/FormularioReferencia';
import ListaReferencias from '../src/funcionalidades/referencias/ListaReferencias';

const MALNUTRICION = [
  ['OBESIDAD', 'Obesidad'], ['SOBREPESO', 'Sobrepeso'], ['DESNUTRICION', 'Desnutrición'],
  ['DESNUTRICION_SEVERA', 'Desnutrición severa'], ['BAJO_PESO', 'Bajo peso'],
  ['BAJO_PESO_SEVERO', 'Bajo peso severo'], ['PESO_ALTO', 'Peso alto'],
  ['BAJA_TALLA', 'Baja talla'], ['BAJA_TALLA_SEVERA', 'Baja talla severa']
];
const NECESIDADES = [
  ['SINDROME_DOWN', 'Síndrome de Down'], ['ACONDROPLASIA', 'Acondroplasia'],
  ['PARALISIS_CEREBRAL_INFANTIL', 'Parálisis cerebral infantil'], ['OTRA_NECESIDAD_ESPECIAL', 'Otro']
];
const Opciones = (lista) => lista.map(([code, label]) => ({
  code, label, requiresSpecification: code === 'OTRA_NECESIDAD_ESPECIAL'
}));

const CATALOGOS = {
  attentionRoutes: [{ code: 'NO_INMEDIATA', label: 'No inmediata' }],
  origins: [{ code: 'VIGILANCIA_TAMIZAJE', label: 'Vigilancia y tamizaje' }],
  motives: [
    {
      code: 'CONDICION_MALNUTRICION', label: 'Condición de malnutrición', category: 'CRECIMIENTO', order: 1,
      conditions: { required: true, label: 'Condiciones de malnutrición', options: Opciones(MALNUTRICION) }
    },
    {
      code: 'MALNUTRICION_NECESIDADES_ESPECIALES', label: 'Malnutrición con necesidades especiales',
      category: 'CRECIMIENTO', order: 2,
      conditions: { required: true, label: 'Necesidades especiales', options: Opciones(NECESIDADES) }
    },
    { code: 'EDIN_II_RIESGO_RETRASO_ROJO', label: 'EDIN II: riesgo de retraso (rojo)', category: 'DESARROLLO', order: 3, conditions: null },
    { code: 'FACTOR_RIESGO_INDIVIDUAL', label: 'Factor de riesgo individual', category: 'FACTORES_RIESGO', order: 18 },
    { code: 'FACTOR_RIESGO_HOGAR_FAMILIAR', label: 'Factor de riesgo hogar-familiar', category: 'FACTORES_RIESGO', order: 19 },
    { code: 'FACTOR_RIESGO_COMUNITARIO', label: 'Factor de riesgo comunitario', category: 'FACTORES_RIESGO', order: 20 }
  ],
  riskContext: {
    required: true,
    options: [
      { code: 'FACTORES_IDENTIFICADOS', label: 'Se identificaron factores' },
      { code: 'NINGUNO_IDENTIFICADO', label: 'Ninguno identificado' },
      { code: 'SE_DESCONOCE', label: 'Se desconoce' },
      { code: 'NO_APLICA', label: 'No aplica' }
    ],
    categories: [
      ['INDIVIDUAL', 'FACTOR_RIESGO_INDIVIDUAL', 'Factores de riesgo individuales'],
      ['HOGAR_FAMILIAR', 'FACTOR_RIESGO_HOGAR_FAMILIAR', 'Factores de riesgo del hogar o familiares'],
      ['COMUNITARIO', 'FACTOR_RIESGO_COMUNITARIO', 'Factores de riesgo comunitarios']
    ].map(([code, motiveCode, label]) => ({ code, motiveCode, label, examples: ['Ejemplo'], motiveAvailable: true }))
  }
};

function Montar(extra = {}) {
  const usuario = eventoUsuario.setup();
  const llamadas = [];
  const solicitarApi = jest.fn(async (_base, ruta, opciones = {}) => {
    llamadas.push({ ruta, opciones });
    if (ruta === '/api/references/catalogs') {
      return CATALOGOS;
    }
    if (ruta === '/api/references/drafts') {
      return opciones.metodo === 'PUT' ? { draftId: 5 } : { items: extra.borradores || [] };
    }
    if (ruta.startsWith('/api/institutional/persons/search')) {
      return { result: { items: [{ personId: 'SYN-1100102-09', fullName: 'Persona sintética' }], returned: 1, total: 1 } };
    }
    if (ruta === '/api/references/validation') {
      return { valid: true, submitted: false, message: null };
    }
    if (ruta === '/api/references') {
      return { consecutive: 'DNCC-DRCS-OL101-1100102-REF-871-2026' };
    }
    throw new Error(`Ruta no esperada: ${ruta}`);
  });
  render(
    <FormularioReferencia
      direccionApi="http://127.0.0.1:4000"
      identidad="dev-oficina-hatillo"
      posibleIdInicial={extra.posibleId || null}
      solicitarApi={solicitarApi}
    />
  );
  return { usuario, llamadas };
}

async function CompletarPrimeraEtapa(usuario) {
  await usuario.type(await pantalla.findByLabelText('Buscar por identificación o nombre'), 'SYN-1100102-09');
  await usuario.click(pantalla.getByRole('button', { name: 'Buscar en el ámbito' }));
  await usuario.click(await pantalla.findByRole('button', { name: /SYN-1100102-09/ }));
  await usuario.type(pantalla.getByLabelText('Fecha de la referencia'), '2026-12-16');
  await usuario.selectOptions(pantalla.getByLabelText('Vía de Atención'), 'NO_INMEDIATA');
  await usuario.selectOptions(pantalla.getByLabelText('Origen'), 'VIGILANCIA_TAMIZAJE');
  await usuario.type(pantalla.getByLabelText('Consecutivo institucional'), 'DNCC-DRCS-OL101-1100102-REF-871-2026');
  await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
}

async function DocumentarRiesgo(usuario) {
  for (const grupo of [
    'Factores de riesgo individuales',
    'Factores de riesgo del hogar o familiares',
    'Factores de riesgo comunitarios'
  ]) {
    await usuario.click(within(pantalla.getByRole('radiogroup', { name: grupo })).getByRole('radio', { name: 'Ninguno identificado' }));
  }
}

const Lista = (etiqueta) => pantalla.getByText(etiqueta, { selector: 'summary' }).closest('details');

describe('CP-03: condiciones de malnutrición', () => {
  test('la lista aparece solo con el motivo y admite Obesidad y Baja talla', async () => {
    const { usuario, llamadas } = Montar({ posibleId: 9 });
    await CompletarPrimeraEtapa(usuario);
    expect(pantalla.queryByRole('checkbox', { name: 'Obesidad' })).toBeNull();
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    const lista = Lista('Condiciones de malnutrición');
    expect(lista).toHaveAttribute('open');
    expect(within(lista).getByText('Pendiente')).toBeTruthy();
    expect(within(lista).getAllByRole('checkbox')).toHaveLength(9);
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Obesidad' }));
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Baja talla' }));
    expect(within(lista).getByText('2 seleccionadas')).toBeTruthy();
    await usuario.type(pantalla.getByLabelText('Observaciones complementarias (opcional)'), 'Control en dos meses');
    await DocumentarRiesgo(usuario);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    const revision = pantalla.getByRole('heading', { name: 'Revisar' }).closest('section');
    expect(within(revision).getByText(/Condición de malnutrición: Obesidad, Baja talla — Control en dos meses/)).toBeTruthy();
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Validar consecutivo y datos' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' }));
    const envio = llamadas.find((item) => item.ruta === '/api/references');
    expect(envio.opciones.json.posibleId).toBe(9);
    expect(envio.opciones.json.motives).toEqual([{
      code: 'CONDICION_MALNUTRICION',
      specification: 'Control en dos meses',
      conditions: [{ code: 'OBESIDAD' }, { code: 'BAJA_TALLA' }]
    }]);
  });

  test('impide continuar sin condición y señala la lista', async () => {
    const { usuario } = Montar();
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await DocumentarRiesgo(usuario);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('alert')).toHaveTextContent(
      'Seleccione al menos una condición específica de «Condición de malnutrición».'
    );
    expect(pantalla.getByRole('heading', { name: 'Motivo' })).toBeTruthy();
    expect(within(Lista('Condiciones de malnutrición')).getByRole('group')).toHaveAttribute('aria-invalid', 'true');
  });

  test('contraer la lista conserva lo marcado y quitar el motivo descarta las condiciones', async () => {
    const { usuario, llamadas } = Montar();
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Sobrepeso' }));
    await usuario.click(pantalla.getByText('Condiciones de malnutrición', { selector: 'summary' }));
    expect(Lista('Condiciones de malnutrición')).not.toHaveAttribute('open');
    expect(within(Lista('Condiciones de malnutrición')).getByText('1 seleccionada')).toBeTruthy();
    await usuario.click(pantalla.getByText('Condiciones de malnutrición', { selector: 'summary' }));
    expect(Lista('Condiciones de malnutrición')).toHaveAttribute('open');
    expect(pantalla.getByRole('checkbox', { name: 'Sobrepeso' })).toBeChecked();

    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    expect(pantalla.queryByRole('checkbox', { name: 'Sobrepeso' })).toBeNull();
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    expect(pantalla.getByRole('checkbox', { name: 'Sobrepeso' })).not.toBeChecked();
    await usuario.click(pantalla.getByRole('button', { name: 'Guardar borrador' }));
    const borrador = llamadas.find((item) => item.ruta === '/api/references/drafts' && item.opciones.metodo === 'PUT');
    expect(borrador.opciones.json.content.motives).toEqual([
      { code: 'CONDICION_MALNUTRICION', specification: '', conditions: [] }
    ]);
  });
});

describe('CP-04: necesidades especiales', () => {
  test('«Otro» exige especificación y desmarcarlo la descarta', async () => {
    const { usuario, llamadas } = Montar();
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Malnutrición con necesidades especiales' }));
    const lista = Lista('Necesidades especiales');
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Síndrome de Down' }));
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Otro' }));
    await DocumentarRiesgo(usuario);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('alert')).toHaveTextContent(
      'Especifique la condición «Otro» de «Malnutrición con necesidades especiales».'
    );
    await usuario.type(pantalla.getByLabelText('Especifique «Otro»'), 'Espina bífida');
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Otro' }));
    expect(pantalla.queryByLabelText('Especifique «Otro»')).toBeNull();
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Otro' }));
    expect(pantalla.getByLabelText('Especifique «Otro»')).toHaveValue('');
    await usuario.type(pantalla.getByLabelText('Especifique «Otro»'), 'Espina bífida');
    await usuario.click(within(lista).getByRole('checkbox', { name: 'Acondroplasia' }));
    expect(within(lista).getByText('3 seleccionadas')).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Guardar borrador' }));
    const borrador = llamadas.find((item) => item.ruta === '/api/references/drafts' && item.opciones.metodo === 'PUT');
    expect(borrador.opciones.json.content.motives).toEqual([{
      code: 'MALNUTRICION_NECESIDADES_ESPECIALES',
      specification: '',
      conditions: [
        { code: 'SINDROME_DOWN' },
        { code: 'OTRA_NECESIDAD_ESPECIAL', specification: 'Espina bífida' },
        { code: 'ACONDROPLASIA' }
      ]
    }]);
  });

  test('recupera un borrador con condiciones y exige completar uno anterior sin ellas', async () => {
    const { usuario } = Montar({
      borradores: [
        {
          draftId: 11,
          personId: 'SYN-1100102-09',
          updatedAt: '2026-12-16 10:00',
          content: {
            personId: 'SYN-1100102-09',
            referenceDate: '2026-12-16',
            attentionRouteCode: 'NO_INMEDIATA',
            originCode: 'VIGILANCIA_TAMIZAJE',
            consecutive: 'DNCC-DRCS-OL101-1100102-REF-871-2026',
            motives: [{
              code: 'MALNUTRICION_NECESIDADES_ESPECIALES',
              specification: '',
              conditions: [{ code: 'OTRA_NECESIDAD_ESPECIAL', specification: 'Espina bífida' }]
            }],
            riskContext: { INDIVIDUAL: 'NO_APLICA', HOGAR_FAMILIAR: 'NO_APLICA', COMUNITARIO: 'NO_APLICA' }
          }
        },
        {
          draftId: 12,
          personId: 'SYN-1100102-09',
          updatedAt: '2026-12-01 10:00',
          content: {
            personId: 'SYN-1100102-09',
            referenceDate: '2026-12-01',
            attentionRouteCode: 'NO_INMEDIATA',
            originCode: 'VIGILANCIA_TAMIZAJE',
            consecutive: 'DNCC-DRCS-OL101-1100102-REF-872-2026',
            motives: [{ code: 'CONDICION_MALNUTRICION', specification: 'texto anterior' }],
            riskContext: { INDIVIDUAL: 'NO_APLICA', HOGAR_FAMILIAR: 'NO_APLICA', COMUNITARIO: 'NO_APLICA' }
          }
        }
      ]
    });
    await usuario.selectOptions(await pantalla.findByLabelText('Recuperar borrador'), '11');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('checkbox', { name: 'Otro' })).toBeChecked();
    expect(pantalla.getByLabelText('Especifique «Otro»')).toHaveValue('Espina bífida');

    await usuario.selectOptions(pantalla.getByLabelText('Recuperar borrador'), '12');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByLabelText('Observaciones complementarias (opcional)')).toHaveValue('texto anterior');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('alert')).toHaveTextContent(
      'Seleccione al menos una condición específica de «Condición de malnutrición».'
    );
  });
});

describe('CP-03 y CP-04: detalle de la referencia', () => {
  test('muestra condiciones, «Otro» y observaciones; una referencia anterior conserva su texto', async () => {
    const detalle = {
      referenceId: 41,
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-041-2026',
      status: 'PENDIENTE_REVISION',
      statusLabel: 'Pendiente de revisión',
      referenceDate: '2026-12-16',
      sentAt: '2026-12-16T15:00:00Z',
      attentionRoute: { code: 'NO_INMEDIATA', label: 'No inmediata' },
      origin: { code: 'OBSERVACION', label: 'Observación' },
      person: { personId: 'SYN-1100102-09', fullName: null },
      responsible: 'dev-oficina-hatillo',
      historicalContext: {},
      riskContext: null,
      motives: [
        {
          code: 'CONDICION_MALNUTRICION', label: 'Condición de malnutrición', category: 'CRECIMIENTO',
          specification: 'Control en dos meses',
          conditions: [{ code: 'OBESIDAD', label: 'Obesidad' }, { code: 'BAJA_TALLA', label: 'Baja talla' }]
        },
        {
          code: 'MALNUTRICION_NECESIDADES_ESPECIALES', label: 'Malnutrición con necesidades especiales',
          category: 'CRECIMIENTO', specification: 'Texto de una referencia anterior', conditions: []
        }
      ]
    };
    const solicitarApi = jest.fn(async (_base, ruta) => (ruta.startsWith('/api/references?')
      ? {
        result: {
          items: [{
            referenceId: 41,
            consecutive: detalle.consecutive,
            person: { personId: 'SYN-1100102-09', fullName: null },
            statusLabel: 'Pendiente de revisión',
            attentionRoute: { label: 'No inmediata' },
            establishment: { name: 'Establecimiento' }
          }],
          total: 1,
          totalAmbito: 1
        },
        query: { pageSize: 20 }
      }
      : detalle));
    render(
      <ListaReferencias
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={{ puedeCrearReferencia: false, puedeConsultarReferencias: true }}
        navegar={jest.fn()}
        parametros={{ estado: '' }}
        solicitarApi={solicitarApi}
      />
    );
    await eventoUsuario.setup().click(await pantalla.findByRole('button', { name: 'Ver referencia' }));
    expect(await pantalla.findByText('Condición de malnutrición: Obesidad, Baja talla — Control en dos meses')).toBeTruthy();
    expect(pantalla.getByText('Malnutrición con necesidades especiales — Texto de una referencia anterior')).toBeTruthy();
  });
});
