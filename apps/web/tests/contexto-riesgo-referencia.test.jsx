/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-16.
 * CP-01 ayuda contextual y CP-02 contexto de riesgo obligatorio en la referencia.
 * Decisiones de la reunión de validación de diciembre de 2026.
 */
import { act, fireEvent, render, screen as pantalla, within } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import FormularioReferencia from '../src/funcionalidades/referencias/FormularioReferencia';
import ListaReferencias from '../src/funcionalidades/referencias/ListaReferencias';

const CATEGORIAS = [
  ['INDIVIDUAL', 'FACTOR_RIESGO_INDIVIDUAL', 'Factores de riesgo individuales', ['Condición de malnutrición']],
  ['HOGAR_FAMILIAR', 'FACTOR_RIESGO_HOGAR_FAMILIAR', 'Factores de riesgo del hogar o familiares', [
    'Antecedentes o presencia de violencia intrafamiliar o conflictos de pareja'
  ]],
  ['COMUNITARIO', 'FACTOR_RIESGO_COMUNITARIO', 'Factores de riesgo comunitarios', [
    'Entorno comunitario con alta inseguridad ciudadana, violencia y discriminación'
  ]]
];

const CATALOGOS = {
  attentionRoutes: [{ code: 'NO_INMEDIATA', label: 'No inmediata' }],
  origins: [{ code: 'VIGILANCIA_TAMIZAJE', label: 'Vigilancia y tamizaje' }],
  motives: [
    { code: 'CONDICION_MALNUTRICION', label: 'Condición de malnutrición', category: 'CRECIMIENTO', order: 1 },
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
    categories: CATEGORIAS.map(([code, motiveCode, label, examples]) => ({
      code, motiveCode, label, examples, motiveAvailable: true
    }))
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
      return { items: extra.borradores || [] };
    }
    if (ruta.startsWith('/api/institutional/persons/search')) {
      return { result: { items: [{ personId: 'SYN-1100102-09', fullName: 'Persona sintética' }], returned: 1, total: 1 } };
    }
    if (ruta === '/api/references/validation') {
      return { valid: true, submitted: false, message: null };
    }
    if (ruta === '/api/references') {
      return { consecutive: 'DNCC-DRCS-OL101-1100102-REF-870-2026' };
    }
    throw new Error(`Ruta no esperada: ${ruta}`);
  });
  render(
    <FormularioReferencia
      direccionApi="http://127.0.0.1:4000"
      identidad="dev-establecimiento-unico"
      posibleIdInicial={extra.posibleId || null}
      personIdInicial={extra.personId || ''}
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
  await usuario.type(pantalla.getByLabelText('Consecutivo institucional'), 'DNCC-DRCS-OL101-1100102-REF-870-2026');
  await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
}

function Grupo(etiqueta) {
  return pantalla.getByRole('radiogroup', { name: etiqueta });
}

describe('CP-01: ayuda contextual de factores de riesgo', () => {
  test('muestra ejemplos con el cursor, con teclado y con clic, y se oculta', async () => {
    const { usuario } = Montar();
    await CompletarPrimeraEtapa(usuario);
    const boton = pantalla.getByRole('button', { name: 'Ejemplos de factores de riesgo del hogar o familiares' });
    const panel = document.getElementById(boton.getAttribute('aria-controls'));
    expect(panel).not.toBeVisible();
    expect(boton).toHaveAttribute('aria-expanded', 'false');

    await usuario.hover(boton);
    expect(panel).toBeVisible();
    expect(within(panel).getByText(/violencia intrafamiliar/)).toBeTruthy();
    expect(within(panel).queryByText(/inseguridad ciudadana/)).toBeNull();
    await usuario.unhover(boton);
    expect(panel).not.toBeVisible();

    await usuario.click(boton);
    await usuario.unhover(boton);
    expect(panel).toBeVisible();
    expect(boton).toHaveAttribute('aria-expanded', 'true');
    act(() => {
      fireEvent.keyDown(document, { key: 'Escape' });
    });
    expect(panel).not.toBeVisible();

    const comunitario = pantalla.getByRole('button', { name: 'Ejemplos de factores de riesgo comunitarios' });
    act(() => comunitario.focus());
    const panelComunitario = document.getElementById(comunitario.getAttribute('aria-controls'));
    expect(panelComunitario).toBeVisible();
    expect(within(panelComunitario).getByText(/inseguridad ciudadana/)).toBeTruthy();
    act(() => comunitario.blur());
    expect(panelComunitario).not.toBeVisible();

    expect(pantalla.queryByRole('checkbox', { name: /violencia intrafamiliar/ })).toBeNull();
    expect(Grupo('Factores de riesgo individuales')).toBeTruthy();
  });
});

