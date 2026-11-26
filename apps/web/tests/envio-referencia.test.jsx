/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Si el envío no llega a la API, o el servidor responde 409, el formulario sigue.
 */
import { render, screen as pantalla } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import { ErrorDeApi } from '../src/servicios/cliente-api';
import FormularioReferencia from '../src/funcionalidades/referencias/FormularioReferencia';

const CATALOGOS = {
  attentionRoutes: [{ code: 'NO_INMEDIATA', label: 'No inmediata' }],
  origins: [{ code: 'VIGILANCIA_TAMIZAJE', label: 'Vigilancia y tamizaje' }],
  motives: [{
    code: 'CONDICION_MALNUTRICION',
    label: 'Condición de malnutrición',
    category: 'CRECIMIENTO',
    order: 1
  }]
};

describe('envío de referencia', () => {
  test('un corte de comunicación no cierra el formulario', async () => {
    const usuario = eventoUsuario.setup();
    const solicitarApi = jest.fn(async (_base, ruta) => {
      if (ruta === '/api/references/catalogs') {
        return CATALOGOS;
      }
      if (ruta === '/api/references/drafts') {
        return { items: [] };
      }
      if (ruta === '/api/institutional/persons/search?q=SYN-1100102-09') {
        return {
          result: {
            items: [{ personId: 'SYN-1100102-09', fullName: 'Persona sintética' }],
            returned: 1,
            total: 1
          }
        };
      }
      if (ruta === '/api/references/validation') {
        return { valid: true, submitted: false, message: null };
      }
      throw new ErrorDeApi('No fue posible comunicarse con la API.', 0);
    });

    render(
      <FormularioReferencia
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-establecimiento-unico"
        solicitarApi={solicitarApi}
      />
    );

    await usuario.type(
      await pantalla.findByLabelText('Buscar por identificación o nombre'),
      'SYN-1100102-09'
    );
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar en el ámbito' }));
    await usuario.click(await pantalla.findByRole('button', { name: /SYN-1100102-09/ }));
    await usuario.type(pantalla.getByLabelText('Fecha de la referencia'), '2026-11-18');
    await usuario.selectOptions(pantalla.getByLabelText('Vía de Atención'), 'NO_INMEDIATA');
    await usuario.selectOptions(pantalla.getByLabelText('Origen'), 'VIGILANCIA_TAMIZAJE');
    await usuario.type(
      pantalla.getByLabelText('Consecutivo institucional'),
      'DNCC-DRCS-OL101-1100102-REF-860-2026'
    );
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Validar consecutivo y datos' }));
    const enviar = pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' });
    expect(enviar).toBeEnabled();
    await usuario.click(enviar);

    expect(await pantalla.findByText('No fue posible comunicarse con la API.')).toBeTruthy();
    expect(pantalla.getByRole('heading', { name: 'Nueva referencia' })).toBeTruthy();
    expect(pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' })).toBeEnabled();
  });

  test('un conflicto 409 conserva el consecutivo y permite reintentar', async () => {
    const usuario = eventoUsuario.setup();
    const consecutivo = 'DNCC-DRCS-OL101-1100102-REF-861-2026';
    const solicitarApi = jest.fn(async (_base, ruta) => {
      if (ruta === '/api/references/catalogs') {
        return CATALOGOS;
      }
      if (ruta === '/api/references/drafts') {
        return { items: [] };
      }
      if (ruta === '/api/institutional/persons/search?q=SYN-1100102-09') {
        return {
          result: {
            items: [{ personId: 'SYN-1100102-09', fullName: 'Persona sintética' }],
            returned: 1,
            total: 1
          }
        };
      }
      if (ruta === '/api/references/validation') {
        return { valid: true, submitted: false, message: null };
      }
      const conflicto = new ErrorDeApi('El consecutivo ya está registrado.', 409);
      throw conflicto;
    });

    render(
      <FormularioReferencia
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-establecimiento-unico"
        solicitarApi={solicitarApi}
      />
    );

    await usuario.type(
      await pantalla.findByLabelText('Buscar por identificación o nombre'),
      'SYN-1100102-09'
    );
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar en el ámbito' }));
    await usuario.click(await pantalla.findByRole('button', { name: /SYN-1100102-09/ }));
    await usuario.type(pantalla.getByLabelText('Fecha de la referencia'), '2026-11-18');
    await usuario.selectOptions(pantalla.getByLabelText('Vía de Atención'), 'NO_INMEDIATA');
    await usuario.selectOptions(pantalla.getByLabelText('Origen'), 'VIGILANCIA_TAMIZAJE');
    await usuario.type(pantalla.getByLabelText('Consecutivo institucional'), consecutivo);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Condición de malnutrición' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(pantalla.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Validar consecutivo y datos' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' }));

    expect(await pantalla.findByText('El consecutivo ya está registrado.')).toBeTruthy();
    expect(pantalla.getByText(`Consecutivo: ${consecutivo}`)).toBeTruthy();
    expect(pantalla.getByRole('button', { name: 'Confirmar y enviar referencia' })).toBeEnabled();
    expect(pantalla.queryByText('Referencia enviada.')).toBeNull();
  });
});