describe('CP-02: contexto de riesgo obligatorio', () => {
  test('impide continuar con una categoría sin documentar e identifica la omisión', async () => {
    const { usuario } = Montar();
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await usuario.click(within(Grupo('Factores de riesgo individuales')).getByRole('radio', { name: 'Ninguno identificado' }));
    await usuario.click(within(Grupo('Factores de riesgo comunitarios')).getByRole('radio', { name: 'Se desconoce' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('alert')).toHaveTextContent(
      'Falta documentar factores de riesgo del hogar o familiares.'
    );
    expect(Grupo('Factores de riesgo del hogar o familiares')).toHaveAttribute('aria-invalid', 'true');
    expect(Grupo('Factores de riesgo individuales')).not.toHaveAttribute('aria-invalid');
    expect(pantalla.getByRole('heading', { name: 'Motivo' })).toBeTruthy();
  });

  test('exige describir los factores identificados y envía el contexto sin motivos inexistentes', async () => {
    const { usuario, llamadas } = Montar({ posibleId: 9 });
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(within(Grupo('Factores de riesgo individuales')).getByRole('radio', { name: 'Se identificaron factores' }));
    await usuario.click(within(Grupo('Factores de riesgo del hogar o familiares')).getByRole('radio', { name: 'No aplica' }));
    await usuario.click(within(Grupo('Factores de riesgo comunitarios')).getByRole('radio', { name: 'Ninguno identificado' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('alert')).toHaveTextContent('Describa los factores de riesgo individuales identificados.');

    await usuario.type(pantalla.getByLabelText('Descripción de los factores identificados'), 'Controles de salud atrasados');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    const revision = pantalla.getByRole('heading', { name: 'Revisar' }).closest('section');
    expect(within(revision).getByText(/Factores de riesgo individuales: Se identificaron factores — Controles de salud atrasados/)).toBeTruthy();
    expect(within(revision).getByText('Factores de riesgo del hogar o familiares: No aplica')).toBeTruthy();

    await usuario.click(pantalla.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Validar consecutivo y datos' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' }));
    const envio = llamadas.find((item) => item.ruta === '/api/references');
    expect(envio.opciones.json.posibleId).toBe(9);
    expect(envio.opciones.json.riskContext).toEqual({
      INDIVIDUAL: 'FACTORES_IDENTIFICADOS',
      HOGAR_FAMILIAR: 'NO_APLICA',
      COMUNITARIO: 'NINGUNO_IDENTIFICADO'
    });
    expect(envio.opciones.json.motives).toEqual([
      { code: 'FACTOR_RIESGO_INDIVIDUAL', specification: 'Controles de salud atrasados' }
    ]);
  });

  test('cambiar a «Se desconoce» retira el motivo de riesgo, conserva los demás y el borrador guarda el contexto', async () => {
    const { usuario, llamadas } = Montar();
    await CompletarPrimeraEtapa(usuario);
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await usuario.click(within(Grupo('Factores de riesgo comunitarios')).getByRole('radio', { name: 'Se identificaron factores' }));
    await usuario.type(pantalla.getByLabelText('Descripción de los factores identificados'), 'texto');
    await usuario.click(within(Grupo('Factores de riesgo comunitarios')).getByRole('radio', { name: 'Se desconoce' }));
    expect(pantalla.queryByLabelText('Descripción de los factores identificados')).toBeNull();
    await usuario.click(within(Grupo('Factores de riesgo individuales')).getByRole('radio', { name: 'Se desconoce' }));
    await usuario.click(within(Grupo('Factores de riesgo del hogar o familiares')).getByRole('radio', { name: 'Ninguno identificado' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    expect(pantalla.getByRole('heading', { name: 'Información complementaria asociada al motivo de referencia' })).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Guardar borrador' }));
    const borrador = llamadas.find((item) => item.ruta === '/api/references/drafts' && item.opciones.metodo === 'PUT');
    expect(borrador.opciones.json.content.riskContext).toEqual({
      INDIVIDUAL: 'SE_DESCONOCE',
      HOGAR_FAMILIAR: 'NINGUNO_IDENTIFICADO',
      COMUNITARIO: 'SE_DESCONOCE'
    });
    expect(borrador.opciones.json.content.motives).toEqual([
      { code: 'CONDICION_MALNUTRICION', specification: '' }
    ]);
  });
});

describe('CP-02: detalle de la referencia', () => {
  async function AbrirDetalle(detalle) {
    const solicitarApi = jest.fn(async (_base, ruta) => {
      if (ruta.startsWith('/api/references?')) {
        return {
          result: {
            items: [{
              referenceId: 31,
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
        };
      }
      return detalle;
    });
    render(
      <ListaReferencias
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-establecimiento-unico"
        contexto={{ puedeCrearReferencia: false, puedeConsultarReferencias: true }}
        navegar={jest.fn()}
        parametros={{ estado: '' }}
        solicitarApi={solicitarApi}
      />
    );
    await eventoUsuario.setup().click(await pantalla.findByRole('button', { name: 'Ver referencia' }));
  }

  const BASE = {
    referenceId: 31,
    consecutive: 'DNCC-DRCS-OL101-1100102-REF-031-2026',
    status: 'PENDIENTE_REVISION',
    statusLabel: 'Pendiente de revisión',
    referenceDate: '2026-12-16',
    sentAt: '2026-12-16T15:00:00Z',
    attentionRoute: { code: 'NO_INMEDIATA', label: 'No inmediata' },
    origin: { code: 'OBSERVACION', label: 'Observación' },
    person: { personId: 'SYN-1100102-09', fullName: null },
    responsible: 'dev-establecimiento-unico',
    historicalContext: {}
  };

  test('muestra el contexto documentado', async () => {
    await AbrirDetalle({
      ...BASE,
      motives: [{ code: 'FACTOR_RIESGO_INDIVIDUAL', label: 'Factor de riesgo individual', category: 'FACTORES_RIESGO', specification: 'Detalle' }],
      riskContext: [
        { code: 'INDIVIDUAL', label: 'Factores de riesgo individuales', statusLabel: 'Se identificaron factores', factorsIdentified: true, description: 'Detalle' },
        { code: 'HOGAR_FAMILIAR', label: 'Factores de riesgo del hogar o familiares', statusLabel: 'Se desconoce', factorsIdentified: false, description: null },
        { code: 'COMUNITARIO', label: 'Factores de riesgo comunitarios', statusLabel: 'Ninguno identificado', factorsIdentified: false, description: null }
      ]
    });
    expect(await pantalla.findByText('Factores de riesgo individuales: Se identificaron factores — Detalle')).toBeTruthy();
    expect(pantalla.getByText('Factores de riesgo del hogar o familiares: Se desconoce')).toBeTruthy();
  });

  test('una referencia histórica se consulta como antes', async () => {
    await AbrirDetalle({
      ...BASE,
      motives: [{ code: 'FACTOR_RIESGO_COMUNITARIO', label: 'Factor de riesgo comunitario', category: 'FACTORES_RIESGO', specification: null }],
      riskContext: null
    });
    expect(await pantalla.findByText('Factor de riesgo comunitario')).toBeTruthy();
    expect(pantalla.queryByText(/Ninguno identificado|Se desconoce/)).toBeNull();
  });
});
